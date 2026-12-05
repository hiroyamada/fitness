"""Read-side analytics: weekly volume per muscle, e1RM trends, overview."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from overload_api.db import now
from overload_api.engine.e1rm import e1rm
from overload_api.models import Exercise, LoggedSet, Profile, WorkoutSession
from overload_api.schemas import (
    E1rmPoint,
    ExerciseHistoryEntry,
    LiftSummary,
    Overview,
    SetOut,
    VolumePoint,
)

SECONDARY_WEIGHT = 0.5


def _tz(db: Session) -> ZoneInfo:
    p = db.get(Profile, 1)
    try:
        return ZoneInfo(p.timezone if p else "UTC")
    except (KeyError, ValueError):
        return ZoneInfo("UTC")


def _week_start(dt: datetime, tz: ZoneInfo) -> date:
    d = dt.astimezone(tz).date()
    return d - timedelta(days=d.weekday())


def _working_rows(
    db: Session, since: datetime | None = None, exercise_id: str | None = None
) -> list[tuple[LoggedSet, WorkoutSession]]:
    q = (
        select(LoggedSet, WorkoutSession)
        .join(WorkoutSession)
        .where(LoggedSet.set_type == "working", WorkoutSession.finished_at.is_not(None))
        .order_by(WorkoutSession.started_at)
    )
    if since is not None:
        q = q.where(WorkoutSession.started_at >= since)
    if exercise_id is not None:
        q = q.where(LoggedSet.exercise_id == exercise_id)
    return [(ls, ws) for ls, ws in db.execute(q).all()]


def weekly_volume(db: Session, weeks: int) -> list[VolumePoint]:
    tz = _tz(db)
    this_week = _week_start(now(), tz)
    first_week = this_week - timedelta(weeks=weeks - 1)
    since = datetime.combine(first_week, datetime.min.time(), tz)
    exercises = {e.id: e for e in db.scalars(select(Exercise))}
    totals: dict[tuple[date, str], float] = defaultdict(float)
    for ls, ws in _working_rows(db, since):
        ex = exercises[ls.exercise_id]
        wk = _week_start(ws.started_at, tz)
        totals[(wk, ex.primary_muscle)] += 1
        for m in ex.secondary_muscles:
            totals[(wk, m)] += SECONDARY_WEIGHT
    return [VolumePoint(week_start=wk, muscle=m, sets=v) for (wk, m), v in sorted(totals.items())]


def _session_bests(rows: list[tuple[LoggedSet, WorkoutSession]]) -> list[E1rmPoint]:
    best: dict[str, E1rmPoint] = {}
    for ls, ws in rows:
        if ls.load_kg <= 0 or ls.reps <= 0:
            continue
        v = e1rm(ls.load_kg, ls.reps, ls.rir)
        cur = best.get(ws.id)
        if cur is None or v > cur.e1rm_kg:
            best[ws.id] = E1rmPoint(
                date=ws.started_at.date(),
                session_id=ws.id,
                e1rm_kg=round(v, 1),
                load_kg=ls.load_kg,
                reps=ls.reps,
            )
    return sorted(best.values(), key=lambda p: p.date)


def e1rm_series(db: Session, exercise_id: str) -> list[E1rmPoint]:
    return _session_bests(_working_rows(db, exercise_id=exercise_id))


def exercise_history(db: Session, exercise_id: str, limit: int) -> list[ExerciseHistoryEntry]:
    sessions = db.scalars(
        select(WorkoutSession)
        .join(LoggedSet)
        .where(LoggedSet.exercise_id == exercise_id, WorkoutSession.finished_at.is_not(None))
        .group_by(WorkoutSession.id)
        .order_by(WorkoutSession.started_at.desc())
        .limit(limit)
    ).all()
    out = []
    for ws in sessions:
        sets = [ls for ls in ws.sets if ls.exercise_id == exercise_id]
        best = max(
            (
                e1rm(s.load_kg, s.reps, s.rir)
                for s in sets
                if s.set_type == "working" and s.reps > 0
            ),
            default=0.0,
        )
        out.append(
            ExerciseHistoryEntry(
                session_id=ws.id,
                date=ws.started_at,
                sets=[SetOut.model_validate(s) for s in sets],
                best_e1rm_kg=round(best, 1),
            )
        )
    return out


def overview(db: Session, top: int = 6) -> Overview:
    tz = _tz(db)
    sessions = db.scalars(
        select(WorkoutSession)
        .where(WorkoutSession.finished_at.is_not(None))
        .order_by(WorkoutSession.started_at)
    ).all()
    this_week = _week_start(now(), tz)
    weeks_trained = {_week_start(s.started_at, tz) for s in sessions}
    streak, wk = 0, this_week
    if wk not in weeks_trained:  # this week not trained yet doesn't break the streak
        wk -= timedelta(weeks=1)
    while wk in weeks_trained:
        streak += 1
        wk -= timedelta(weeks=1)

    rows = _working_rows(db)
    sets_this_week = sum(1 for _, ws in rows if _week_start(ws.started_at, tz) == this_week)

    by_ex: dict[str, list[tuple[LoggedSet, WorkoutSession]]] = defaultdict(list)
    for ls, ws in rows:
        by_ex[ls.exercise_id].append((ls, ws))
    names = {e.id: e.name for e in db.scalars(select(Exercise))}
    cutoff = now() - timedelta(days=60)
    lifts: list[LiftSummary] = []
    for ex_id, ex_rows in by_ex.items():
        pts = _session_bests(ex_rows)
        if len(pts) < 3:
            continue
        recent = [p for p in pts if p.date >= cutoff.date()]
        if not recent:
            continue
        four_wk = now().date() - timedelta(weeks=4)
        older = [p for p in pts if p.date <= four_wk]
        lifts.append(
            LiftSummary(
                exercise_id=ex_id,
                name=names.get(ex_id, ex_id),
                sessions=len(pts),
                latest_e1rm_kg=pts[-1].e1rm_kg,
                change_4w_kg=round(pts[-1].e1rm_kg - older[-1].e1rm_kg, 1) if older else None,
                sparkline=[p.e1rm_kg for p in pts[-12:]],
            )
        )
    lifts.sort(key=lambda lift: -lift.sessions)
    return Overview(
        sessions_total=len(sessions),
        sessions_this_week=sum(1 for s in sessions if _week_start(s.started_at, tz) == this_week),
        sets_this_week=sets_this_week,
        streak_weeks=streak,
        first_session=sessions[0].started_at if sessions else None,
        top_lifts=lifts[:top],
    )
