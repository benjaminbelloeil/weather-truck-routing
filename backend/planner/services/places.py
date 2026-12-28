"""US place lookups backed by a bundled GeoNames extract (every city above 1,000 people)."""

import json
from functools import cached_property, lru_cache
from pathlib import Path

import numpy as np

from planner.domain.geo import nearest

DATA = Path(__file__).resolve().parent.parent / "data/us_cities.json"


class Gazetteer:
    """Cities ordered by population, largest first."""

    def __init__(self, rows: list[list]):
        self.names = [f"{name}, {state}" for name, state, *_ in rows]
        self.points = np.array([row[2:4] for row in rows])
        self.population = np.array([row[4] for row in rows])
        self.timezones = [row[5] for row in rows]

    @cached_property
    def _search_keys(self) -> list[str]:
        return [_normalize(name) for name in self.names]

    def suggest(self, query: str, limit: int = 6) -> list[dict]:
        """Prefix match on "city state"; bigger cities first."""
        needle = _normalize(query)
        if not needle:
            return []
        matches = (i for i, key in enumerate(self._search_keys) if key.startswith(needle))
        return [self._place(i) for i, _ in zip(matches, range(limit), strict=False)]

    def nearest(self, points: np.ndarray) -> np.ndarray:
        """Index of the closest city for each (lat, lon) row."""
        return nearest(points, self.points)[0]

    def timezone_at(self, lat: float, lon: float) -> str:
        return self.timezones[self.nearest(np.array([[lat, lon]]))[0]]

    def _place(self, i: int) -> dict:
        lat, lon = self.points[i].tolist()
        return {"name": self.names[i], "lat": lat, "lon": lon, "timezone": self.timezones[i]}


def _normalize(text: str) -> str:
    return " ".join(text.lower().replace(",", " ").replace(".", "").split())


@lru_cache(maxsize=1)
def gazetteer() -> Gazetteer:
    return Gazetteer(json.loads(DATA.read_text(encoding="utf-8")))
