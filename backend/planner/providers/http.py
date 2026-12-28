"""One cached GET-JSON helper shared by every provider."""

import hashlib
import json
import logging

import httpx
from django.core.cache import cache

from planner.errors import RateLimited, UpstreamError

logger = logging.getLogger(__name__)

_client = httpx.Client(
    timeout=httpx.Timeout(25, connect=8),
    headers={"User-Agent": "weather-truck-routing/1.0"},
    follow_redirects=True,
)
_RETRY_STATUSES = {502, 503, 504}


class BadRequest(UpstreamError):
    """The provider understood the request and refused it (HTTP 4xx)."""


def get_json(service: str, url: str, params: dict, *, cache_seconds: int) -> dict | list:
    digest = hashlib.sha256(json.dumps([url, params], sort_keys=True).encode()).hexdigest()
    key = f"http:{digest}"
    if (cached := cache.get(key)) is not None:
        return cached
    data = _fetch(service, url, params)
    cache.set(key, data, cache_seconds)
    return data


def _fetch(service: str, url: str, params: dict) -> dict | list:
    for attempt in (1, 2):
        try:
            response = _client.get(url, params=params)
        except httpx.HTTPError as exc:
            logger.warning("%s attempt %d failed: %r", service, attempt, exc)
            continue
        if response.status_code in _RETRY_STATUSES:
            logger.warning("%s attempt %d: HTTP %d", service, attempt, response.status_code)
            continue
        if response.status_code == 429:
            raise RateLimited(f"{service} is rate limiting us. Please wait a minute and retry.")
        if response.is_error:
            logger.warning("%s: HTTP %d %s", service, response.status_code, response.text[:300])
            raise BadRequest(f"{service} could not process this request.")
        try:
            return response.json()
        except ValueError as exc:
            raise UpstreamError(f"{service} returned an unreadable response.") from exc
    raise UpstreamError(f"{service} is not responding. Please try again shortly.")
