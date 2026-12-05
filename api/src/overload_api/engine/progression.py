"""Double progression with reps-in-reserve.

Per exercise, after a session:
- every working set at the top of the rep range, no easier than target RIR + 1 -> add load
- any set below the bottom of the range -> a miss; two misses in a row -> back off ~10%
- otherwise -> keep the load and chase reps
Unloaded bodyweight/timed work (load 0 with a rep_step) moves the rep range up instead of load.
"""

from __future__ import annotations

import math
from dataclasses import replace

from overload_api.engine.models import Decision, ExerciseTarget, LoggedSet, Progression, SetType

DELOAD_FACTOR = 0.9
MISSES_BEFORE_DELOAD = 2


def round_to_increment(load_kg: float, increment_kg: float) -> float:
    """Round down to the nearest loadable increment (never rounds a lift up)."""
    steps = math.floor(load_kg / increment_kg + 1e-9)
    return round(steps * increment_kg, 3)


def _fmt(kg: float) -> str:
    return f"{kg:g} kg"


def progress(target: ExerciseTarget, logged: list[LoggedSet]) -> Progression:
    working = [s for s in logged if s.set_type is SetType.WORKING]
    if not working:
        return Progression(Decision.HOLD, target, "No working sets logged; keeping the plan.")

    # A set counts as "top of range" if reps hit rep_max and it wasn't sandbagged.
    def hit_top(s: LoggedSet) -> bool:
        too_easy_ok = s.rir is None or s.rir <= target.target_rir + 1
        return s.reps >= target.rep_max and too_easy_ok

    completed_all = len(working) >= target.sets
    missed = [s for s in working if s.reps < target.rep_min]

    if completed_all and all(hit_top(s) for s in working):
        if target.load_kg == 0 and target.rep_step > 0:
            step = target.rep_step
            nxt = replace(
                target,
                rep_min=target.rep_min + step,
                rep_max=target.rep_max + step,
                consecutive_misses=0,
            )
            return Progression(
                Decision.INCREASE_REPS,
                nxt,
                f"All {len(working)} sets hit {target.rep_max} → "
                f"range moves up to {nxt.rep_min}–{nxt.rep_max}.",
            )
        new_load = round(target.load_kg + target.load_increment_kg, 3)
        nxt = replace(target, load_kg=new_load, consecutive_misses=0)
        return Progression(
            Decision.INCREASE_LOAD,
            nxt,
            f"All {len(working)} sets hit {target.rep_max} reps → "
            f"+{_fmt(target.load_increment_kg)} to {_fmt(new_load)}.",
        )

    if missed:
        misses = target.consecutive_misses + 1
        if misses >= MISSES_BEFORE_DELOAD:
            new_load = round_to_increment(target.load_kg * DELOAD_FACTOR, target.load_increment_kg)
            nxt = replace(target, load_kg=new_load, consecutive_misses=0)
            return Progression(
                Decision.DELOAD,
                nxt,
                f"Below {target.rep_min} reps {misses} sessions running → "
                f"back off to {_fmt(new_load)} and rebuild.",
            )
        nxt = replace(target, consecutive_misses=misses)
        return Progression(
            Decision.HOLD,
            nxt,
            f"{len(missed)} set(s) under {target.rep_min} reps → same load, try again.",
        )

    nxt = replace(target, consecutive_misses=0)
    return Progression(
        Decision.CHASE_REPS,
        nxt,
        f"In range but not all sets at {target.rep_max} → keep {_fmt(target.load_kg)}, add reps.",
    )
