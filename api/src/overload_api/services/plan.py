"""Written plans: replace the active program with one the lifter (or Claude) wrote, and edit it.

A written plan keeps its sets as written (`adaptive_volume=False`): no week-to-week set changes
and no deload week. Load and reps still progress per exercise after every session, exactly as
for a generated program. Every edit goes through here so the app, the CSV importer and the MCP
server share one set of rules.
"""

from __future__ import annotations

import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from overload_api.models import Exercise, Program, ProgramDay, ProgramExercise
from overload_api.schemas import PlanDayIn, PlanExerciseIn, PlanIn, ProgramExercisePatch
from overload_api.services.program import NotFound, active_program, patch_exercise

KINDS = ("full", "upper", "lower", "push", "pull", "legs")


class Invalid(Exception):
    """The request names something that doesn't fit (bad position, empty day, ...)."""


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def resolve_exercise(db: Session, ref: str) -> Exercise:
    """Find an exercise by id or by name (case and punctuation insensitive)."""
    ex = db.get(Exercise, ref.strip())
    if ex is not None:
        return ex
    ex = db.scalars(
        select(Exercise).where(func.lower(Exercise.name) == ref.strip().lower())
    ).first()
    if ex is not None:
        return ex
    ex = db.get(Exercise, _slug(ref))
    if ex is not None:
        return ex
    raise NotFound(f"no exercise matches '{ref}'. Search the catalog for the right id.")


def search_exercises(db: Session, query: str, limit: int = 15) -> list[Exercise]:
    """Every word must appear in the name, id, muscle or equipment."""
    words = [w for w in re.split(r"\W+", query.lower()) if w]
    rows = list(db.scalars(select(Exercise).order_by(Exercise.name)))

    def hay(e: Exercise) -> str:
        return f"{e.id} {e.name} {e.primary_muscle} {e.equipment} {e.pattern}".lower()

    return [e for e in rows if all(w in hay(e) for w in words)][:limit]


def infer_kind(name: str) -> str:
    low = name.lower()
    return next((k for k in KINDS if k in low), "full")


def _slot(db: Session, spec: PlanExerciseIn, order: int) -> ProgramExercise:
    ex = resolve_exercise(db, spec.exercise)
    lo, hi = sorted((spec.rep_min, spec.rep_max))
    load = spec.load_kg
    if load is None and ex.is_bodyweight:
        load = 0.0
    return ProgramExercise(
        exercise_id=ex.id,
        exercise=ex,
        order=order,
        sets=spec.sets,
        baseline_sets=spec.sets,
        rep_min=lo,
        rep_max=hi,
        target_rir=spec.target_rir,
        rest_sec=spec.rest_sec,
        load_kg=load,
        notes=(spec.notes or "").strip() or None,
    )


def _day(db: Session, spec: PlanDayIn, index: int) -> ProgramDay:
    kind = spec.kind if spec.kind in KINDS else infer_kind(spec.name)
    day = ProgramDay(day_index=index, name=spec.name.strip(), kind=kind)
    for order, ex in enumerate(spec.exercises):
        day.exercises.append(_slot(db, ex, order))
    return day


def _require_active(db: Session) -> Program:
    p = active_program(db)
    if p is None:
        raise NotFound("there is no active plan yet")
    return p


def replace_program(db: Session, spec: PlanIn) -> Program:
    """Archive the active program and make this written plan the active one.

    Everything is resolved before anything is written, so a bad exercise name changes nothing.
    History is untouched: past sessions stay, and progression picks up from logged weights.
    """
    days = [_day(db, d, i) for i, d in enumerate(spec.days)]
    for old in db.scalars(select(Program).where(Program.status == "active")):
        old.status = "archived"
    program = Program(
        split="custom",
        name=spec.name.strip(),
        notes=(spec.notes or "").strip() or None,
        adaptive_volume=False,
        muscle_state={},
    )
    program.days.extend(days)
    db.add(program)
    db.commit()
    return _require_active(db)


