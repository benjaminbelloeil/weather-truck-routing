"""Where along a route the weather is sampled, and which miles each sample stands for."""

from dataclasses import dataclass

import numpy as np

from .geo import Track


@dataclass(frozen=True)
class CheckpointPlan:
    """Arrays with one row per checkpoint.

    Each checkpoint stands for the road from halfway to the previous checkpoint to halfway
    to the next one, so the covered miles always add up to the route's length.
    """

    mile: np.ndarray
    seconds: np.ndarray  # driving time from departure
    points: np.ndarray
    start_mile: np.ndarray
    end_mile: np.ndarray

    def __len__(self) -> int:
        return len(self.mile)

    @property
    def covered_miles(self) -> np.ndarray:
        return self.end_mile - self.start_mile


def plan_checkpoints(track: Track, interval_miles: float) -> CheckpointPlan:
    """Checkpoints at mile 0, every `interval_miles`, and the destination."""
    total = track.total_miles
    miles = np.append(np.arange(0, total, interval_miles), total)
    # A last leg of under a tenth of an interval would only duplicate the destination.
    if len(miles) > 2 and miles[-1] - miles[-2] < interval_miles / 10:
        miles = np.delete(miles, -2)
    edges = np.concatenate([[0], (miles[1:] + miles[:-1]) / 2, [total]])
    return CheckpointPlan(
        mile=miles,
        seconds=track.seconds_at(miles),
        points=track.at(miles),
        start_mile=edges[:-1],
        end_mile=edges[1:],
    )
