"""Pure validation: the code-side half of "the model proposes, code disposes".

Hard issues (unknown or duplicate exercise ids, nothing usable) mean the draft is rejected and
the model gets one retry with the issues. Soft issues (a value out of range) are clamped and
reported, so the user sees exactly what was changed.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from overload_api.ai.drafts import Candidate, SwapDraft, WorkoutDraft
from overload_api.engine.generator import slot_minutes

MAX_EXERCISES = 10
MAX_SWAP_PICKS = 3
TIME_SLACK = 1.1  # allow 10% over the requested minutes before trimming
SETS = (1, 6)
REPS = (1, 30)
TIMED_SECONDS = (10, 120)
REST_SEC = (30, 300)
RIR = (0, 4)


def _clamp(v: int, lo_hi: tuple[int, int]) -> int:
    lo, hi = lo_hi
    return max(lo, min(hi, v))


@dataclass(frozen=True, slots=True)
class ValidItem:
    candidate: Candidate
    sets: int
    rep_min: int
    rep_max: int
    rest_sec: int
    target_rir: int

    @property
    def minutes(self) -> float:
        return slot_minutes(self.sets, self.rest_sec)


@dataclass(slots=True)
class WorkoutCheck:
    items: list[ValidItem] = field(default_factory=list)
    hard: list[str] = field(default_factory=list)  # reject and retry
    adjusted: list[str] = field(default_factory=list)  # clamped or trimmed; shown to the user

    @property
    def ok(self) -> bool:
        return not self.hard and bool(self.items)

    @property
    def minutes(self) -> float:
        return sum(i.minutes for i in self.items)


def check_workout(
    draft: WorkoutDraft, candidates: dict[str, Candidate], minutes: int
) -> WorkoutCheck:
    out = WorkoutCheck()
    seen: set[str] = set()
    for ex in draft.exercises:
        cand = candidates.get(ex.exercise_id)
        if cand is None:
            out.hard.append(f"'{ex.exercise_id}' is not in the candidate list")
            continue
        if ex.exercise_id in seen:
            out.hard.append(f"'{ex.exercise_id}' appears more than once")
            continue
        seen.add(ex.exercise_id)

        rep_bounds = TIMED_SECONDS if cand.is_timed else REPS
        lo, hi = sorted((ex.rep_min, ex.rep_max))
        item = ValidItem(
            candidate=cand,
            sets=_clamp(ex.sets, SETS),
            rep_min=_clamp(lo, rep_bounds),
            rep_max=_clamp(hi, rep_bounds),
            rest_sec=_clamp(ex.rest_sec, REST_SEC),
            target_rir=_clamp(ex.target_rir, RIR),
        )
        before = (ex.sets, lo, hi, ex.rest_sec, ex.target_rir)
        after = (item.sets, item.rep_min, item.rep_max, item.rest_sec, item.target_rir)
        if before != after:
            out.adjusted.append(f"{cand.name}: adjusted targets into the safe range")
        out.items.append(item)

    if not draft.exercises:
        out.hard.append("no exercises were proposed")
    if len(out.items) > MAX_EXERCISES:
        for dropped in out.items[MAX_EXERCISES:]:
            out.adjusted.append(
                f"Dropped {dropped.candidate.name}: more than {MAX_EXERCISES} exercises"
            )
        del out.items[MAX_EXERCISES:]

    # Time budget is enforced in code, never trusted: drop from the end (lowest priority).
    while len(out.items) > 1 and out.minutes > minutes * TIME_SLACK:
        dropped = out.items.pop()
        out.adjusted.append(f"Dropped {dropped.candidate.name} to fit {minutes} min")
    return out


@dataclass(slots=True)
class SwapCheck:
    picks: list[tuple[Candidate, str]] = field(default_factory=list)
    hard: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.hard and bool(self.picks)


def check_swap(draft: SwapDraft, candidates: dict[str, Candidate]) -> SwapCheck:
    out = SwapCheck()
    seen: set[str] = set()
    for p in draft.picks:
        cand = candidates.get(p.exercise_id)
        if cand is None:
            out.hard.append(f"'{p.exercise_id}' is not in the candidate list")
        elif p.exercise_id not in seen:
            seen.add(p.exercise_id)
            out.picks.append((cand, p.reason.strip()))
    if not draft.picks:
        out.hard.append("no exercises were suggested")
    del out.picks[MAX_SWAP_PICKS:]
    return out