def export_plan(p: Program) -> PlanIn:
    """The active program in the same shape `replace_program` takes (round-trippable)."""
    return PlanIn(
        name=p.name or f"{p.split.replace('_', ' ').title()} program",
        notes=p.notes,
        days=[
            PlanDayIn(
                name=d.name,
                kind=d.kind,
                exercises=[
                    PlanExerciseIn(
                        exercise=pe.exercise_id,
                        sets=pe.sets,
                        rep_min=pe.rep_min,
                        rep_max=pe.rep_max,
                        rest_sec=pe.rest_sec,
                        target_rir=pe.target_rir,
                        load_kg=pe.load_kg,
                        notes=pe.notes,
                    )
                    for pe in d.exercises
                ],
            )
            for d in p.days
        ],
    )


def update_program(db: Session, *, name: str | None = None, notes: str | None = None) -> Program:
    p = _require_active(db)
    if name is not None:
        p.name = name.strip() or None
    if notes is not None:
        p.notes = notes.strip() or None
    db.commit()
    return p


def _day_of_active(db: Session, day_id: int) -> tuple[Program, ProgramDay]:
    p = _require_active(db)
    day = next((d for d in p.days if d.id == day_id), None)
    if day is None:
        raise NotFound(f"day {day_id} is not in the active plan")
    return p, day


def _slot_of_active(db: Session, pe_id: int) -> tuple[ProgramDay, ProgramExercise]:
    p = _require_active(db)
    for d in p.days:
        for pe in d.exercises:
            if pe.id == pe_id:
                return d, pe
    raise NotFound(f"exercise slot {pe_id} is not in the active plan")


def _renumber(day: ProgramDay, ordered: list[ProgramExercise]) -> None:
    for i, pe in enumerate(ordered):
        pe.order = i
    day.exercises[:] = ordered


def rename_day(db: Session, day_id: int, name: str) -> ProgramDay:
    _, day = _day_of_active(db, day_id)
    if not name.strip():
        raise Invalid("a day needs a name")
    day.name = name.strip()
    db.commit()
    return day


def add_exercise(
    db: Session, day_id: int, spec: PlanExerciseIn, position: int | None = None
) -> ProgramExercise:
    """Insert at `position` (0-based; default: end of the day)."""
    _, day = _day_of_active(db, day_id)
    current = list(day.exercises)
    pos = len(current) if position is None else max(0, min(position, len(current)))
    pe = _slot(db, spec, pos)
    current.insert(pos, pe)
    _renumber(day, current)
    db.commit()
    db.refresh(pe)
    return pe


def remove_exercise(db: Session, pe_id: int) -> None:
    day, pe = _slot_of_active(db, pe_id)
    if len(day.exercises) == 1:
        raise Invalid(f"'{day.name}' would be empty; remove the day or replace the plan instead")
    _renumber(day, [x for x in day.exercises if x.id != pe_id])
    db.delete(pe)
    db.commit()


def move_exercise(db: Session, pe_id: int, position: int) -> ProgramDay:
    day, pe = _slot_of_active(db, pe_id)
    rest = [x for x in day.exercises if x.id != pe_id]
    rest.insert(max(0, min(position, len(rest))), pe)
    _renumber(day, rest)
    db.commit()
    return day


def update_exercise(
    db: Session, pe_id: int, patch: ProgramExercisePatch, exercise: str | None = None
) -> ProgramExercise:
    """Edit one slot of the active plan. `exercise` (id or name) swaps the movement."""
    _slot_of_active(db, pe_id)
    if exercise is not None:
        patch = patch.model_copy(update={"exercise_id": resolve_exercise(db, exercise).id})
    if patch.notes is not None:
        patch = patch.model_copy(update={"notes": patch.notes.strip() or None})
    return patch_exercise(db, pe_id, patch)
