"""Program lifecycle: generate from profile + history, find today's workout, edit slots."""

from __future__ import annotations

from datetime import datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from overload_api.db import now
from overload_api.engine.generator import Experience, GenProfile, Goal, generate
from overload_api.models import (
    Exercise,
    Profile,
    Program,
    ProgramDay,
    ProgramExercise,
    WorkoutSession,
)
from overload_api.schemas import ProgramDayOut, ProgramExercisePatch, ProgramOut
from overload_api.services.catalog import library, training_history
from overload_api.services.timezone import user_tz, week_start


class NotFound(Exception):
    pass


def active_program(db: Session) -> Program | None:
    return db.scalars(
        select(Program)
        .where(Program.status == "active")
        .options(
            selectinload(Program.days)
            .selectinload(ProgramDay.exercises)
            .selectinload(ProgramExercise.exercise)
        )
        .order_by(Program.id.desc())
    ).first()


def is_deload_week(p: Program) -> bool:
    return p.adaptive_volume and p.current_week >= p.weeks_per_mesocycle


def generate_program(db: Session, profile: Profile) -> Program:
    gp = GenProfile(
        goal=Goal(profile.goal),
        experience=Experience(profile.experience),
        days_per_week=profile.days_per_week,
        session_minutes=profile.session_minutes,
        equipment=frozenset(profile.equipment),
    )
    plan = generate(gp, library(db), training_history(db))

    for old in db.scalars(select(Program).where(Program.status == "active")):
        old.status = "archived"

    program = Program(split=plan.split, muscle_state={})
    for i, day in enumerate(plan.days):
        pd = ProgramDay(day_index=i, name=day.name, kind=day.kind)
        for order, s in enumerate(day.slots):
            pd.exercises.append(
                ProgramExercise(
                    exercise_id=s.exercise_id,
                    order=order,
                    sets=s.sets,
                    baseline_sets=s.sets,
                    rep_min=s.rep_min,
                    rep_max=s.rep_max,
                    target_rir=s.target_rir,
                    rest_sec=s.rest_sec,
                    load_kg=s.load_kg,
                )
            )
        program.days.append(pd)
    db.add(program)
    db.commit()
    result = active_program(db)
    assert result is not None
    return result


def program_week_day_ids(db: Session, p: Program) -> set[int]:
    """Days finished in the program's current week. This drives the week counter, which only
    matters for generated programs (their volume steps up week to week, then deloads)."""
    day_ids = [d.id for d in p.days]
    rows = db.scalars(
        select(WorkoutSession.program_day_id).where(
            WorkoutSession.program_day_id.in_(day_ids),
            WorkoutSession.mesocycle == p.mesocycle,
            WorkoutSession.week == p.current_week,
            WorkoutSession.finished_at.is_not(None),
        )
    )
    return {d for d in rows if d is not None}


def done_day_ids(db: Session, p: Program) -> set[int]:
    """Days finished this calendar week (Monday to Sunday in the user's time zone). The
    checkmarks reset every Monday, whether or not every day got done."""
    tz = user_tz(db)
    start = datetime.combine(week_start(now(), tz), time.min, tz)
    rows = db.scalars(
        select(WorkoutSession.program_day_id).where(
            WorkoutSession.program_day_id.in_([d.id for d in p.days]),
            WorkoutSession.finished_at.is_not(None),
            WorkoutSession.started_at >= start,
            WorkoutSession.started_at < start + timedelta(days=7),
        )
    )
    return {d for d in rows if d is not None}


def next_day(db: Session, p: Program) -> ProgramDay | None:
    done = done_day_ids(db, p)
    return next((d for d in p.days if d.id not in done), None)


def to_out(db: Session, p: Program) -> ProgramOut:
    done = done_day_ids(db, p)
    days = []
    for d in p.days:
        out = ProgramDayOut.model_validate(d)
        out.done_this_week = d.id in done
        days.append(out)
    return ProgramOut(
        id=p.id,
        name=p.name,
        notes=p.notes,
        adaptive_volume=p.adaptive_volume,
        split=p.split,
        mesocycle=p.mesocycle,
        current_week=p.current_week,
        weeks_per_mesocycle=p.weeks_per_mesocycle,
        is_deload_week=is_deload_week(p),
        days=days,
    )


def patch_exercise(db: Session, pe_id: int, patch: ProgramExercisePatch) -> ProgramExercise:
    pe = db.get(ProgramExercise, pe_id)
    if pe is None:
        raise NotFound(f"program exercise {pe_id}")
    data = patch.model_dump(exclude_unset=True)
    if "exercise_id" in data and data["exercise_id"] != pe.exercise_id:
        if db.get(Exercise, data["exercise_id"]) is None:
            raise NotFound(f"exercise {data['exercise_id']}")
        # Swapping exercise: the old load means nothing for the new movement.
        pe.load_kg = None
        pe.consecutive_misses = 0
    for k, v in data.items():
        setattr(pe, k, v)
    if "sets" in data:
        pe.baseline_sets = pe.sets
    if pe.rep_min > pe.rep_max:
        pe.rep_max = pe.rep_min
    db.commit()
    db.refresh(pe)
    return pe
