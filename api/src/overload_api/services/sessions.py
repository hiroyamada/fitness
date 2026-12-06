"""Workout sessions: start (plan snapshot), log sets (idempotent), finish (run the engine)."""

from __future__ import annotations

import uuid
from collections import defaultdict
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from overload_api.db import now
from overload_api.engine import Decision, ExerciseTarget, SetType, progress
from overload_api.engine import LoggedSet as EngineSet
from overload_api.engine.e1rm import e1rm
from overload_api.engine.readiness import Readiness as EngineReadiness
from overload_api.engine.readiness import adjust, adjusted_sets
from overload_api.engine.volume import MuscleWeek, Trend, next_week
from overload_api.models import (
    Exercise,
    LoggedSet,
    Program,
    ProgramDay,
    ProgramExercise,
    WorkoutSession,
)
from overload_api.schemas import (
    PR,
    Change,
    CustomSessionStart,
    FinishOut,
    LoadState,
    PlanItem,
    PrevSet,
    Readiness,
    SessionListItem,
    SessionOut,
    SetIn,
    Totals,
)
from overload_api.services.program import NotFound, done_day_ids, is_deload_week

DELOAD_SET_FACTOR = 0.5
DELOAD_EXTRA_RIR = 2
MAX_SETS_ABOVE_BASELINE = 3


class Conflict(Exception):
    pass


def _load(db: Session, session_id: str) -> WorkoutSession:
    s = db.scalars(
        select(WorkoutSession)
        .where(WorkoutSession.id == session_id)
        .options(selectinload(WorkoutSession.sets))
    ).first()
    if s is None:
        raise NotFound(f"session {session_id}")
    return s


def get(db: Session, session_id: str) -> SessionOut:
    return SessionOut.model_validate(_load(db, session_id))


def active_session(db: Session) -> WorkoutSession | None:
    return db.scalars(
        select(WorkoutSession)
        .where(WorkoutSession.finished_at.is_(None), WorkoutSession.source == "app")
        .order_by(WorkoutSession.started_at.desc())
    ).first()


def previous_sets(
    db: Session, exercise_id: str, before_session: str | None = None
) -> list[PrevSet]:
    """Working sets from the most recent finished session that included this exercise."""
    q = (
        select(WorkoutSession.id)
        .join(LoggedSet)
        .where(
            LoggedSet.exercise_id == exercise_id,
            LoggedSet.set_type == "working",
            WorkoutSession.finished_at.is_not(None),
        )
        .order_by(WorkoutSession.started_at.desc())
        .limit(1)
    )
    if before_session:
        q = q.where(WorkoutSession.id != before_session)
    last_id = db.scalars(q).first()
    if last_id is None:
        return []
    rows = db.scalars(
        select(LoggedSet)
        .where(
            LoggedSet.session_id == last_id,
            LoggedSet.exercise_id == exercise_id,
            LoggedSet.set_type == "working",
        )
        .order_by(LoggedSet.set_index)
    )
    return [PrevSet(load_kg=r.load_kg, reps=r.reps) for r in rows]


