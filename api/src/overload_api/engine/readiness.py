"""Daily readiness check-in -> how much of today's planned work to do."""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Readiness:
    sleep: int  # 1 (awful) .. 5 (great)
    stress: int  # 1 (calm) .. 5 (very stressed)
    soreness: int  # 1 (fresh) .. 5 (very sore), for today's muscles

    def __post_init__(self) -> None:
        for name in ("sleep", "stress", "soreness"):
            v = getattr(self, name)
            if not 1 <= v <= 5:
                raise ValueError(f"{name} must be 1..5, got {v}")


@dataclass(frozen=True, slots=True)
class Adjustment:
    score: float  # 0 (wrecked) .. 1 (ready)
    set_multiplier: float  # 0.7 .. 1.0, never above plan
    extra_rir: int  # 0 or 1
    reason: str


def score(r: Readiness) -> float:
    sleep = (r.sleep - 1) / 4
    calm = (5 - r.stress) / 4
    fresh = (5 - r.soreness) / 4
    return round(0.4 * sleep + 0.25 * calm + 0.35 * fresh, 3)


def adjust(r: Readiness) -> Adjustment:
    s = score(r)
    if s >= 0.6:
        return Adjustment(s, 1.0, 0, "Good to go — full session.")
    if s >= 0.35:
        return Adjustment(s, 0.85, 0, "A bit run down — trimming ~15% of sets.")
    return Adjustment(s, 0.7, 1, "Low readiness — fewer sets and one more rep in reserve.")


def adjusted_sets(planned: int, adj: Adjustment) -> int:
    """Apply the multiplier, keeping at least one set."""
    return max(1, math.floor(planned * adj.set_multiplier + 0.5))
