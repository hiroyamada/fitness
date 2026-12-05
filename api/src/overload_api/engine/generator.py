"""Rule-based program generation.

profile + exercise library + training history -> split, days, exercise slots, targets.

History matters: if you've been doing an exercise, the generator prefers it for that
movement slot and starts from the weight you last used, instead of making you recalibrate.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum


class Goal(StrEnum):
    HYPERTROPHY = "hypertrophy"
    STRENGTH = "strength"


class Experience(StrEnum):
    BEGINNER = "beginner"
    INTERMEDIATE = "intermediate"
    ADVANCED = "advanced"


@dataclass(frozen=True, slots=True)
class GenProfile:
    goal: Goal
    experience: Experience
    days_per_week: int
    session_minutes: int
    equipment: frozenset[str]

    def __post_init__(self) -> None:
        if not 1 <= self.days_per_week <= 6:
            raise ValueError("days_per_week must be 1..6")
        if self.session_minutes < 20:
            raise ValueError("session_minutes must be >= 20")


@dataclass(frozen=True, slots=True)
class ExerciseInfo:
    id: str
    pattern: str
    equipment: str
    is_compound: bool
    is_bodyweight: bool = False
    is_timed: bool = False


@dataclass(frozen=True, slots=True)
class History:
    """What the user has actually done. Keys are exercise ids."""

    usage: Mapping[str, int] = field(default_factory=dict)  # sessions containing it (recent)
    last_load_kg: Mapping[str, float] = field(default_factory=dict)  # heaviest load, last session


@dataclass(frozen=True, slots=True)
class PlannedSlot:
    exercise_id: str
    sets: int
    rep_min: int
    rep_max: int
    target_rir: int
    rest_sec: int
    load_kg: float | None  # None -> calibrate on first session


@dataclass(frozen=True, slots=True)
class PlannedDay:
    name: str
    kind: str
    slots: tuple[PlannedSlot, ...]


@dataclass(frozen=True, slots=True)
class PlannedProgram:
    split: str
    days: tuple[PlannedDay, ...]


# Movement slots per day type, in priority order (later slots are dropped first to fit time).
DAY_SLOTS: dict[str, tuple[str, ...]] = {
    "full": (
        "squat",
        "h_push",
        "v_pull",
        "hinge",
        "side_delt",
        "h_pull",
        "biceps",
        "triceps",
        "core",
    ),
    "upper": (
        "h_push",
        "v_pull",
        "incline_push",
        "h_pull",
        "side_delt",
        "biceps",
        "triceps",
        "rear_delt",
    ),
    "lower": ("squat", "hinge", "knee_ext", "knee_flex", "calves", "glute", "core"),
    "push": ("h_push", "v_push", "incline_push", "side_delt", "triceps", "chest_iso", "side_delt"),
    "pull": ("v_pull", "h_pull", "rear_delt", "biceps", "lat_iso", "biceps", "core"),
    "legs": ("squat", "hinge", "knee_ext", "knee_flex", "lunge", "calves", "core"),
}

SPLITS: dict[int, tuple[str, tuple[tuple[str, str], ...]]] = {
    1: ("full_body", (("Full Body", "full"),)),
    2: ("full_body", (("Full Body A", "full"), ("Full Body B", "full"))),
    3: ("full_body", (("Full Body A", "full"), ("Full Body B", "full"), ("Full Body C", "full"))),
    4: (
        "upper_lower",
        (("Upper A", "upper"), ("Lower A", "lower"), ("Upper B", "upper"), ("Lower B", "lower")),
    ),
    5: (
        "ppl_upper_lower",
        (
            ("Push", "push"),
            ("Pull", "pull"),
            ("Legs", "legs"),
            ("Upper", "upper"),
            ("Lower", "lower"),
        ),
    ),
    6: (
        "ppl",
        (
            ("Push A", "push"),
            ("Pull A", "pull"),
            ("Legs A", "legs"),
            ("Push B", "push"),
            ("Pull B", "pull"),
            ("Legs B", "legs"),
        ),
    ),
}

SECONDS_PER_REP_SET = 45  # time under tension + setup, rough
KNOWN_MIN_SESSIONS = 3  # recent sessions before an exercise counts as "one you do"


def _targets(ex: ExerciseInfo, p: GenProfile) -> tuple[int, int, int, int, int]:
    """(sets, rep_min, rep_max, rir, rest_sec)"""
    if ex.is_timed:
        sets, lo, hi, rir, rest = 3, 30, 60, 2, 60
    elif ex.pattern == "core":
        sets, lo, hi, rir, rest = 3, 10, 15, 2, 60
    elif ex.is_compound:
        if p.goal is Goal.STRENGTH:
            sets, lo, hi, rir, rest = 4, 4, 6, 2, 180
        else:
            sets, lo, hi, rir, rest = 3, 6, 10, 2, 150
    elif p.goal is Goal.STRENGTH:
        sets, lo, hi, rir, rest = 3, 8, 12, 2, 90
    else:
        sets, lo, hi, rir, rest = 3, 10, 15, 1, 90

    if p.experience is Experience.BEGINNER:
        sets, rir = max(2, sets - 1), rir + 1
    elif p.experience is Experience.ADVANCED and ex.is_compound:
        sets += 1
    return sets, lo, hi, rir, rest


def slot_minutes(sets: int, rest_sec: int) -> float:
    """Rough wall-clock minutes for one exercise: work + rest per set, plus a transition."""
    return sets * (rest_sec + SECONDS_PER_REP_SET) / 60 + 1.5


def _minutes(slot: PlannedSlot) -> float:
    return slot_minutes(slot.sets, slot.rest_sec)


def _available(ex: ExerciseInfo, p: GenProfile) -> bool:
    return ex.equipment == "bodyweight" or ex.equipment in p.equipment


def generate(
    profile: GenProfile, library: Sequence[ExerciseInfo], history: History | None = None
) -> PlannedProgram:
    history = history or History()
    split, day_specs = SPLITS[profile.days_per_week]
    by_pattern: dict[str, list[ExerciseInfo]] = {}
    for ex in library:
        if _available(ex, profile):
            by_pattern.setdefault(ex.pattern, []).append(ex)

    used_in_program: Counter[str] = Counter()
    days: list[PlannedDay] = []

    for name, kind in day_specs:
        chosen: list[PlannedSlot] = []
        used_today: set[str] = set()
        for pattern in DAY_SLOTS[kind]:
            candidates = [e for e in by_pattern.get(pattern, []) if e.id not in used_today]
            if not candidates:
                continue

            # Known exercises first (unused-in-program before reused), then unfamiliar ones.
            # With no history this degrades to "spread variety across repeated day types".
            def rank(e: ExerciseInfo) -> tuple[int, int, bool, str]:
                known = history.usage.get(e.id, 0) >= KNOWN_MIN_SESSIONS
                reused = used_in_program[e.id] > 0
                bucket = (0 if not reused else 1) if known else (2 if not reused else 3)
                return (bucket, -history.usage.get(e.id, 0), not e.is_compound, e.id)

            ex = min(candidates, key=rank)
            sets, lo, hi, rir, rest = _targets(ex, profile)
            load = history.last_load_kg.get(ex.id)
            if load is None and ex.is_bodyweight:
                load = 0.0
            chosen.append(PlannedSlot(ex.id, sets, lo, hi, rir, rest, load))
            used_today.add(ex.id)
            used_in_program[ex.id] += 1

        # Fit the time budget by dropping lowest-priority slots (keep at least 3).
        while len(chosen) > 3 and sum(map(_minutes, chosen)) > profile.session_minutes:
            dropped = chosen.pop()
            used_in_program[dropped.exercise_id] -= 1
        days.append(PlannedDay(name, kind, tuple(chosen)))

    return PlannedProgram(split, tuple(days))
