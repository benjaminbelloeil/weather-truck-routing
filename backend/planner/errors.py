"""Errors that are meant to reach the user, and how they are rendered."""

from rest_framework.exceptions import APIException, ValidationError
from rest_framework.views import exception_handler as drf_exception_handler


class UpstreamError(APIException):
    """A routing, geocoding or weather provider failed."""

    status_code = 502
    default_detail = "An external service is unavailable. Please try again shortly."


class RateLimited(UpstreamError):
    status_code = 503


class WeatherNeeded(APIException):
    """The free weather API refused us because of its per-IP quota.

    On shared hosting, other tenants can use that quota up. The visitor's browser has its
    own, so the response lists the exact requests we need; the browser makes them and
    repeats its call with the answers attached (see `fetchForecast` in the frontend).
    """

    status_code = 503
    default_detail = "The weather service is rate limiting us. Please wait a minute and retry."

    def __init__(self, urls: list[str]):
        super().__init__()
        self.urls = urls


class Unroutable(APIException):
    """The request is valid but no answer exists for it."""

    status_code = 422


def _first_message(detail, field=""):
    if isinstance(detail, dict):
        key, value = next(iter(detail.items()))
        return _first_message(value, "" if key == "non_field_errors" else str(key))
    if isinstance(detail, list):
        return _first_message(next((d for d in detail if d), ""), field)
    label = field.replace("_", " ").capitalize()
    return f"{label}: {detail}" if label else str(detail)


def exception_handler(exc, context):
    """Every API error has the same shape: {"error": "<one readable sentence>"}."""
    response = drf_exception_handler(exc, context)
    if response is not None:
        detail = exc.detail if isinstance(exc, ValidationError) else response.data.get("detail")
        response.data = {"error": _first_message(detail)}
        if isinstance(exc, WeatherNeeded):
            response.data["weather_urls"] = exc.urls
    return response
