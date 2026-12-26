"""HTTP layer only: validation, status codes, wiring to services. No business logic here."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from overload_api.ai.planner import (
    MODEL,
    AIFailed,
    AIUnavailable,
    ClaudePlanner,
    Planner,
    configured,
)
from overload_api.db import get_db
from overload_api.models import Exercise, Profile
from overload_api.schemas import (
    AIStatus,
    CustomSessionStart,
    E1rmPoint,
    ExerciseCreate,
    ExerciseHistoryEntry,
    ExerciseOut,
    FinishOut,
    Overview,
    PlanItemReplace,
    ProfileIn,
    ProfileOut,
    ProgramExerciseOut,
    ProgramExercisePatch,
    ProgramOut,
    SessionListItem,
    SessionOut,
    SessionStart,
    SetIn,
    SetOut,
    SwapRequest,
    SwapSuggestions,
    TodayOut,
    VolumePoint,
    WorkoutProposal,
    WorkoutRequest,
)
from overload_api.services import ai, analytics, sessions
from overload_api.services import program as programs
from overload_api.services.program import NotFound

DB = Annotated[Session, Depends(get_db)]


def get_planner() -> Planner:
    """Overridden in tests and evals. A new client per request is cheap; it holds no state."""
    return ClaudePlanner()


AI = Annotated[Planner, Depends(get_planner)]
router = APIRouter()


def _404(e: NotFound) -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, str(e))


# --- profile / onboarding ----------------------------------------------------


@router.get("/profile", response_model=ProfileOut | None, tags=["profile"])
def get_profile(db: DB) -> Profile | None:
    return db.get(Profile, 1)


@router.put("/profile", response_model=ProgramOut, tags=["profile"])
def put_profile(body: ProfileIn, db: DB, regenerate: bool = True) -> ProgramOut:
    """Create/update the profile (this is onboarding) and, by default, generate a fresh program."""
    p = db.get(Profile, 1) or Profile(id=1)
    for k, v in body.model_dump().items():
        setattr(p, k, v)
    db.add(p)
    db.commit()
    prog = programs.active_program(db)
    if regenerate or prog is None:
        prog = programs.generate_program(db, p)
    return programs.to_out(db, prog)


# --- program -----------------------------------------------------------------


@router.get("/program", response_model=ProgramOut | None, tags=["program"])
def get_program(db: DB) -> ProgramOut | None:
    p = programs.active_program(db)
    return programs.to_out(db, p) if p else None


@router.patch("/program/exercises/{pe_id}", response_model=ProgramExerciseOut, tags=["program"])
def patch_program_exercise(pe_id: int, body: ProgramExercisePatch, db: DB) -> ProgramExerciseOut:
    try:
        pe = programs.patch_exercise(db, pe_id, body)
    except NotFound as e:
        raise _404(e) from e
    return ProgramExerciseOut.model_validate(pe)


@router.get("/today", response_model=TodayOut, tags=["program"])
def today(db: DB) -> TodayOut:
    p = programs.active_program(db)
    active = sessions.active_session(db)
    if p is None:
        return TodayOut(
            program_id=None,
            day=None,
            week=None,
            mesocycle=None,
            is_deload_week=False,
            active_session_id=active.id if active else None,
        )
    out = programs.to_out(db, p)
    nxt = programs.next_day(db, p)
    day = next((d for d in out.days if nxt and d.id == nxt.id), None)
    return TodayOut(
        program_id=p.id,
        program_name=p.name,
        adaptive_volume=p.adaptive_volume,
        day=day,
        week=p.current_week,
        mesocycle=p.mesocycle,
        is_deload_week=out.is_deload_week,
        active_session_id=active.id if active else None,
    )


# --- sessions ----------------------------------------------------------------


@router.post("/sessions", response_model=SessionOut, tags=["sessions"])
def start_session(body: SessionStart, db: DB) -> SessionOut:
    p = programs.active_program(db)
    if p is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "No program yet — complete onboarding first")
    try:
        return sessions.start(db, p, body.program_day_id, body.id)
    except NotFound as e:
        raise _404(e) from e


@router.post("/sessions/custom", response_model=SessionOut, tags=["sessions"])
def start_custom_session(body: CustomSessionStart, db: DB) -> SessionOut:
    """Start a one-off session (e.g. an AI-proposed workout). It isn't part of the program."""
    try:
        return sessions.start_custom(db, body)
    except NotFound as e:
        raise _404(e) from e


