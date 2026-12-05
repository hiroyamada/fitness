"""Plain data types the engine works on. No I/O, no framework imports."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class SetType(StrEnum):
    WARMUP = "warmup"
    WORKING = "working"
    DROP = "drop"


@dataclass(frozen=True, slots=True)
class LoggedSet:
    load_kg: float
    reps: int
    rir: int | None = None
    set_type: SetType = SetType.WORKING


@dataclass(frozen=True, slots=True)
class ExerciseTarget:
    """What the plan asked for on one exercise in one session."""

    load_kg: float
    rep_min: int
    rep_max: int
    target_rir: int
    sets: int
    load_increment_kg: float = 2.5
    consecutive_misses: int = 0
    # Bodyweight/timed work with no external load progresses the rep (or seconds) range instead.
    rep_step: int = 0

    def __post_init__(self) -> None:
        if not 0 < self.rep_min <= self.rep_max:
            raise ValueError("need 0 < rep_min <= rep_max")
        if self.load_increment_kg <= 0:
            raise ValueError("load_increment_kg must be positive")
        if self.sets < 1:
            raise ValueError("sets must be >= 1")


class Decision(StrEnum):
    INCREASE_LOAD = "increase_load"
    INCREASE_REPS = "increase_reps"
    CHASE_REPS = "chase_reps"
    HOLD = "hold"
    DELOAD = "deload"


@dataclass(frozen=True, slots=True)
class Progression:
    """The engine's recommendation for the next session, with a human-readable reason."""

    decision: Decision
    next: ExerciseTarget
    reason: str
