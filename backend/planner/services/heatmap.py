"""Weather risk on a regular grid along the trip corridor, for every hour from 0 to 48.

A regular grid (rather than points along the road) lets the browser interpolate smoothly
in space, and sending all hours at once lets the slider move without further requests.
"""

from datetime import datetime

import numpy as np

from planner.domain.geo import MILES_PER_DEGREE, haversine_miles
from planner.domain.risk import risk_scores
from planner.providers.weather import HOUR, fetch_forecast

HOURS = 48
MAX_NODES = 180  # weather locations per heatmap, to stay inside the free API's quota
MIN_STEP_MILES = 7.0  # about the resolution of the underlying weather models
SCORE_SCALE = 50  # 0-5 scores are sent as integers 0-250


def build_heatmap(
    paths: list[np.ndarray], departure: datetime, load_lbs: float, weather: list | None = None
) -> dict:
    """`paths` are (n, 2) lat/lon arrays, one per route."""
    route_points = np.vstack([_densify(path) for path in paths])
    width = _half_width(paths)
    origin, step, nodes = _grid(route_points, width)

    first = departure.timestamp()
    epochs = first + np.arange(HOURS + 1) * HOUR
    forecast = fetch_forecast(origin + nodes * step, first, epochs[-1], supplied=weather)
    sample = forecast.at(np.arange(len(nodes))[:, None], epochs[None, :])
    scores = risk_scores(sample.wind_mph, sample.rain_in_hr, sample.snow_in_hr, load_lbs)
    return {
        "hours": HOURS,
        "score_scale": SCORE_SCALE,
        "half_width_miles": round(width, 1),
        "grid": {
            "lat0": origin[0],
            "lon0": origin[1],
            "lat_step": step[0],
            "lon_step": step[1],
            "rows": int(nodes[:, 0].max()) + 1,
            "cols": int(nodes[:, 1].max()) + 1,
        },
        "nodes": nodes.tolist(),  # [row, col] of each grid node that has data
        # Per condition: node by node, hours 0-48.
        "scores": {
            name: np.round(values * SCORE_SCALE).astype(int).ravel().tolist()
            for name, values in scores.items()
        },
    }


def _half_width(paths: list[np.ndarray]) -> float:
    ends = paths[0]
    return float(np.clip(haversine_miles(ends[0], ends[-1]) * 0.08, 8, 30))


def _densify(path: np.ndarray, spacing: float = 2.0) -> np.ndarray:
    """Add points so that no gap exceeds `spacing` miles."""
    miles = np.concatenate([[0], np.cumsum(haversine_miles(path[:-1], path[1:]))])
    marks = np.linspace(0, miles[-1], max(2, int(miles[-1] / spacing) + 2))
    return np.stack([np.interp(marks, miles, path[:, i]) for i in (0, 1)], axis=-1)


def _grid(points: np.ndarray, width: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The finest grid that covers the corridor within MAX_NODES."""
    step_miles = MIN_STEP_MILES
    while True:
        origin, step, nodes = _grid_at(points, width, step_miles)
        if len(nodes) <= MAX_NODES:
            return origin, step, nodes
        step_miles *= 1.15


def _grid_at(points: np.ndarray, width: float, step_miles: float):
    miles_per_degree = MILES_PER_DEGREE * np.array([1, np.cos(np.radians(points[:, 0].mean()))])
    step = step_miles / miles_per_degree
    origin = points.min(axis=0) - width / miles_per_degree
    # A ring around every route point, so that all cells the corridor touches are found.
    angles = np.linspace(0, 2 * np.pi, 16, endpoint=False)
    ring = np.stack([np.sin(angles), np.cos(angles)], axis=1)
    offsets = np.vstack([[[0, 0]], ring * width / 2, ring * width]) / miles_per_degree
    cells = np.floor((points[:, None] + offsets[None] - origin) / step).astype(int).reshape(-1, 2)
    cells = np.unique(np.maximum(cells, 0), axis=0)
    corners = (cells[:, None] + np.array([[0, 0], [0, 1], [1, 0], [1, 1]])).reshape(-1, 2)
    return origin, step, np.unique(corners, axis=0)