def start(
    db: Session, program: Program, day_id: int, readiness: Readiness | None, session_id: str | None
) -> SessionOut:
    if session_id:
        existing = db.get(WorkoutSession, session_id)
        if existing is not None:
            return get(db, existing.id)  # idempotent retry
    current = active_session(db)
    if current is not None:
        return get(db, current.id)  # resume rather than start a second one

    day = next((d for d in program.days if d.id == day_id), None)
    if day is None:
        raise NotFound(f"program day {day_id}")

    deload = is_deload_week(program)
    adj = (
        adjust(EngineReadiness(readiness.sleep, readiness.stress, readiness.soreness))
        if readiness
        else None
    )
    plan: list[PlanItem] = []
    for pe in day.exercises:
        sets, rir = pe.sets, pe.target_rir
        if deload:
            sets, rir = max(1, round(sets * DELOAD_SET_FACTOR)), rir + DELOAD_EXTRA_RIR
        elif adj is not None:
            sets, rir = adjusted_sets(sets, adj), rir + adj.extra_rir
        ex = pe.exercise
        plan.append(
            PlanItem(
                program_exercise_id=pe.id,
                exercise_id=ex.id,
                name=ex.name,
                order=pe.order,
                superset_group=pe.superset_group,
                sets=sets,
                rep_min=pe.rep_min,
                rep_max=pe.rep_max,
                target_rir=rir,
                rest_sec=pe.rest_sec,
                load_kg=pe.load_kg,
                load_increment_kg=ex.load_increment_kg,
                is_timed=ex.is_timed,
                is_bodyweight=ex.is_bodyweight,
                previous=previous_sets(db, ex.id),
                notes=pe.notes,
            )
        )

    s = WorkoutSession(
        id=session_id or str(uuid.uuid4()),
        name=day.name,
        program_day_id=day.id,
        mesocycle=program.mesocycle,
        week=program.current_week,
        source="app",
        readiness=readiness.model_dump() if readiness else None,
        plan=[p.model_dump() for p in plan],
        changes=[],
    )
    db.add(s)
    db.commit()
    return get(db, s.id)


def default_load(db: Session, ex: Exercise) -> float | None:
    """Starting weight for an exercise outside the program: its program target if it has one,
    else the heaviest working set from the last session, else None (calibrate)."""
    if ex.is_bodyweight:
        return 0.0
    program = db.scalars(select(Program).where(Program.status == "active")).first()
    if program is not None:
        for day in program.days:
            for pe in day.exercises:
                if pe.exercise_id == ex.id and pe.load_kg is not None:
                    return pe.load_kg
    prev = previous_sets(db, ex.id)
    return max(p.load_kg for p in prev) if prev else None


def start_custom(db: Session, body: CustomSessionStart) -> SessionOut:
    """Start a one-off session from a list of exercises. Not tied to the program, so finishing
    it records history and PRs but doesn't progress program targets or roll the week."""
    if body.id:
        existing = db.get(WorkoutSession, body.id)
        if existing is not None:
            return get(db, existing.id)
    current = active_session(db)
    if current is not None:
        return get(db, current.id)

    plan: list[PlanItem] = []
    for order, item in enumerate(body.items):
        ex = db.get(Exercise, item.exercise_id)
        if ex is None:
            raise NotFound(f"exercise {item.exercise_id}")
        lo, hi = sorted((item.rep_min, item.rep_max))
        plan.append(
            PlanItem(
                program_exercise_id=None,
                exercise_id=ex.id,
                name=ex.name,
                order=order,
                superset_group=None,
                sets=item.sets,
                rep_min=lo,
                rep_max=hi,
                target_rir=item.target_rir,
                rest_sec=item.rest_sec,
                load_kg=default_load(db, ex),
                load_increment_kg=ex.load_increment_kg,
                is_timed=ex.is_timed,
                is_bodyweight=ex.is_bodyweight,
                previous=previous_sets(db, ex.id),
            )
        )
    s = WorkoutSession(
        id=body.id or str(uuid.uuid4()),
        name=body.name,
        program_day_id=None,
        source="app",
        plan=[p.model_dump() for p in plan],
        changes=[],
    )
    db.add(s)
    db.commit()
    return get(db, s.id)


def replace_item(db: Session, session_id: str, order: int, exercise_id: str) -> SessionOut:
    """Swap one exercise in this workout for another. Only this session changes: the slot is
    detached from the program (so finishing won't progress the old target with the new lift's
    sets), and any sets already logged for the old exercise in that slot are removed."""
    s = _load(db, session_id)
    if s.finished_at is not None:
        raise Conflict("cannot change a finished session")
    ex = db.get(Exercise, exercise_id)
    if ex is None:
        raise NotFound(f"exercise {exercise_id}")
    plan = [PlanItem.model_validate(p) for p in s.plan]
    idx = next((i for i, p in enumerate(plan) if p.order == order), None)
    if idx is None:
        raise NotFound(f"plan item {order}")
    old = plan[idx]
    if old.exercise_id == ex.id:
        return get(db, s.id)
    for ls in list(s.sets):
        if ls.exercise_order == order and ls.exercise_id == old.exercise_id:
            db.delete(ls)
    plan[idx] = old.model_copy(
        update={
            "program_exercise_id": None,
            "exercise_id": ex.id,
            "name": ex.name,
            "load_kg": default_load(db, ex),
            "load_increment_kg": ex.load_increment_kg,
            "is_timed": ex.is_timed,
            "is_bodyweight": ex.is_bodyweight,
            "previous": previous_sets(db, ex.id),
            "notes": f"Replaces {old.name}",
        }
    )
    s.plan = [p.model_dump() for p in plan]
    db.commit()
    db.expire_all()
    return get(db, s.id)


