"""MCP server: lets Claude (Claude Code, Claude Desktop) read training data and edit the plan.

Runs over stdio on the same machine as the API and talks to the same SQLite file through the
service layer, so every edit follows the same rules as the app. Start it with `overload-mcp`;
see the README for registering it with Claude.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from overload_api.db import SessionLocal
from overload_api.models import LoggedSet, Program, WorkoutSession
from overload_api.schemas import PlanExerciseIn, PlanIn, ProgramExercisePatch
from overload_api.services import analytics
from overload_api.services import plan as plans
from overload_api.services.catalog import seed_exercises
from overload_api.services.program import (
    NotFound,
    active_program,
    done_day_ids,
    is_deload_week,
    next_day,
)

INSTRUCTIONS = """\
Overload is the user's personal strength-training app. These tools read their logged training \
and edit their active plan; the app shows every change immediately.

- Weights are kg. Dumbbell weights are per hand. load_kg 0 means bodyweight; null means the \
lifter calibrates on first use.
- A plan has days that run in order each week; each day has exercise slots. Edit by slot_id \
and day_id from get_plan. Exercises are catalog ids; use search_exercises to find one.
- A written plan keeps sets as written. After every session the app progresses load and reps \
per exercise (double progression), so prefer small edits over rewriting targets it manages.
- Read get_plan (and recent history when it matters) before changing anything. Describe the \
change and get the user's agreement before replace_plan, which swaps out the whole plan."""

mcp = MCPServer("overload", instructions=INSTRUCTIONS)

READ = ToolAnnotations(read_only_hint=True, open_world_hint=False)
EDIT = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False)
DESTRUCTIVE = ToolAnnotations(read_only_hint=False, destructive_hint=True, open_world_hint=False)


@contextmanager
def _db() -> Iterator[Session]:
    with SessionLocal() as db:
        try:
            yield db
        except (NotFound, plans.Invalid) as e:
            db.rollback()
            raise ToolError(str(e)) from e


def _plan_view(db: Session, p: Program) -> dict[str, Any]:
    done = done_day_ids(db, p)
    nxt = next_day(db, p)
    return {
        "plan_id": p.id,
        "name": p.name or f"{p.split.replace('_', ' ').title()} (generated)",
        "notes": p.notes,
        "written_plan": not p.adaptive_volume,
        "week": p.current_week if p.adaptive_volume else None,
        "deload_week": is_deload_week(p),
        "next_day": nxt.name if nxt else None,
        "days": [
            {
                "day_id": d.id,
                "name": d.name,
                "done_this_week": d.id in done,
                "exercises": [
                    {
                        "slot_id": pe.id,
                        "exercise_id": pe.exercise_id,
                        "name": pe.exercise.name,
                        "sets": pe.sets,
                        "reps": f"{pe.rep_min}-{pe.rep_max}",
                        "load_kg": pe.load_kg,
                        "rest_sec": pe.rest_sec,
                        "target_rir": pe.target_rir,
                        "notes": pe.notes,
                    }
                    for pe in d.exercises
                ],
            }
            for d in p.days
        ],
    }


def _current(db: Session) -> dict[str, Any]:
    db.expire_all()
    p = active_program(db)
    if p is None:
        raise ToolError("There is no plan yet. Use replace_plan to create one.")
    return _plan_view(db, p)


def _sets_text(sets: list[LoggedSet]) -> str:
    return ", ".join(
        f"{s.load_kg:g}x{s.reps}" + (f" @RIR{s.rir}" if s.rir is not None else "") for s in sets
    )


# --- read --------------------------------------------------------------------


@mcp.tool(annotations=READ)
def get_plan() -> dict[str, Any]:
    """The active training plan: days in order, each exercise slot with its current targets
    (sets, rep range, load, rest, notes) and ids for editing, plus which day is next."""
    with _db() as db:
        return _current(db)


@mcp.tool(annotations=READ)
def search_exercises(query: str, limit: int = 15) -> list[dict[str, Any]]:
    """Find catalog exercises by words in the name, muscle, equipment or movement pattern,
    e.g. 'incline dumbbell', 'hamstring machine', 'lat'."""
    with _db() as db:
        return [
            {
                "exercise_id": e.id,
                "name": e.name,
                "primary_muscle": e.primary_muscle,
                "equipment": e.equipment,
                "pattern": e.pattern,
                "bodyweight": e.is_bodyweight,
            }
            for e in plans.search_exercises(db, query, max(1, min(limit, 50)))
        ]


@mcp.tool(annotations=READ)
def recent_sessions(limit: int = 10) -> list[dict[str, Any]]:
    """The most recent finished workouts with every working set (kg x reps), newest first."""
    with _db() as db:
        rows = db.scalars(
            select(WorkoutSession)
            .where(WorkoutSession.finished_at.is_not(None))
            .options(selectinload(WorkoutSession.sets).selectinload(LoggedSet.exercise))
            .order_by(WorkoutSession.started_at.desc())
            .limit(max(1, min(limit, 50)))
        ).all()
        out = []
        for s in rows:
            by_ex: dict[str, list[LoggedSet]] = {}
            for ls in s.sets:
                if ls.set_type == "working":
                    by_ex.setdefault(ls.exercise.name, []).append(ls)
            out.append(
                {
                    "date": s.started_at.date().isoformat(),
                    "name": s.name,
                    "exercises": {name: _sets_text(sets) for name, sets in by_ex.items()},
                }
            )
        return out