@router.get("/sessions", response_model=list[SessionListItem], tags=["sessions"])
def list_sessions(
    db: DB,
    limit: Annotated[int, Query(ge=1, le=200)] = 30,
    offset: int = 0,
    since: Annotated[datetime | None, Query(description="Started at or after")] = None,
    until: Annotated[datetime | None, Query(description="Started before")] = None,
) -> list[SessionListItem]:
    return sessions.list_sessions(db, limit, offset, since, until)


@router.get("/sessions/{session_id}", response_model=SessionOut, tags=["sessions"])
def get_session(session_id: str, db: DB) -> SessionOut:
    try:
        return sessions.get(db, session_id)
    except NotFound as e:
        raise _404(e) from e


@router.put("/sessions/{session_id}/plan/{order}", response_model=SessionOut, tags=["sessions"])
def replace_plan_item(session_id: str, order: int, body: PlanItemReplace, db: DB) -> SessionOut:
    """Replace one exercise in an unfinished workout. The program itself is unchanged."""
    try:
        return sessions.replace_item(db, session_id, order, body.exercise_id)
    except NotFound as e:
        raise _404(e) from e
    except sessions.Conflict as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e


@router.put("/sessions/{session_id}/sets/{set_id}", response_model=SetOut, tags=["sessions"])
def put_set(session_id: str, set_id: str, body: SetIn, db: DB) -> SetOut:
    """Idempotent upsert keyed by a client-generated id, so offline retries are safe."""
    try:
        return SetOut.model_validate(sessions.upsert_set(db, session_id, set_id, body))
    except NotFound as e:
        raise _404(e) from e
    except sessions.Conflict as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e


@router.delete(
    "/sessions/{session_id}/sets/{set_id}",
    status_code=204,
    tags=["sessions"],
    response_class=Response,
)
def delete_set(session_id: str, set_id: str, db: DB) -> None:
    sessions.delete_set(db, session_id, set_id)


@router.post("/sessions/{session_id}/finish", response_model=FinishOut, tags=["sessions"])
def finish_session(session_id: str, db: DB) -> FinishOut:
    """Runs the progression engine. Idempotent: finishing twice returns the same summary."""
    try:
        return sessions.finish(db, session_id)
    except NotFound as e:
        raise _404(e) from e


@router.delete(
    "/sessions/{session_id}", status_code=204, tags=["sessions"], response_class=Response
)
def discard_session(session_id: str, db: DB) -> None:
    try:
        sessions.discard(db, session_id)
    except NotFound as e:
        raise _404(e) from e
    except sessions.Conflict as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e


# --- exercises ---------------------------------------------------------------


@router.get("/exercises", response_model=list[ExerciseOut], tags=["exercises"])
def list_exercises(
    db: DB, q: str | None = None, muscle: str | None = None, pattern: str | None = None
) -> list[Exercise]:
    stmt = select(Exercise).order_by(Exercise.name)
    if q:
        stmt = stmt.where(Exercise.name.ilike(f"%{q}%"))
    if muscle:
        stmt = stmt.where(or_(Exercise.primary_muscle == muscle))
    if pattern:
        stmt = stmt.where(Exercise.pattern == pattern)
    return list(db.scalars(stmt))


