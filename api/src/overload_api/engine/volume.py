"""Weekly sets per muscle across a mesocycle."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

MAX_WEEKLY_SETS = 22
MIN_WEEKLY_SETS = 4
DELOAD_SET_FACTOR = 0.5


class Trend(StrEnum):
    IMPROVED = "improved"
    HELD = "held"
    DROPPED = "dropped"


@dataclass(frozen=True, slots=True)
class MuscleWeek:
    sets: int
    trend: Trend  # e.g. from best e1RM vs last week on that muscle's lifts
    soreness: int  # 1..5, average for the week
    drops_in_a_row: int = 0


@dataclass(frozen=True, slots=True)
class VolumeDecision:
    next_sets: int
    deload: bool
    drops_in_a_row: int
    reason: str


def next_week(week: MuscleWeek, *, is_deload_week: bool = False) -> VolumeDecision:
    if is_deload_week:
        sets = max(MIN_WEEKLY_SETS, round(week.sets * DELOAD_SET_FACTOR))
        return VolumeDecision(sets, True, 0, "Planned deload week — half the sets.")

    if week.trend is Trend.DROPPED:
        drops = week.drops_in_a_row + 1
        if drops >= 2:
            sets = max(MIN_WEEKLY_SETS, round(week.sets * DELOAD_SET_FACTOR))
            return VolumeDecision(sets, True, 0, "Performance dropped two weeks running → deload.")
        return VolumeDecision(week.sets, False, drops, "Performance dipped → holding volume.")

    if week.soreness >= 4:
        return VolumeDecision(week.sets, False, 0, "Still sore → holding volume.")

    bump = 2 if week.trend is Trend.IMPROVED and week.soreness <= 2 else 1
    sets = min(MAX_WEEKLY_SETS, week.sets + bump)
    reason = (
        f"Recovering well → +{sets - week.sets} set(s)."
        if sets > week.sets
        else "At the weekly set ceiling → holding."
    )
    return VolumeDecision(sets, False, 0, reason)
