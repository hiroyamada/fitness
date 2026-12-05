"""Exercise library: seeding and lookups, plus the history view the generator needs."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from importlib import resources

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from overload_api.db import now
from overload_api.engine.generator import ExerciseInfo, History
from overload_api.models import Exercise, LoggedSet, WorkoutSession

HISTORY_WINDOW = timedelta(days=120)


def seed_exercises(db: Session) -> int:
    """Upsert the built-in library. Safe to run on every startup."""
    data = json.loads(resources.files("overload_api.seed").joinpath("exercises.json").read_text())
    existing = {e.id: e for e in db.scalars(select(Exercise))}
    for row in data:
        ex = existing.get(row["id"])
        if ex is None:
            db.add(Exercise(**row, is_custom=False))
        else:
            for k, v in row.items():
                setattr(ex, k, v)
    db.commit()
    return len(data)


def library(db: Session) -> list[ExerciseInfo]:
    return [
        ExerciseInfo(e.id, e.pattern, e.equipment, e.is_compound, e.is_bodyweight, e.is_timed)
        for e in db.scalars(select(Exercise).order_by(Exercise.id))
    ]


def training_history(db: Session, at: datetime | None = None) -> History:
    """Recent usage counts and the last-used working load per exercise."""
    at = at or now()
    since = at - HISTORY_WINDOW

    usage_rows = db.execute(
        select(LoggedSet.exercise_id, func.count(func.distinct(LoggedSet.session_id)))
        .join(WorkoutSession)
        .where(WorkoutSession.started_at >= since, LoggedSet.set_type == "working")
        .group_by(LoggedSet.exercise_id)
    ).all()
    usage = {ex_id: int(n) for ex_id, n in usage_rows}

    # Latest session per exercise, then the heaviest working set in it.
    latest = (
        select(LoggedSet.exercise_id, func.max(WorkoutSession.started_at).label("last"))
        .join(WorkoutSession)
        .where(LoggedSet.set_type == "working")
        .group_by(LoggedSet.exercise_id)
        .subquery()
    )
    load_rows = db.execute(
        select(LoggedSet.exercise_id, func.max(LoggedSet.load_kg))
        .join(WorkoutSession)
        .join(
            latest,
            (latest.c.exercise_id == LoggedSet.exercise_id)
            & (latest.c.last == WorkoutSession.started_at),
        )
        .where(LoggedSet.set_type == "working")
        .group_by(LoggedSet.exercise_id)
    ).all()
    last_load = {ex_id: round(float(load), 2) for ex_id, load in load_rows}
    return History(usage=usage, last_load_kg=last_load)