@router.post("/exercises", response_model=ExerciseOut, status_code=201, tags=["exercises"])
def create_exercise(body: ExerciseCreate, db: DB) -> Exercise:
    slug = re.sub(r"[^a-z0-9]+", "-", body.name.lower()).strip("-")
    if (
        db.get(Exercise, slug)
        or db.scalars(select(Exercise).where(Exercise.name == body.name)).first()
    ):
        raise HTTPException(status.HTTP_409_CONFLICT, "An exercise with that name exists")
    ex = Exercise(id=slug, is_custom=True, **body.model_dump())
    db.add(ex)
    db.commit()
    return ex


@router.get("/exercises/{exercise_id}", response_model=ExerciseOut, tags=["exercises"])
def get_exercise(exercise_id: str, db: DB) -> Exercise:
    ex = db.get(Exercise, exercise_id)
    if ex is None:
        raise HTTPException(404, "exercise not found")
    return ex


@router.get(
    "/exercises/{exercise_id}/history",
    response_model=list[ExerciseHistoryEntry],
    tags=["exercises"],
)
def exercise_history(
    exercise_id: str, db: DB, limit: Annotated[int, Query(ge=1, le=100)] = 20
) -> list[ExerciseHistoryEntry]:
    return analytics.exercise_history(db, exercise_id, limit)


# --- analytics ---------------------------------------------------------------


@router.get("/analytics/overview", response_model=Overview, tags=["analytics"])
def overview(db: DB) -> Overview:
    return analytics.overview(db)


@router.get("/analytics/volume", response_model=list[VolumePoint], tags=["analytics"])
def volume(db: DB, weeks: Annotated[int, Query(ge=1, le=52)] = 8) -> list[VolumePoint]:
    return analytics.weekly_volume(db, weeks)


@router.get("/analytics/e1rm/{exercise_id}", response_model=list[E1rmPoint], tags=["analytics"])
def e1rm(exercise_id: str, db: DB) -> list[E1rmPoint]:
    return analytics.e1rm_series(db, exercise_id)


# --- AI ------------------------------------------------------------------------


def _ai_error(e: Exception) -> HTTPException:
    if isinstance(e, AIUnavailable):
        return HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(e))
    if isinstance(e, ai.NeedsProfile):
        return HTTPException(status.HTTP_409_CONFLICT, str(e))
    if isinstance(e, NotFound):
        return _404(e)
    return HTTPException(status.HTTP_502_BAD_GATEWAY, str(e))


@router.get("/ai/status", response_model=AIStatus, tags=["ai"])
def ai_status() -> AIStatus:
    return AIStatus(configured=configured(), model=MODEL)


@router.post(
    "/ai/workout",
    response_model=WorkoutProposal,
    tags=["ai"],
    responses={502: {"description": "Model output unusable"}, 503: {"description": "No AI"}},
)
def ai_workout(body: WorkoutRequest, db: DB, planner: AI) -> WorkoutProposal:
    """Propose a one-off workout from a free-text request. Nothing is saved: start it with
    POST /sessions/custom once the lifter accepts it."""
    try:
        return ai.propose_workout(db, planner, body)
    except (AIUnavailable, AIFailed, ai.NeedsProfile) as e:
        raise _ai_error(e) from e


@router.post(
    "/program/exercises/{pe_id}/swap-suggestions",
    response_model=SwapSuggestions,
    tags=["ai"],
    responses={502: {"description": "Model output unusable"}, 503: {"description": "No AI"}},
)
def ai_swap(pe_id: int, body: SwapRequest, db: DB, planner: AI) -> SwapSuggestions:
    """Rank same-pattern alternatives for a program slot against the lifter's reason.
    Nothing changes until the lifter picks one (PATCH /program/exercises/{pe_id})."""
    try:
        return ai.suggest_swaps(db, planner, pe_id, body.reason)
    except (AIUnavailable, AIFailed, ai.NeedsProfile, NotFound) as e:
        raise _ai_error(e) from e