def upsert_set(db: Session, session_id: str, set_id: str, body: SetIn) -> LoggedSet:
    s = db.get(WorkoutSession, session_id)
    if s is None:
        raise NotFound(f"session {session_id}")
    if db.get(Exercise, body.exercise_id) is None:
        raise NotFound(f"exercise {body.exercise_id}")
    row = db.get(LoggedSet, set_id)
    if row is not None and row.session_id != session_id:
        raise Conflict("set id belongs to another session")
    if row is None:
        row = LoggedSet(id=set_id, session_id=session_id)
        db.add(row)
    for k, v in body.model_dump().items():
        setattr(row, k, v)
    if row.completed_at is None:
        row.completed_at = now()
    db.commit()
    return row


def delete_set(db: Session, session_id: str, set_id: str) -> None:
    row = db.get(LoggedSet, set_id)
    if row is not None and row.session_id == session_id:
        db.delete(row)
        db.commit()


def discard(db: Session, session_id: str) -> None:
    s = db.get(WorkoutSession, session_id)
    if s is None:
        raise NotFound(f"session {session_id}")
    if s.finished_at is not None:
        raise Conflict("cannot discard a finished session")
    db.delete(s)
    db.commit()


# --- finish ------------------------------------------------------------------


def _rep_step(ex: Exercise) -> int:
    if ex.is_timed:
        return 10
    return 2 if ex.is_bodyweight else 0


def _state(pe: ProgramExercise) -> LoadState:
    return LoadState(load_kg=pe.load_kg, rep_min=pe.rep_min, rep_max=pe.rep_max)


def _fmt(kg: float) -> str:
    return f"{kg:g} kg"


def _progress_one(
    item: PlanItem, pe: ProgramExercise, working: list[LoggedSet], deload: bool
) -> Change:
    ex = pe.exercise
    before = _state(pe)

    def change(decision: str, reason: str, missed: bool = False) -> Change:
        return Change(
            program_exercise_id=pe.id,
            exercise_id=ex.id,
            exercise_name=ex.name,
            decision=decision,
            reason=reason,
            missed=missed,
            before=before,
            after=_state(pe),
        )

    if not working:
        return change("skipped", "Not logged today — target unchanged.")
    if deload:
        return change("deload_week", "Deload week — targets held, recover and come back stronger.")

    used = min(s.load_kg for s in working)
    if pe.load_kg is None:
        pe.load_kg = max(s.load_kg for s in working)
        return change("calibrated", f"Starting weight set to {_fmt(pe.load_kg)} from today.")

    note = ""
    if abs(used - pe.load_kg) > 1e-6:
        note = f"You used {_fmt(used)} (plan {_fmt(pe.load_kg)}). "
        pe.load_kg = used

    target = ExerciseTarget(
        load_kg=pe.load_kg,
        rep_min=pe.rep_min,
        rep_max=pe.rep_max,
        target_rir=item.target_rir,
        sets=item.sets,
        load_increment_kg=ex.load_increment_kg,
        consecutive_misses=pe.consecutive_misses,
        rep_step=_rep_step(ex),
    )
    result = progress(
        target, [EngineSet(s.load_kg, s.reps, s.rir, SetType.WORKING) for s in working]
    )
    pe.load_kg = result.next.load_kg
    pe.rep_min, pe.rep_max = result.next.rep_min, result.next.rep_max
    pe.consecutive_misses = result.next.consecutive_misses
    missed = result.decision is Decision.DELOAD or (
        result.decision is Decision.HOLD and result.next.consecutive_misses > 0
    )
    return change(result.decision.value, note + result.reason, missed)


