"""AI features, orchestrated: gather context from the DB, ask the planner, validate, retry once.

The flow is the same for both features:
  candidates (code) -> draft (model) -> check (code) -> [one retry with the issues] -> result.
The model can only pick from candidates the code built, and every number it returns is
bounded by `validate`. Loads always come from the lifter's history, never from the model.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from overload_api.ai.drafts import Candidate, SwapContext, WorkoutContext
from overload_api.ai.planner import AIFailed, Planner
from overload_api.ai.validate import check_swap, check_workout
from overload_api.models import Exercise, Profile, ProgramExercise
from overload_api.schemas import (
    ProposalItem,
    SwapSuggestion,
    SwapSuggestions,
    WorkoutProposal,
    WorkoutRequest,
)
from overload_api.services.catalog import training_history
from overload_api.services.program import NotFound
from overload_api.services.sessions import default_load


class NeedsProfile(Exception):
    pass


def _profile(db: Session) -> Profile:
    p = db.get(Profile, 1)
    if p is None:
        raise NeedsProfile("Finish onboarding first so we know your equipment.")
    return p


def _candidates(db: Session, profile: Profile) -> dict[str, Candidate]:
    """Exercises the lifter has equipment for, with what they've done recently."""
    hist = training_history(db)
    allowed = set(profile.equipment) | {"bodyweight"}
    out: dict[str, Candidate] = {}
    for e in db.scalars(select(Exercise).order_by(Exercise.id)):
        if e.equipment not in allowed:
            continue
        out[e.id] = Candidate(
            id=e.id,
            name=e.name,
            pattern=e.pattern,
            primary_muscle=e.primary_muscle,
            equipment=e.equipment,
            is_compound=e.is_compound,
            is_timed=e.is_timed,
            is_bodyweight=e.is_bodyweight,
            recent_sessions=hist.usage.get(e.id, 0),
            last_load_kg=hist.last_load_kg.get(e.id),
        )
    return out


def propose_workout(db: Session, planner: Planner, req: WorkoutRequest) -> WorkoutProposal:
    profile = _profile(db)
    minutes = req.minutes or profile.session_minutes
    cands = _candidates(db, profile)
    ctx = WorkoutContext(
        request=req.prompt,
        minutes=minutes,
        goal=profile.goal,
        experience=profile.experience,
        candidates=tuple(cands.values()),
    )

    draft = planner.workout(ctx)
    check = check_workout(draft, cands, minutes)
    if not check.ok:
        draft = planner.workout(ctx, feedback=check.hard or ["no usable exercises"])
        check = check_workout(draft, cands, minutes)
        if not check.ok:
            raise AIFailed("Couldn't build a valid workout: " + "; ".join(check.hard))

    items: list[ProposalItem] = []
    for it in check.items:
        ex = db.get(Exercise, it.candidate.id)
        if ex is None:  # candidates come from this table, so only a concurrent delete
            continue
        items.append(
            ProposalItem(
                exercise_id=ex.id,
                name=ex.name,
                primary_muscle=ex.primary_muscle,
                equipment=ex.equipment,
                is_timed=ex.is_timed,
                is_bodyweight=ex.is_bodyweight,
                sets=it.sets,
                rep_min=it.rep_min,
                rep_max=it.rep_max,
                rest_sec=it.rest_sec,
                target_rir=it.target_rir,
                load_kg=default_load(db, ex),
                familiar=it.candidate.recent_sessions > 0,
            )
        )
    return WorkoutProposal(
        name=draft.name.strip()[:80] or "Custom workout",
        rationale=draft.rationale.strip(),
        minutes=round(check.minutes),
        items=items,
        adjustments=check.adjusted,
    )


def suggest_swaps(db: Session, planner: Planner, pe_id: int, reason: str) -> SwapSuggestions:
    """Same-pattern alternatives for one program slot, ranked by the model against the reason."""
    pe = db.get(ProgramExercise, pe_id)
    if pe is None:
        raise NotFound(f"program exercise {pe_id}")
    profile = _profile(db)
    cands = _candidates(db, profile)
    current = cands.get(pe.exercise_id)
    if current is None:  # equipment changed since the program was built
        ex = pe.exercise
        current = Candidate(
            ex.id,
            ex.name,
            ex.pattern,
            ex.primary_muscle,
            ex.equipment,
            ex.is_compound,
            ex.is_timed,
            ex.is_bodyweight,
            0,
            None,
        )
    in_day = {other.exercise_id for other in pe.day.exercises}
    options = {k: c for k, c in cands.items() if c.pattern == current.pattern and k not in in_day}
    if not options:
        return SwapSuggestions(suggestions=[])  # nothing to rank: don't call the model

    ctx = SwapContext(reason=reason, current=current, candidates=tuple(options.values()))
    check = check_swap(planner.swap(ctx), options)
    if not check.ok:
        check = check_swap(planner.swap(ctx, feedback=check.hard), options)
        if not check.ok:
            raise AIFailed("Couldn't find valid swaps: " + "; ".join(check.hard))
    return SwapSuggestions(
        suggestions=[
            SwapSuggestion(
                exercise_id=c.id,
                name=c.name,
                equipment=c.equipment,
                reason=why,
                familiar=c.recent_sessions > 0,
            )
            for c, why in check.picks
        ]
    )
