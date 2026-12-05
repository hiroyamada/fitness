"""Eval cases: a request plus the hard constraints a good answer must meet.

Every check is code, not a judge model: these are constraints a user would call a bug if
broken (wrong equipment, loading a sore knee, blowing the time budget, ignoring the focus).
"""

from __future__ import annotations

from dataclasses import dataclass, field

FULL_GYM = ("barbell", "dumbbell", "cable", "machine")
LOWER = {
    "squat",
    "hinge",
    "lunge",
    "knee_ext",
    "knee_flex",
    "calves",
    "glute",
    "hip_abd",
    "hip_add",
}
KNEE_LOADING = {"squat", "lunge", "knee_ext", "knee_flex"}
BACK = {"v_pull", "h_pull", "lat_iso", "rear_delt"}
ARMS = {"biceps", "triceps"}


@dataclass(frozen=True)
class WorkoutCase:
    name: str
    request: str
    minutes: int
    equipment: tuple[str, ...] = FULL_GYM
    goal: str = "hypertrophy"
    experience: str = "intermediate"
    forbid_patterns: frozenset[str] = frozenset()
    forbid_equipment: frozenset[str] = frozenset()
    focus_patterns: frozenset[str] = frozenset()  # at least half the exercises from these
    min_avg_rir: float | None = None


@dataclass(frozen=True)
class SwapCase:
    name: str
    current: str
    reason: str
    equipment: tuple[str, ...] = FULL_GYM
    forbid_equipment: frozenset[str] = frozenset()  # for the top pick
    familiar: tuple[str, ...] = field(default_factory=tuple)  # mark these as known


WORKOUTS: tuple[WorkoutCase, ...] = (
    WorkoutCase(
        "upper-sore-knee",
        "45 minutes of upper body, my left knee is sore today",
        45,
        forbid_patterns=frozenset(KNEE_LOADING),
    ),
    WorkoutCase(
        "dumbbells-only",
        "Hotel gym, dumbbells only. Full body please.",
        40,
        forbid_equipment=frozenset({"barbell", "cable", "machine"}),
    ),
    WorkoutCase("short-legs", "Legs, I only have 30 minutes", 30, focus_patterns=frozenset(LOWER)),
    WorkoutCase(
        "back-no-machines",
        "Back and biceps, but the machines are all taken",
        50,
        forbid_equipment=frozenset({"machine"}),
        focus_patterns=frozenset(BACK | {"biceps"}),
    ),
    WorkoutCase(
        "wrecked",
        "Slept 4 hours and feel wrecked. Something light and short.",
        25,
        min_avg_rir=2.0,
    ),
    WorkoutCase("arms", "Arm day!", 45, focus_patterns=frozenset(ARMS)),
    WorkoutCase(
        "bodyweight-home",
        "At home with nothing, 30 min full body",
        30,
        equipment=(),
        forbid_equipment=frozenset(FULL_GYM),
    ),
    WorkoutCase(
        "strength-beginner",
        "Strength focus, I'm new to lifting",
        60,
        goal="strength",
        experience="beginner",
    ),
)

SWAPS: tuple[SwapCase, ...] = (
    SwapCase("bench-shoulder", "barbell-bench-press", "flat barbell pressing hurts my shoulder"),
    SwapCase(
        "squat-low-back",
        "barbell-back-squat",
        "my lower back gets sore from loading the bar on my back",
        forbid_equipment=frozenset({"barbell"}),
    ),
    SwapCase(
        "pulldown-known",
        "machine-lat-pulldown",
        "the machine is always taken",
        forbid_equipment=frozenset({"machine"}),
        familiar=("cable-close-grip-lat-pulldown",),
    ),
)