def _prs(db: Session, s: WorkoutSession) -> list[PR]:
    best_today: dict[str, float] = defaultdict(float)
    for ls in s.sets:
        if ls.set_type == "working" and ls.load_kg > 0 and ls.reps > 0:
            best_today[ls.exercise_id] = max(
                best_today[ls.exercise_id], e1rm(ls.load_kg, ls.reps, ls.rir)
            )
    out: list[PR] = []
    for ex_id, today in best_today.items():
        prev_rows = db.execute(
            select(LoggedSet.load_kg, LoggedSet.reps, LoggedSet.rir)
            .join(WorkoutSession)
            .where(
                LoggedSet.exercise_id == ex_id,
                LoggedSet.set_type == "working",
                LoggedSet.load_kg > 0,
                WorkoutSession.id != s.id,
                WorkoutSession.started_at < s.started_at,
            )
        ).all()
        if not prev_rows:
            continue
        prev = max(e1rm(load, reps, rir) for load, reps, rir in prev_rows)
        if today > prev + 0.05:
            ex = db.get(Exercise, ex_id)
            out.append(
                PR(
                    exercise_id=ex_id,
                    exercise_name=ex.name if ex else ex_id,
                    e1rm_kg=round(today, 1),
                    previous_best_kg=round(prev, 1),
                )
            )
    return out


def _roll_week(db: Session, program: Program) -> list[str]:
    """Advance the program a week, adjusting per-muscle volume. Returns human notes."""
    notes: list[str] = []
    if not program.adaptive_volume:
        # A written plan: sets stay as written; load/reps progress per exercise only.
        program.current_week += 1
        return notes
    if is_deload_week(program):
        program.mesocycle += 1
        program.current_week = 1
        program.muscle_state = {}
        for d in program.days:
            for pe in d.exercises:
                pe.sets = pe.baseline_sets
        return [f"Deload done — mesocycle {program.mesocycle} starts with baseline volume."]

    # Gather this week's outcomes per primary muscle.
    week_sessions = db.scalars(
        select(WorkoutSession).where(
            WorkoutSession.program_day_id.in_([d.id for d in program.days]),
            WorkoutSession.mesocycle == program.mesocycle,
            WorkoutSession.week == program.current_week,
            WorkoutSession.finished_at.is_not(None),
        )
    ).all()
    exercises = {pe.id: pe for d in program.days for pe in d.exercises}
    trend: dict[str, Trend] = {}
    soreness_vals = [s.readiness["soreness"] for s in week_sessions if s.readiness]
    soreness = round(sum(soreness_vals) / len(soreness_vals)) if soreness_vals else 2
    for s in week_sessions:
        for c in s.changes:
            changed = exercises.get(c["program_exercise_id"])
            if changed is None:
                continue
            m = changed.exercise.primary_muscle
            if c.get("missed"):
                trend[m] = Trend.DROPPED
            elif c["decision"] in ("increase_load", "increase_reps") and trend.get(m) is None:
                trend[m] = Trend.IMPROVED
            else:
                trend.setdefault(m, Trend.HELD)

    entering_deload = program.current_week + 1 >= program.weeks_per_mesocycle
    by_muscle: dict[str, list[ProgramExercise]] = defaultdict(list)
    for pe in exercises.values():
        by_muscle[pe.exercise.primary_muscle].append(pe)

    state: dict[str, Any] = dict(program.muscle_state or {})
    early_deload = False
    if not entering_deload:
        for muscle, pes in sorted(by_muscle.items()):
            total = sum(pe.sets for pe in pes)
            ms = state.get(muscle, {})
            decision = next_week(
                MuscleWeek(
                    sets=total,
                    trend=trend.get(muscle, Trend.HELD),
                    soreness=soreness,
                    drops_in_a_row=int(ms.get("drops_in_a_row", 0)),
                )
            )
            state[muscle] = {"drops_in_a_row": decision.drops_in_a_row, "reason": decision.reason}
            if decision.deload:
                early_deload = True
                notes.append(f"{muscle.replace('_', ' ').title()}: {decision.reason}")
                continue
            added = 0
            for _ in range(decision.next_sets - total):
                candidates = [
                    pe for pe in pes if pe.sets < pe.baseline_sets + MAX_SETS_ABOVE_BASELINE
                ]
                if not candidates:
                    break
                min(candidates, key=lambda pe: (pe.sets, pe.order)).sets += 1
                added += 1
            if added:
                notes.append(f"{muscle.replace('_', ' ').title()}: +{added} set(s) next week.")
    program.muscle_state = state
    program.current_week = program.weeks_per_mesocycle if early_deload else program.current_week + 1
    if is_deload_week(program):
        notes.append("Next week is a deload: half the sets, easier effort.")
    return notes


