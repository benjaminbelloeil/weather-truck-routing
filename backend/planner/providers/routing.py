"""Truck routing via Valhalla, with OSRM as a fallback. Both return `RoadRoute`s."""

import json
import re
from collections import Counter
from dataclasses import dataclass

import numpy as np

from planner.domain.geo import Track, haversine_miles

from .http import get_json

VALHALLA_URL = "https://valhalla1.openstreetmap.de/route"
OSRM_URL = "https://router.project-osrm.org/route/v1/driving/"
CACHE_SECONDS = 3600

METERS_PER_MILE = 1609.344
LBS_PER_METRIC_TON = 2204.62
EMPTY_TRUCK_LBS = 33_000  # typical tractor + empty 53 ft trailer
MAX_TRUCK_MPS = 65 / 2.23694  # OSRM only knows cars; hold it to a truck's highway pace

Point = tuple[float, float]  # lat, lon


@dataclass(frozen=True)
class RoadRoute:
    track: Track
    roads: tuple[str, ...]  # main roads, longest first


def road_name(name: str) -> str:
    """ "I 70 East" -> "I-70", so that both directions count as one road."""
    match = re.match(r"^([A-Z]{1,2}) (\d+[A-Z]?)\b", name)
    return f"{match[1]}-{match[2]}" if match else name


def _main_roads(miles_by_road: Counter, total_miles: float) -> tuple[str, ...]:
    """Roads carrying a meaningful share of the trip."""
    return tuple(r for r, m in miles_by_road.most_common(6) if m >= 0.04 * total_miles)


def _cumulative_miles(points: np.ndarray) -> np.ndarray:
    return np.concatenate([[0], np.cumsum(haversine_miles(points[:-1], points[1:]))])


def _location(point: Point) -> dict:
    return {"lat": point[0], "lon": point[1]}


def _heading(a: np.ndarray, b: np.ndarray) -> int:
    """Compass direction from `a` to a nearby `b`, in degrees."""
    north, east = b[0] - a[0], (b[1] - a[1]) * np.cos(np.radians(a[0]))
    return round(float(np.degrees(np.arctan2(east, north)))) % 360


def decode_polyline6(encoded: str) -> np.ndarray:
    values, value, shift = [], 0, 0
    for char in encoded:
        byte = ord(char) - 63
        value |= (byte & 0x1F) << shift
        shift += 5
        if byte < 0x20:
            values.append(~(value >> 1) if value & 1 else value >> 1)
            value = shift = 0
    return np.cumsum(np.array(values).reshape(-1, 2), axis=0) / 1e6


def _joined(first: RoadRoute, second: RoadRoute) -> RoadRoute:
    a, b = first.track, second.track
    track = Track(
        np.vstack([a.points, b.points]),
        np.concatenate([a.miles, a.total_miles + b.miles]),
        np.concatenate([a.seconds, a.total_seconds + b.seconds]),
    )
    return RoadRoute(track, tuple(dict.fromkeys(first.roads + second.roads)))


