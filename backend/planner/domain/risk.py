"""Weather risk rules from the assessment brief. This is their only definition in the codebase.

`classify` gives the discrete level of one checkpoint. `risk_scores` is the same rule set
as a continuous 0-5 scale for the heatmap, where floor(score) equals the discrete level.
"""

from dataclasses import dataclass
from enum import IntEnum

import numpy as np


class Risk(IntEnum):
    LOW = 0
    MODERATE = 1
    HIGH = 2
    SEVERE = 3
    NO_TRAVEL = 4


# Value at which each level above LOW starts: moderate, high, severe, no travel.
WIND_MPH = (25, 35, 45, 55)
RAIN_IN_HR = (0.10, 0.25, 0.50, 1.00)
SNOW_IN_HR = (0.5, 1.0, 2.0, 3.0)

SEVERE_WIND_MAX_LOAD_LBS = 30_000  # heavier + severe wind -> no travel
HIGH_WIND_MAX_LOAD_LBS = 40_000  # heavier + high wind -> severe


@dataclass(frozen=True)
class Conditions:
    wind_mph: float
    rain_in_hr: float
    snow_in_hr: float


@dataclass(frozen=True)
class Assessment:
    level: Risk
    wind: Risk
    rain: Risk
    snow: Risk

    @property
    def drivers(self) -> list[str]:
        """The conditions responsible for the overall level (empty when Low)."""
        if self.level is Risk.LOW:
            return []
        return [name for name in ("wind", "rain", "snow") if getattr(self, name) == self.level]


def wind_risk(mph: float, load_lbs: float) -> Risk:
    level = Risk(sum(mph >= start for start in WIND_MPH))
    if level is Risk.SEVERE and load_lbs > SEVERE_WIND_MAX_LOAD_LBS:
        return Risk.NO_TRAVEL
    if level is Risk.HIGH and load_lbs > HIGH_WIND_MAX_LOAD_LBS:
        return Risk.SEVERE
    return level


def precipitation_risk(rate: float, starts: tuple[float, ...]) -> Risk:
    """Where the brief's bands share an edge (e.g. 0.25) the riskier one wins.

    The exception is No Travel, which the brief defines as strictly above its limit.
    """
    *lower, no_travel = starts
    if rate > no_travel:
        return Risk.NO_TRAVEL
    return Risk(sum(rate >= start for start in lower))


def classify(conditions: Conditions, load_lbs: float) -> Assessment:
    """The overall level is the worst of the individual conditions."""
    wind = wind_risk(conditions.wind_mph, load_lbs)
    rain = precipitation_risk(conditions.rain_in_hr, RAIN_IN_HR)
    snow = precipitation_risk(conditions.snow_in_hr, SNOW_IN_HR)
    return Assessment(level=max(wind, rain, snow), wind=wind, rain=rain, snow=snow)


def _wind_starts_for(load_lbs: float) -> tuple[float, ...]:
    """The load rules expressed as shifted wind thresholds."""
    moderate, high, severe, no_travel = WIND_MPH
    if load_lbs > SEVERE_WIND_MAX_LOAD_LBS:
        no_travel = severe
    if load_lbs > HIGH_WIND_MAX_LOAD_LBS:
        severe = high
    return moderate, high, severe, no_travel


def _score(values: np.ndarray, starts: tuple[float, ...]) -> np.ndarray:
    return np.interp(values, (0, *starts, starts[-1] * 1.25), (0, 1, 2, 3, 4, 5))


def risk_scores(
    wind: np.ndarray, rain: np.ndarray, snow: np.ndarray, load_lbs: float
) -> dict[str, np.ndarray]:
    return {
        "wind": _score(wind, _wind_starts_for(load_lbs)),
        "rain": _score(rain, RAIN_IN_HR),
        "snow": _score(snow, SNOW_IN_HR),
    }