def finish(db: Session, session_id: str) -> FinishOut:
    s = _load(db, session_id)
    already = s.finished_at is not None
    changes: list[Change] = [Change.model_validate(c) for c in s.changes]
    week_completed = False
    week_notes: list[str] = []
    program: Program | None = None

    if s.program_day_id is not None:
        day = db.get(ProgramDay, s.program_day_id)
        program = day.program if day else None

    if not already:
        s.finished_at = now()
        if (
            program is not None
            and s.mesocycle == program.mesocycle
            and s.week == program.current_week
        ):
            deload = is_deload_week(program)
            by_order: dict[int, list[LoggedSet]] = defaultdict(list)
            for ls in s.sets:
                if ls.set_type == "working":
                    by_order[ls.exercise_order].append(ls)
            for raw in s.plan:
                item = PlanItem.model_validate(raw)
                pe = (
                    db.get(ProgramExercise, item.program_exercise_id)
                    if item.program_exercise_id
                    else None
                )
                if pe is None:
                    continue
                working = [
                    ls for ls in by_order.get(item.order, []) if ls.exercise_id == item.exercise_id
                ]
                changes.append(_progress_one(item, pe, working, deload))
            s.changes = [c.model_dump() for c in changes]
            db.flush()
            if len(done_day_ids(db, program)) >= len(program.days):
                week_completed = True
                week_notes = _roll_week(db, program)
        db.commit()

    s = _load(db, session_id)
    working_sets = [ls for ls in s.sets if ls.set_type != "warmup"]
    end = s.finished_at or now()
    totals = Totals(
        sets=len(working_sets),
        volume_kg=round(sum(ls.load_kg * ls.reps for ls in working_sets), 1),
        duration_sec=int((end - s.started_at).total_seconds()),
    )
    return FinishOut(
        session=SessionOut.model_validate(s),
        changes=changes,
        prs=_prs(db, s),
        totals=totals,
        week_completed=week_completed,
        program_week=program.current_week if program else None,
        program_mesocycle=program.mesocycle if program else None,
        week_notes=week_notes,
    )


def list_sessions(db: Session, limit: int, offset: int) -> list[SessionListItem]:
    rows = db.execute(
        select(
            WorkoutSession,
            func.count(LoggedSet.id),
            func.count(func.distinct(LoggedSet.exercise_id)),
            func.coalesce(func.sum(LoggedSet.load_kg * LoggedSet.reps), 0.0),
        )
        .outerjoin(
            LoggedSet,
            (LoggedSet.session_id == WorkoutSession.id) & (LoggedSet.set_type != "warmup"),
        )
        .where(WorkoutSession.finished_at.is_not(None))
        .group_by(WorkoutSession.id)
        .order_by(WorkoutSession.started_at.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return [
        SessionListItem(
            id=s.id,
            name=s.name,
            started_at=s.started_at,
            finished_at=s.finished_at,
            source=s.source,
            set_count=int(n_sets),
            exercise_count=int(n_ex),
            volume_kg=round(float(vol), 1),
        )
        for s, n_sets, n_ex, vol in rows
    ]
