"""Hourly forecasts from Open-Meteo, for many points at once."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from urllib.parse import urlencode

import numpy as np
from rest_framework.exceptions import ValidationError

from planner.errors import RateLimited, UpstreamError, WeatherNeeded

from .http import get_json

URL = "https://api.open-meteo.com/v1/forecast"
HOUR = 3600
POINTS_PER_REQUEST = 80  # keeps the query string well below common URL limits
CACHE_SECONDS = 900
VARIABLES = (
    "wind_speed_10m",
    "wind_gusts_10m",
    "rain",
    "showers",
    "snowfall",
    "temperature_2m",
)


@dataclass(frozen=True)
class Sample:
    """Conditions, one row per queried (point, time) pair."""

    wind_mph: np.ndarray
    gust_mph: np.ndarray
    rain_in_hr: np.ndarray
    snow_in_hr: np.ndarray
    temperature_f: np.ndarray


@dataclass(frozen=True)
class Forecast:
    start: int  # epoch seconds of the first hour
    values: dict[str, np.ndarray]  # variable -> (points, hours)

    def at(self, point: np.ndarray, epoch: np.ndarray) -> Sample:
        """Conditions at `point` indexes and `epoch` times (arrays that broadcast together).

        Wind and temperature are instantaneous, so they are interpolated between hours.
        Precipitation is reported as the total of the *preceding* hour, so the rate at
        14:20 is the value stamped 15:00.
        """
        hours = (np.asarray(epoch) - self.start) / HOUR
        before = np.floor(hours).astype(int)
        after = before + 1
        weight = hours - before

        def instant(name):
            grid = self.values[name]
            return grid[point, before] * (1 - weight) + grid[point, after] * weight

        def hourly_total(name):
            return self.values[name][point, after]

        return Sample(
            wind_mph=instant("wind_speed_10m"),
            gust_mph=hourly_total("wind_gusts_10m"),  # also a maximum over the preceding hour
            rain_in_hr=hourly_total("rain") + hourly_total("showers"),
            snow_in_hr=hourly_total("snowfall"),
            temperature_f=instant("temperature_2m"),
        )


def _iso_hour(epoch: int) -> str:
    return str(np.datetime64(epoch, "s").astype("datetime64[m]"))


def _params(chunk: np.ndarray, start: int, end: int) -> dict:
    return {
        "latitude": ",".join(f"{lat:.2f}" for lat in chunk[:, 0]),
        "longitude": ",".join(f"{lon:.2f}" for lon in chunk[:, 1]),
        "hourly": ",".join(VARIABLES),
        "start_hour": _iso_hour(start),
        "end_hour": _iso_hour(end),
        "timezone": "GMT",
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
        "temperature_unit": "fahrenheit",
    }


def _responses(requests: list[dict]) -> list:
    """Make the requests ourselves, or ask the browser to if our quota is used up."""

    def load(params: dict):
        return get_json("The weather service", URL, params, cache_seconds=CACHE_SECONDS)

    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            return list(pool.map(load, requests))
    except RateLimited as exc:
        raise WeatherNeeded([f"{URL}?{urlencode(params)}" for params in requests]) from exc


def _parse(responses: list, spots: int, hours: int) -> dict[str, np.ndarray]:
    """Variable -> (spots, hours). Raises ValueError unless every response fits the request."""
    try:
        # A request for one point is answered with a bare object instead of a list.
        locations = [loc for r in responses for loc in (r if isinstance(r, list) else [r])]
        values = {
            name: np.array([loc["hourly"][name] for loc in locations], dtype=float)
            for name in VARIABLES
        }
    except (KeyError, TypeError) as exc:
        raise ValueError("unexpected forecast format") from exc
    if any(grid.shape != (spots, hours) for grid in values.values()):
        raise ValueError("forecast does not match the request")
    return values


def fetch_forecast(
    points: np.ndarray, first_epoch: float, last_epoch: float, supplied: list | None = None
) -> Forecast:
    """Forecast for (n, 2) lat/lon `points`, covering every time in [first, last].

    `supplied` are responses the browser fetched after a `WeatherNeeded` error. They only
    ever affect that caller's own result, so they are checked for shape but never cached.
    """
    start = int(first_epoch // HOUR) * HOUR
    end = int(last_epoch // HOUR + 1) * HOUR
    # Routes share roads: request each spot (to ~0.7 mi) once.
    spots, index = np.unique(np.round(points, 2), axis=0, return_inverse=True)
    chunks = [spots[i : i + POINTS_PER_REQUEST] for i in range(0, len(spots), POINTS_PER_REQUEST)]

    requests = [_params(chunk, start, end) for chunk in chunks]
    responses = _responses(requests) if supplied is None else supplied
    try:
        values = _parse(responses, len(spots), (end - start) // HOUR + 1)
    except ValueError as exc:
        if supplied is not None:
            raise ValidationError("The forecast data does not match this trip.") from exc
        raise UpstreamError("The weather service returned an unexpected response.") from exc
    values = {name: grid[index.ravel()] for name, grid in values.items()}
    # Some models leave out showers or gusts; the values that decide risk must be there.
    values["showers"] = np.nan_to_num(values["showers"])
    if any(np.isnan(values[name]).any() for name in ("wind_speed_10m", "rain", "snowfall")):
        raise UpstreamError("The weather service has no complete forecast for this trip yet.")
    return Forecast(start, values)
