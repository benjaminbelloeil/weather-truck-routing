"""Deterministic stand-ins for the external APIs, in the providers' real response formats."""

import json
import math

import numpy as np

from planner.providers import routing, weather

SPEED_MPH = 60


def encode_polyline6(points) -> str:
    out, previous = [], (0, 0)
    for point in points:
        current = tuple(round(v * 1e6) for v in point)
        for now, before in zip(current, previous, strict=True):
            value = (now - before) << 1
            value = ~value if value < 0 else value
            while value >= 0x20:
                out.append(chr((0x20 | (value & 0x1F)) + 63))
                value >>= 5
            out.append(chr(value + 63))
        previous = current
    return "".join(out)


def _valhalla_trip(stops, bulge=0.0):
    """Straight lines between stops, optionally bowed north by `bulge` degrees."""
    points = []
    for a, b in zip(stops, stops[1:], strict=False):
        t = np.linspace(0, 1, 200)[:, None]
        points.append(np.array(a) * (1 - t) + np.array(b) * t)
    points = np.vstack(points)
    points[:, 0] += bulge * np.sin(np.linspace(0, math.pi, len(points)))
    miles = routing._cumulative_miles(points)
    half = len(points) // 2
    maneuvers = [
        {
            "begin_shape_index": a,
            "end_shape_index": b,
            "length": miles[b] - miles[a],
            "time": (miles[b] - miles[a]) / SPEED_MPH * 3600,
            "street_names": [road],
        }
        for a, b, road in ((0, half, "I 40"), (half, len(points) - 1, "I 44"))
    ]
    return {
        "legs": [{"shape": encode_polyline6(points), "maneuvers": maneuvers}],
        "summary": {"length": miles[-1]},
    }


class FakeApis:
    """Replacement for `get_json`. `conditions(lat, lon, epoch)` sets the weather."""

    def __init__(self, conditions=None, alternates=2):
        self.conditions = conditions or (lambda lat, lon, epoch: {})
        self.alternates = alternates
        self.calls = []

    def __call__(self, service, url, params, *, cache_seconds):
        self.calls.append((url, params))
        if url == routing.VALHALLA_URL:
            return self._route(json.loads(params["json"]))
        if url == weather.URL:
            return self._weather(params)
        raise AssertionError(f"Unexpected request to {url}")

    def _route(self, request):
        stops = [(loc["lat"], loc["lon"]) for loc in request["locations"]]
        bulges = [1.0, -1.0][: min(self.alternates, request["alternates"])]
        return {
            "trip": _valhalla_trip(stops),
            "alternates": [{"trip": _valhalla_trip(stops, bulge)} for bulge in bulges],
        }

    def _weather(self, params):
        start, end = (
            int(np.datetime64(params[k], "s").astype(int)) for k in ("start_hour", "end_hour")
        )
        hours = range(start, end + 1, 3600)
        result = []
        for lat, lon in zip(
            params["latitude"].split(","), params["longitude"].split(","), strict=True
        ):
            rows = [self.conditions(float(lat), float(lon), hour) for hour in hours]
            result.append(
                {"hourly": {v: [row.get(v, 0) for row in rows] for v in weather.VARIABLES}}
            )
        return result if len(result) > 1 else result[0]