class Valhalla:
    """Truck costing: honours weight limits, truck restrictions and truck speeds."""

    name = "Valhalla (truck)"
    truck_aware = True
    # The public server refuses requests whose stops are over 1,500 km (932 mi) apart in total.
    max_miles_per_request = 925

    def routes(
        self, origin: Point, destination: Point, load_lbs: float, *, via=None, alternatives=0
    ) -> list[RoadRoute]:
        start, end = _location(origin), _location(destination)
        if via is None:
            return self._request([start, end], load_lbs, alternatives)

        # Pass near the city on a main road instead of driving to its centre.
        middle = _location(via) | {"search_filter": {"min_road_class": "trunk"}}
        stops = np.array([origin, via, destination])
        if haversine_miles(stops[:-1], stops[1:]).sum() <= self.max_miles_per_request:
            return self._request([start, middle | {"type": "through"}, end], load_lbs)

        [first] = self._request([start, middle], load_lbs)
        # Continue in the direction of travel, or the second half could begin with a U-turn.
        before, last = first.track.points[-2:]
        onward = _location(tuple(last.tolist())) | {"heading": _heading(before, last)}
        [second] = self._request([onward, end], load_lbs)
        return [_joined(first, second)]

    def _request(self, locations: list[dict], load_lbs: float, alternatives=0) -> list[RoadRoute]:
        request = {
            "locations": locations,
            "costing": "truck",
            "costing_options": {
                "truck": {"weight": round((EMPTY_TRUCK_LBS + load_lbs) / LBS_PER_METRIC_TON, 1)}
            },
            "units": "miles",
            "alternates": alternatives,
        }
        data = get_json(
            "The routing service",
            VALHALLA_URL,
            # Compact: Valhalla does not decode the "+" that a space becomes in a query string.
            {"json": json.dumps(request, separators=(",", ":"))},
            cache_seconds=CACHE_SECONDS,
        )
        trips = [data["trip"], *(alt["trip"] for alt in data.get("alternates", []))]
        return [self._parse(trip) for trip in trips]

    @staticmethod
    def _parse(trip: dict) -> RoadRoute:
        points, seconds, roads, elapsed = [], [], Counter(), 0.0
        for leg in trip["legs"]:
            leg_points = decode_polyline6(leg["shape"])
            leg_miles = _cumulative_miles(leg_points)
            # Valhalla times each maneuver; within one, time passes in proportion to distance.
            marks, times = [0.0], [elapsed]
            for maneuver in leg["maneuvers"]:
                elapsed += maneuver["time"]
                marks.append(leg_miles[maneuver["end_shape_index"]])
                times.append(elapsed)
                for road in maneuver.get("street_names", [])[:1]:
                    roads[road_name(road)] += maneuver["length"]
            points.append(leg_points)
            seconds.append(np.interp(leg_miles, marks, times))
        track = _track(np.vstack(points), np.concatenate(seconds), trip["summary"]["length"])
        return RoadRoute(track, _main_roads(roads, track.total_miles))


class Osrm:
    """Fallback without truck restrictions; its car speeds are capped to a truck's."""

    name = "OSRM (car network, truck speeds)"
    truck_aware = False

    def routes(
        self, origin: Point, destination: Point, load_lbs: float, *, via=None, alternatives=0
    ) -> list[RoadRoute]:
        stops = [origin, *([via] if via else []), destination]
        data = get_json(
            "The routing service",
            OSRM_URL + ";".join(f"{lon},{lat}" for lat, lon in stops),
            {
                "overview": "false",
                "steps": "true",
                "geometries": "polyline6",
                "alternatives": str(alternatives or "false").lower(),
                "continue_straight": "true",
            },
            cache_seconds=CACHE_SECONDS,
        )
        return [self._parse(route) for route in data["routes"]]

    @staticmethod
    def _parse(route: dict) -> RoadRoute:
        points, seconds, roads, elapsed = [], [], Counter(), 0.0
        for step in (step for leg in route["legs"] for step in leg["steps"]):
            step_points = decode_polyline6(step["geometry"])
            step_miles = _cumulative_miles(step_points)
            duration = max(step["duration"], step["distance"] / MAX_TRUCK_MPS)
            share = step_miles / step_miles[-1] if step_miles[-1] else np.zeros(len(step_miles))
            points.append(step_points)
            seconds.append(elapsed + duration * share)
            elapsed += duration
            road = (step.get("ref") or step.get("name") or "").split(";")[0].strip()
            if road:
                roads[road_name(road)] += step["distance"] / METERS_PER_MILE
        track = _track(
            np.vstack(points), np.concatenate(seconds), route["distance"] / METERS_PER_MILE
        )
        return RoadRoute(track, _main_roads(roads, track.total_miles))


def _track(points: np.ndarray, seconds: np.ndarray, reported_miles: float) -> Track:
    miles = _cumulative_miles(points)
    if miles[-1]:
        miles *= reported_miles / miles[-1]  # trust the router's length over the polyline's
    return Track(points, miles, seconds)
