"""What the model returns (via structured outputs) and what it is given.

Draft schemas are deliberately loose (no numeric bounds): bounds live in `validate`, so a
model that drifts produces a clear issue list instead of a schema error we can't explain.
"""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import BaseModel, Field


class DraftExercise(BaseModel):
    exercise_id: str = Field(description="Must be an id from the candidate list")
    sets: int
    rep_min: int = Field(description="Seconds instead of reps for timed exercises")
    rep_max: int
    rest_sec: int
    target_rir: int = Field(description="Reps in reserve on working sets, usually 1-3")


class WorkoutDraft(BaseModel):
    name: str = Field(description="Short title, e.g. 'Upper body, knee-friendly'")
    rationale: str = Field(description="One or two sentences on why this fits the request")
    exercises: list[DraftExercise] = Field(description="In the order to perform them")


class SwapPick(BaseModel):
    exercise_id: str = Field(description="Must be an id from the candidate list")
    reason: str = Field(description="One short sentence tied to the user's reason")


class SwapDraft(BaseModel):
    picks: list[SwapPick] = Field(description="Best first; at most 3")


@dataclass(frozen=True, slots=True)
class Candidate:
    """An exercise the model may choose, with what the user has done with it."""

    id: str
    name: str
    pattern: str
    primary_muscle: str
    equipment: str
    is_compound: bool
    is_timed: bool
    is_bodyweight: bool
    recent_sessions: int
    last_load_kg: float | None


@dataclass(frozen=True, slots=True)
class WorkoutContext:
    request: str
    minutes: int
    goal: str
    experience: str
    candidates: tuple[Candidate, ...]


@dataclass(frozen=True, slots=True)
class SwapContext:
    reason: str
    current: Candidate
    candidates: tuple[Candidate, ...]
