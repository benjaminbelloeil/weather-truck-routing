"""Geometry on (lat, lon) arrays, and `Track`: a path that knows distance and time."""

from dataclasses import dataclass

import numpy as np

EARTH_RADIUS_MILES = 3958.8
MILES_PER_DEGREE = 69.0


def haversine_miles(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Great-circle distance; broadcasts over arrays whose last axis is (lat, lon)."""
    a, b = np.radians(a), np.radians(b)
    d = (b - a) / 2
    h = np.sin(d[..., 0]) ** 2 + np.cos(a[..., 0]) * np.cos(b[..., 0]) * np.sin(d[..., 1]) ** 2
    return 2 * EARTH_RADIUS_MILES * np.arcsin(np.sqrt(np.clip(h, 0, 1)))


def _unit_vectors(points: np.ndarray) -> np.ndarray:
    lat, lon = np.radians(points).T
    return np.stack([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)], axis=1)


def nearest(points: np.ndarray, targets: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """For each point, the index of the closest target and the distance to it in miles.

    Compares dot products of unit vectors, which needs a fraction of haversine's memory.
    """
    cosine = _unit_vectors(points) @ _unit_vectors(targets).T
    index = cosine.argmax(axis=1)
    half_chord = np.sqrt(np.clip((1 - cosine[np.arange(len(points)), index]) / 2, 0, 1))
    return index, 2 * EARTH_RADIUS_MILES * np.arcsin(half_chord)


@dataclass(frozen=True)
class Track:
    """A driven path. `miles` and `seconds` are cumulative and match `points` row by row."""

    points: np.ndarray  # (n, 2) lat, lon
    miles: np.ndarray  # (n,)
    seconds: np.ndarray  # (n,)

    @property
    def total_miles(self) -> float:
        return float(self.miles[-1])

    @property
    def total_seconds(self) -> float:
        return float(self.seconds[-1])

    def at(self, miles: np.ndarray | float) -> np.ndarray:
        """Position(s) after driving `miles`."""
        return np.stack([np.interp(miles, self.miles, self.points[:, i]) for i in (0, 1)], axis=-1)

    def seconds_at(self, miles: np.ndarray | float) -> np.ndarray:
        return np.interp(miles, self.miles, self.seconds)

    def slice(self, start: float, end: float) -> np.ndarray:
        """The path between two mile marks, including both exact end points."""
        inside = self.points[(self.miles > start) & (self.miles < end)]
        return np.vstack([self.at(start), inside, self.at(end)])


def simplify(points: np.ndarray, tolerance_miles: float) -> np.ndarray:
    """Douglas-Peucker line simplification. Keeps both end points."""
    scale = MILES_PER_DEGREE * np.array([1.0, np.cos(np.radians(points[:, 0].mean()))])
    xy = points * scale
    keep = np.zeros(len(points), dtype=bool)
    keep[[0, -1]] = True
    stack = [(0, len(points) - 1)]
    while stack:
        first, last = stack.pop()
        if last - first < 2:
            continue
        inner = xy[first + 1 : last] - xy[first]
        chord = xy[last] - xy[first]
        length_sq = chord @ chord
        along = np.clip(inner @ chord / length_sq, 0, 1) if length_sq else np.zeros(len(inner))
        distance = np.hypot(*(inner - along[:, None] * chord).T)
        worst = int(distance.argmax())
        if distance[worst] > tolerance_miles:
            split = first + 1 + worst
            keep[split] = True
            stack += [(first, split), (split, last)]
    return points[keep]


def overlap(a: Track, b: Track, tolerance_miles: float = 1.5) -> float:
    """Share of `a` (0-1) that runs along `b`."""
    a_points = a.at(np.linspace(0, a.total_miles, 200))
    # b's spacing must stay below the tolerance, or gaps would look like divergence.
    b_points = b.at(np.linspace(0, b.total_miles, max(200, int(b.total_miles))))
    _, distance = nearest(a_points, b_points)
    return float((distance <= tolerance_miles).mean())