@mcp.tool(annotations=READ)
def exercise_history(exercise: str, limit: int = 8) -> dict[str, Any]:
    """Recent sessions of one exercise (id or name) with sets and best estimated 1RM."""
    with _db() as db:
        ex = plans.resolve_exercise(db, exercise)
        entries = analytics.exercise_history(db, ex.id, max(1, min(limit, 30)))
        return {
            "exercise_id": ex.id,
            "name": ex.name,
            "sessions": [
                {
                    "date": e.date.date().isoformat(),
                    "sets": ", ".join(f"{s.load_kg:g}x{s.reps}" for s in e.sets),
                    "best_e1rm_kg": round(e.best_e1rm_kg, 1),
                }
                for e in entries
            ],
        }


@mcp.tool(annotations=READ)
def training_summary() -> dict[str, Any]:
    """Totals, this week's sessions and sets, streak, top lifts, and weekly volume (8 weeks)."""
    with _db() as db:
        return {
            "overview": analytics.overview(db).model_dump(mode="json"),
            "weekly_volume": [v.model_dump(mode="json") for v in analytics.weekly_volume(db, 8)],
        }


# --- edit --------------------------------------------------------------------


@mcp.tool(annotations=EDIT)
def update_exercise(
    slot_id: int,
    sets: int | None = None,
    rep_min: int | None = None,
    rep_max: int | None = None,
    load_kg: float | None = None,
    rest_sec: int | None = None,
    target_rir: int | None = None,
    notes: str | None = None,
    swap_to: str | None = None,
) -> dict[str, Any]:
    """Change one exercise slot. Only the fields you pass change. `swap_to` (exercise id or
    name) replaces the movement and clears its load unless you pass load_kg. Pass notes=""
    to clear the notes. Returns the updated plan."""
    fields = {
        "sets": sets,
        "rep_min": rep_min,
        "rep_max": rep_max,
        "load_kg": load_kg,
        "rest_sec": rest_sec,
        "target_rir": target_rir,
        "notes": notes,
    }
    try:
        patch = ProgramExercisePatch.model_validate(
            {k: v for k, v in fields.items() if v is not None}
        )
    except ValueError as e:
        raise ToolError(str(e)) from e
    with _db() as db:
        plans.update_exercise(db, slot_id, patch, exercise=swap_to)
        if swap_to is not None and load_kg is not None:
            plans.update_exercise(db, slot_id, ProgramExercisePatch(load_kg=load_kg))
        return _current(db)


@mcp.tool(annotations=EDIT)
def add_exercise(
    day_id: int,
    exercise: str,
    sets: int,
    rep_min: int,
    rep_max: int,
    load_kg: float | None = None,
    rest_sec: int = 120,
    target_rir: int = 2,
    notes: str | None = None,
    position: int | None = None,
) -> dict[str, Any]:
    """Add an exercise (id or name) to a day. position is 0-based; default is the end.
    Leave load_kg empty to calibrate on first use. Returns the updated plan."""
    try:
        spec = PlanExerciseIn(
            exercise=exercise,
            sets=sets,
            rep_min=rep_min,
            rep_max=rep_max,
            load_kg=load_kg,
            rest_sec=rest_sec,
            target_rir=target_rir,
            notes=notes,
        )
    except ValueError as e:
        raise ToolError(str(e)) from e
    with _db() as db:
        plans.add_exercise(db, day_id, spec, position)
        return _current(db)


@mcp.tool(annotations=DESTRUCTIVE)
def remove_exercise(slot_id: int) -> dict[str, Any]:
    """Remove an exercise slot from its day. Logged history is kept. Returns the updated plan."""
    with _db() as db:
        plans.remove_exercise(db, slot_id)
        return _current(db)


@mcp.tool(annotations=EDIT)
def move_exercise(slot_id: int, position: int) -> dict[str, Any]:
    """Move an exercise within its day to a 0-based position. Returns the updated plan."""
    with _db() as db:
        plans.move_exercise(db, slot_id, position)
        return _current(db)


@mcp.tool(annotations=EDIT)
def rename_day(day_id: int, name: str) -> dict[str, Any]:
    """Rename a training day. Returns the updated plan."""
    with _db() as db:
        plans.rename_day(db, day_id, name)
        return _current(db)


@mcp.tool(annotations=EDIT)
def update_plan_info(name: str | None = None, notes: str | None = None) -> dict[str, Any]:
    """Change the plan's name or its general notes (schedule, progression and effort rules
    the lifter sees in the app). Returns the updated plan."""
    with _db() as db:
        plans.update_program(db, name=name, notes=notes)
        return _current(db)


@mcp.tool(annotations=DESTRUCTIVE)
def replace_plan(plan: PlanIn) -> dict[str, Any]:
    """Replace the whole active plan with a new written one (days in weekly order, each with
    exercises by id or name). The old plan is archived and history is kept. Confirm with the
    user first. Nothing changes if any exercise can't be found. Returns the new plan."""
    with _db() as db:
        plans.replace_program(db, plan)
        return _current(db)


def main() -> None:
    with SessionLocal() as db:
        seed_exercises(db)
    mcp.run("stdio")


if __name__ == "__main__":
    main()
