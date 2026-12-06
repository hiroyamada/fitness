"""Pydantic request/response models: the OpenAPI schema the app's TS types are generated from."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

GoalT = Literal["hypertrophy", "strength"]
ExperienceT = Literal["beginner", "intermediate", "advanced"]
EquipmentT = Literal["barbell", "dumbbell", "cable", "machine"]
UnitT = Literal["kg", "lbs"]
SetTypeT = Literal["warmup", "working", "drop"]
SideT = Literal["left", "right"]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- exercises ---------------------------------------------------------------


class ExerciseOut(ORM):
    id: str
    name: str
    primary_muscle: str
    secondary_muscles: list[str]
    equipment: str
    pattern: str
    is_compound: bool
    load_increment_kg: float
    is_bodyweight: bool
    is_timed: bool
    is_custom: bool


class ExerciseCreate(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    primary_muscle: str
    secondary_muscles: list[str] = []
    equipment: Literal["barbell", "dumbbell", "cable", "machine", "bodyweight"]
    pattern: str
    is_compound: bool = False
    is_bodyweight: bool = False
    is_timed: bool = False
    load_increment_kg: float = Field(default=2.5, gt=0)


# --- profile -----------------------------------------------------------------


class ProfileIn(BaseModel):
    goal: GoalT = "hypertrophy"
    experience: ExperienceT = "intermediate"
    days_per_week: int = Field(default=4, ge=1, le=6)
    session_minutes: int = Field(default=60, ge=20, le=180)
    equipment: list[EquipmentT] = ["barbell", "dumbbell", "cable", "machine"]
    unit: UnitT = "kg"
    timezone: str = "UTC"


class ProfileOut(ProfileIn, ORM):
    pass


# --- program -----------------------------------------------------------------


class ProgramExerciseOut(ORM):
    id: int
    exercise: ExerciseOut
    order: int
    superset_group: int | None
    sets: int
    rep_min: int
    rep_max: int
    target_rir: int
    rest_sec: int
    load_kg: float | None
    notes: str | None = None


class ProgramDayOut(ORM):
    id: int
    day_index: int
    name: str
    kind: str
    exercises: list[ProgramExerciseOut]
    done_this_week: bool = False


class ProgramOut(ORM):
    id: int
    name: str | None = None
    notes: str | None = None
    adaptive_volume: bool = True
    split: str
    mesocycle: int
    current_week: int
    weeks_per_mesocycle: int
    is_deload_week: bool
    days: list[ProgramDayOut]


class ProgramExercisePatch(BaseModel):
    exercise_id: str | None = None
    sets: int | None = Field(default=None, ge=1, le=10)
    rep_min: int | None = Field(default=None, ge=1, le=100)
    rep_max: int | None = Field(default=None, ge=1, le=100)
    target_rir: int | None = Field(default=None, ge=0, le=5)
    rest_sec: int | None = Field(default=None, ge=0, le=600)
    load_kg: float | None = Field(default=None, ge=0)
    notes: str | None = Field(default=None, max_length=500)


class PlanExerciseIn(BaseModel):
    """One exercise in a written plan. `exercise` is a catalog id or exact name."""

    exercise: str = Field(min_length=1)
    sets: int = Field(ge=1, le=10)
    rep_min: int = Field(ge=1, le=100)
    rep_max: int = Field(ge=1, le=100)
    rest_sec: int = Field(default=120, ge=0, le=600)
    target_rir: int = Field(default=2, ge=0, le=5)
    load_kg: float | None = Field(default=None, ge=0, description="None = calibrate on first use")
    notes: str | None = Field(default=None, max_length=500)


class PlanDayIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    kind: str | None = Field(default=None, description="full|upper|lower|push|pull|legs")
    exercises: list[PlanExerciseIn] = Field(min_length=1, max_length=15)


class PlanIn(BaseModel):
    """A complete written plan. Days run in this order each week."""

    name: str = Field(min_length=1, max_length=80)
    notes: str | None = Field(default=None, max_length=2000)
    days: list[PlanDayIn] = Field(min_length=1, max_length=7)


class TodayOut(BaseModel):
    program_id: int | None
    program_name: str | None = None
    adaptive_volume: bool = True
    day: ProgramDayOut | None
    week: int | None
    mesocycle: int | None
    is_deload_week: bool
    active_session_id: str | None


# --- sessions ----------------------------------------------------------------


class Readiness(BaseModel):
    sleep: int = Field(ge=1, le=5)
    stress: int = Field(ge=1, le=5)
    soreness: int = Field(ge=1, le=5)


class SessionStart(BaseModel):
    id: str | None = Field(default=None, description="Client-generated UUID (idempotency)")
    program_day_id: int
    readiness: Readiness | None = None


class PrevSet(BaseModel):
    load_kg: float
    reps: int


class PlanItem(BaseModel):
    program_exercise_id: int | None
    exercise_id: str
    name: str
    order: int
    superset_group: int | None
    sets: int
    rep_min: int
    rep_max: int
    target_rir: int
    rest_sec: int
    load_kg: float | None
    load_increment_kg: float
    is_timed: bool
    is_bodyweight: bool
    previous: list[PrevSet] = []
    notes: str | None = None


class SetIn(BaseModel):
    exercise_id: str
    exercise_order: int = Field(ge=0)
    set_index: int = Field(ge=0)
    set_type: SetTypeT = "working"
    load_kg: float = Field(ge=0, le=1000)
    reps: int = Field(ge=0, le=1000)
    rir: int | None = Field(default=None, ge=0, le=10)
    side: SideT | None = None
    superset_group: int | None = None
    completed_at: datetime | None = None


class SetOut(SetIn, ORM):
    id: str


class LoadState(BaseModel):
    load_kg: float | None
    rep_min: int
    rep_max: int


class Change(BaseModel):
    program_exercise_id: int
    exercise_id: str
    exercise_name: str
    decision: str  # engine Decision values + calibrated | skipped | deload_week
    reason: str
    missed: bool = False
    before: LoadState
    after: LoadState


class PR(BaseModel):
    exercise_id: str
    exercise_name: str
    e1rm_kg: float
    previous_best_kg: float


class Totals(BaseModel):
    sets: int
    volume_kg: float
    duration_sec: int


class PlanItemReplace(BaseModel):
    exercise_id: str


class SessionOut(ORM):
    id: str
    name: str
    program_day_id: int | None
    mesocycle: int | None
    week: int | None
    started_at: datetime
    finished_at: datetime | None
    source: str
    readiness: Readiness | None
    plan: list[PlanItem]
    sets: list[SetOut]
    changes: list[Change]


class SessionListItem(BaseModel):
    id: str
    name: str
    started_at: datetime
    finished_at: datetime | None
    source: str
    set_count: int
    exercise_count: int
    volume_kg: float


class FinishOut(BaseModel):
    session: SessionOut
    changes: list[Change]
    prs: list[PR]
    totals: Totals
    week_completed: bool
    program_week: int | None
    program_mesocycle: int | None
    week_notes: list[str] = []


# --- analytics ---------------------------------------------------------------


class VolumePoint(BaseModel):
    week_start: date
    muscle: str
    sets: float


class E1rmPoint(BaseModel):
    date: date
    session_id: str
    e1rm_kg: float
    load_kg: float
    reps: int


class LiftSummary(BaseModel):
    exercise_id: str
    name: str
    sessions: int
    latest_e1rm_kg: float
    change_4w_kg: float | None
    sparkline: list[float]


class Overview(BaseModel):
    sessions_total: int
    sessions_this_week: int
    sets_this_week: int
    streak_weeks: int
    first_session: datetime | None
    top_lifts: list[LiftSummary]


class ExerciseHistoryEntry(BaseModel):
    session_id: str
    date: datetime
    sets: list[SetOut]
    best_e1rm_kg: float


# --- custom sessions & AI ------------------------------------------------------


class CustomItem(BaseModel):
    """One exercise in a session that isn't from the program (AI-made or hand-built)."""

    exercise_id: str
    sets: int = Field(ge=1, le=10)
    rep_min: int = Field(ge=1, le=300, description="Seconds for timed exercises")
    rep_max: int = Field(ge=1, le=300)
    rest_sec: int = Field(ge=0, le=600)
    target_rir: int = Field(ge=0, le=5)


class CustomSessionStart(BaseModel):
    id: str | None = Field(default=None, description="Client-generated UUID (idempotency)")
    name: str = Field(min_length=1, max_length=80)
    items: list[CustomItem] = Field(min_length=1, max_length=12)


class AIStatus(BaseModel):
    configured: bool
    model: str


class WorkoutRequest(BaseModel):
    prompt: str = Field(max_length=500, description="What the lifter wants, in their words")
    minutes: int | None = Field(default=None, ge=15, le=150, description="Defaults to profile")


class ProposalItem(CustomItem):
    name: str
    primary_muscle: str
    equipment: str
    is_timed: bool
    is_bodyweight: bool
    load_kg: float | None = Field(description="From history; null means calibrate")
    familiar: bool = Field(description="Done recently")


class WorkoutProposal(BaseModel):
    name: str
    rationale: str
    minutes: int
    items: list[ProposalItem]
    adjustments: list[str] = Field(description="What the app changed in the model's draft")


class SwapRequest(BaseModel):
    reason: str = Field(default="", max_length=300)


class SwapSuggestion(BaseModel):
    exercise_id: str
    name: str
    equipment: str
    reason: str
    familiar: bool


class SwapSuggestions(BaseModel):
    suggestions: list[SwapSuggestion]
