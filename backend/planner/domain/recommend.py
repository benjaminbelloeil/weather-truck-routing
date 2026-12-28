"""Route ranking, in the brief's order of preference."""

from collections.abc import Iterable
from dataclasses import dataclass

from .risk import Risk


@dataclass(frozen=True)
class RouteScore:
    """What the ranking compares. Rounded, so that sampling noise can't decide a tie."""

    no_travel_miles: int
    severe_miles: int
    high_miles: int
    average_risk: float  # mile-weighted mean level, 0 (Low) to 4 (No Travel)
    minutes: int

    @classmethod
    def of(cls, levels: Iterable[Risk], miles: Iterable[float], seconds: float) -> "RouteScore":
        legs = list(zip(levels, miles, strict=True))
        total = sum(m for _, m in legs)

        def miles_at(level: Risk) -> int:
            return round(sum(m for leg_level, m in legs if leg_level == level))

        return cls(
            no_travel_miles=miles_at(Risk.NO_TRAVEL),
            severe_miles=miles_at(Risk.SEVERE),
            high_miles=miles_at(Risk.HIGH),
            average_risk=round(sum(level * m for level, m in legs) / total, 2) if total else 0.0,
            minutes=round(seconds / 60),
        )

    @property
    def key(self) -> tuple:
        """Lower is better. No Travel is a veto, so it comes before the brief's four criteria."""
        return (
            self.no_travel_miles,
            self.severe_miles,
            self.high_miles,
            self.average_risk,
            self.minutes,
        )


@dataclass(frozen=True)
class Recommendation:
    order: list[int]  # indexes into the input, best first
    best: int | None  # None when no route can be driven safely
    reason: str


def _duration(minutes: int) -> str:
    hours, rest = divmod(minutes, 60)
    return f"{hours}h {rest:02d}m" if hours else f"{rest}m"


def _reason(best: RouteScore, runner_up: RouteScore) -> str:
    """Name the first criterion on which the best route beats the next one."""
    criteria = [
        ("severe_miles", "Fewest Severe miles: {} vs {} on the next best route."),
        ("high_miles", "Severe miles are tied; fewest High miles: {} vs {}."),
        ("average_risk", "Severe and High miles are tied; lowest average risk: {:.2f} vs {:.2f}."),
        ("minutes", "Weather risk is tied across the top routes; this one is fastest: {} vs {}."),
    ]
    for field, text in criteria:
        a, b = getattr(best, field), getattr(runner_up, field)
        if a != b:
            if field == "minutes":
                a, b = _duration(a), _duration(b)
            return text.format(a, b)
    return "The top routes are tied on weather risk and travel time."


def recommend(scores: list[RouteScore], has_no_travel: list[bool]) -> Recommendation:
    """Rank the routes. One with any No Travel checkpoint can never be recommended.

    `has_no_travel` is separate from the score because a short No Travel stretch
    rounds to zero miles and must still veto the route.
    """
    order = sorted(range(len(scores)), key=lambda i: (has_no_travel[i], scores[i].key))
    best = order[0]
    if has_no_travel[best]:
        return Recommendation(
            order,
            None,
            "Every route crosses No Travel conditions for this load. Delay the departure.",
        )
    if len(order) == 1:
        return Recommendation(order, best, "It is the only route available.")
    runner_up = order[1]
    if has_no_travel[runner_up]:
        return Recommendation(
            order, best, "It is the only route that avoids No Travel conditions for this load."
        )
    return Recommendation(order, best, _reason(scores[best], scores[runner_up]))
