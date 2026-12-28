"""Plans a trip: routes -> checkpoints -> weather at each ETA -> risk -> recommendation."""

from collections import Counter
from datetime import UTC, datetime

import numpy as np
from rest_framework.exceptions import ValidationError

from planner.domain.checkpoints import CheckpointPlan, plan_checkpoints
from planner.domain.geo import simplify
from planner.domain.recommend import RouteScore, recommend
from planner.domain.risk import Conditions, Risk, classify
from planner.providers.routing import RoadRoute
from planner.providers.weather import Sample, fetch_forecast

from .places import gazetteer
from .routes import WANTED, find_routes

MAX_CHECKPOINTS = 550  # the free weather API allows 600 locations per minute
PATH_TOLERANCE_MILES = 0.03


def plan_trip(
    origin: dict,
    destination: dict,
    departure: datetime,
    load_lbs: float,
    interval_miles: int,
    weather: list | None = None,
) -> dict:
    routes, router = find_routes(
        (origin["lat"], origin["lon"]), (destination["lat"], destination["lon"]), load_lbs
    )
    plans = [plan_checkpoints(route.track, interval_miles) for route in routes]
    count = sum(map(len, plans))
    if count > MAX_CHECKPOINTS:
        raise ValidationError(
            f"This trip needs {count} weather checkpoints at {interval_miles}-mile spacing, "
            f"above the weather service's limit. Choose a wider spacing."
        )

    departs = departure.timestamp()
    points = np.vstack([plan.points for plan in plans])
    etas = departs + np.concatenate([plan.seconds for plan in plans])
    forecast = fetch_forecast(points, departs, etas.max(), supplied=weather)
    sample = forecast.at(np.arange(count), etas)

    results, scores, vetoes, offset = [], [], [], 0
    for index, (route, plan) in enumerate(zip(routes, plans, strict=True)):
        rows = slice(offset, offset + len(plan))
        offset += len(plan)
        checkpoints = _checkpoints(route, plan, etas[rows], sample, rows, load_lbs)
        levels = [Risk(c["risk"]) for c in checkpoints]
        score = RouteScore.of(levels, plan.covered_miles, route.track.total_seconds)
        scores.append(score)
        vetoes.append(Risk.NO_TRAVEL in levels)
        results.append(_summary(index, route, plan, levels, score, checkpoints))

    ranking = recommend(scores, vetoes)
    for rank, index in enumerate(ranking.order, start=1):
        results[index]["rank"] = rank
    return {
        "departure": _iso(departs),
        "load_lbs": load_lbs,
        "interval_miles": interval_miles,
        "router": router.name,
        "notices": _notices(router, len(routes)),
        "recommendation": {
            "route_id": None if ranking.best is None else results[ranking.best]["id"],
            "reason": ranking.reason,
        },
        "routes": [results[i] for i in ranking.order],
    }


def _checkpoints(
    route: RoadRoute,
    plan: CheckpointPlan,
    etas: np.ndarray,
    sample: Sample,
    rows: slice,
    load_lbs: float,
) -> list[dict]:
    cities = gazetteer()
    checkpoints = []
    for i, city in enumerate(cities.nearest(plan.points)):
        row = rows.start + i
        # Classify the rounded values that are displayed, so that a level never seems to
        # contradict its numbers (44.96 mph shown as "45.0" but rated below 45).
        conditions = Conditions(
            wind_mph=round(float(sample.wind_mph[row]), 1),
            rain_in_hr=round(float(sample.rain_in_hr[row]), 2),
            snow_in_hr=round(float(sample.snow_in_hr[row]), 2),
        )
        assessment = classify(conditions, load_lbs)
        start, end = plan.start_mile[i], plan.end_mile[i]
        path = simplify(route.track.slice(start, end), PATH_TOLERANCE_MILES)
        checkpoints.append(
            {
                "mile": round(float(plan.mile[i]), 1),
                "lat": round(float(plan.points[i, 0]), 5),
                "lon": round(float(plan.points[i, 1]), 5),
                "near": cities.names[city],
                "eta": _iso(etas[i]),
                "timezone": cities.timezones[city],
                "wind_mph": conditions.wind_mph,
                "gust_mph": _optional(sample.gust_mph[row], 1),
                "rain_in_hr": conditions.rain_in_hr,
                "snow_in_hr": conditions.snow_in_hr,
                "temperature_f": _optional(sample.temperature_f[row], 0),
                "risk": int(assessment.level),
                "drivers": assessment.drivers,
                # The stretch of road this checkpoint stands for.
                "covers": {
                    "miles": round(float(end - start), 1),
                    "start_seconds": round(float(route.track.seconds_at(start))),
                    "end_seconds": round(float(route.track.seconds_at(end))),
                    "path": np.round(path[:, ::-1], 5).tolist(),  # lon, lat (GeoJSON order)
                },
            }
        )
    return checkpoints


def _summary(index, route, plan, levels, score, checkpoints) -> dict:
    miles_by_level = Counter()
    for level, miles in zip(levels, plan.covered_miles, strict=True):
        miles_by_level[level] += float(miles)
    return {
        "id": f"route-{index + 1}",
        "roads": list(route.roads),
        "miles": round(route.track.total_miles, 1),
        "duration_seconds": round(route.track.total_seconds),
        "arrival": checkpoints[-1]["eta"],
        "arrival_timezone": checkpoints[-1]["timezone"],
        "max_risk": int(max(levels)),
        "average_risk": score.average_risk,
        "miles_by_risk": [round(miles_by_level[level], 1) for level in Risk],
        "checkpoints": checkpoints,
    }


def _notices(router, route_count: int) -> list[str]:
    notices = []
    if not router.truck_aware:
        notices.append(
            "Truck routing is unavailable for this trip: its free service covers trips up to about "
            "930 miles, or may be down. These routes use the car network at truck speeds and do "
            "not check bridge heights or weight limits."
        )
    if route_count < WANTED:
        notices.append(
            f"Only {route_count} distinct route{'s exist' if route_count > 1 else ' exists'} "
            "between these places."
        )
    return notices


def _iso(epoch: float) -> str:
    return datetime.fromtimestamp(round(float(epoch)), UTC).isoformat().replace("+00:00", "Z")


def _optional(value: float, digits: int) -> float | None:
    return None if np.isnan(value) else round(float(value), digits)
