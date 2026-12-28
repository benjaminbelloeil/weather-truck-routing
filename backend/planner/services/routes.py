"""Produces three genuinely different routes.

Routers often return fewer than three alternatives, especially on long trips. The gap is
filled by routing through a sizeable city that lies off the routes found so far.
"""

import logging

import numpy as np

from planner.domain.geo import haversine_miles, nearest, overlap
from planner.errors import Unroutable, UpstreamError
from planner.providers.http import BadRequest
from planner.providers.routing import Osrm, Point, RoadRoute, Valhalla

from .places import gazetteer

logger = logging.getLogger(__name__)

WANTED = 3
MAX_OVERLAP = 0.85  # routes sharing more road than this are the same choice to a driver
MAX_TIME_RATIO = 1.6  # a detour slower than this is not a real option
MAX_DETOUR_ATTEMPTS = 5
MIN_VIA_POPULATION = 15_000


def find_routes(origin: Point, destination: Point, load_lbs: float):
    """Return (routes, router), fastest route first."""
    failure = None
    for router in (Valhalla(), Osrm()):
        try:
            found = router.routes(origin, destination, load_lbs, alternatives=WANTED - 1)
        except UpstreamError as exc:
            logger.warning("%s failed: %s", router.name, exc)
            failure = exc
            continue
        routes: list[RoadRoute] = []
        for route in found:
            if _is_new(route, routes):
                routes.append(route)
        _add_detours(router, routes, origin, destination, load_lbs)
        return sorted(routes[:WANTED], key=lambda r: r.track.total_seconds), router
    if isinstance(failure, BadRequest):
        raise Unroutable("No drivable truck route was found between these places.") from failure
    raise failure


def _is_new(route: RoadRoute, others: list[RoadRoute]) -> bool:
    return all(overlap(route.track, other.track) <= MAX_OVERLAP for other in others)


def _add_detours(router, routes, origin, destination, load_lbs) -> None:
    fastest = min(r.track.total_seconds for r in routes)
    rejected: list[Point] = []
    for _ in range(MAX_DETOUR_ATTEMPTS):
        if len(routes) >= WANTED:
            return
        via = _pick_via(routes, origin, destination, rejected)
        if via is None:
            return
        rejected.append(via)  # whatever the outcome, don't try this area again
        try:
            route = router.routes(origin, destination, load_lbs, via=via)[0]
        except UpstreamError as exc:
            logger.warning("Detour via %s failed: %s", via, exc)
            continue
        if route.track.total_seconds <= fastest * MAX_TIME_RATIO and _is_new(route, routes):
            routes.append(route)


def _pick_via(routes, origin, destination, rejected) -> Point | None:
    """The best city to route through: large, little extra distance, away from known routes."""
    cities = gazetteer()
    ends = np.array([origin, destination])
    direct = haversine_miles(ends[0], ends[1])
    to_ends = haversine_miles(cities.points[:, None], ends[None])
    stretch = to_ends.sum(axis=1) / max(direct, 1)
    clearance = np.clip(direct * 0.06, 3, 40)
    candidates = np.flatnonzero(
        (cities.population >= MIN_VIA_POPULATION)
        & (stretch <= 1.35)
        & (to_ends.min(axis=1) >= 0.15 * direct)
    )
    known = [r.track.at(np.linspace(0, r.track.total_miles, 300)) for r in routes]
    if rejected:
        known.append(np.array(rejected))
    known = np.vstack(known)
    _, distance = nearest(cities.points[candidates], known)
    candidates = candidates[distance >= clearance]
    if not len(candidates):
        return None
    score = np.log10(cities.population[candidates]) - 12 * (stretch[candidates] - 1)
    return tuple(cities.points[candidates[score.argmax()]].tolist())
