"""FastAPI entry point."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from overload_api import auth
from overload_api.db import SessionLocal
from overload_api.engine import Decision, ExerciseTarget, LoggedSet, SetType, progress
from overload_api.routers.api import router
from overload_api.services.catalog import seed_exercises


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    with SessionLocal() as db:
        seed_exercises(db)
    yield


app = FastAPI(title="Overload API", version="0.2.0", lifespan=lifespan)
app.include_router(auth.router)
app.include_router(router)
app.middleware("http")(auth.middleware)

# Dev only: lets the Expo web preview (a different origin) call the API.
# Native apps don't send Origin headers, so this doesn't affect them.
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"http://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


class EngineSetIn(BaseModel):
    load_kg: float = Field(ge=0)
    reps: int = Field(ge=0)
    rir: int | None = Field(default=None, ge=0, le=10)
    set_type: SetType = SetType.WORKING


class EngineTargetIn(BaseModel):
    load_kg: float = Field(ge=0)
    rep_min: int = Field(ge=1)
    rep_max: int = Field(ge=1)
    target_rir: int = Field(ge=0, le=5)
    sets: int = Field(ge=1)
    load_increment_kg: float = Field(default=2.5, gt=0)
    consecutive_misses: int = Field(default=0, ge=0)


class EngineProgressIn(BaseModel):
    target: EngineTargetIn
    sets: list[EngineSetIn]


class EngineProgressOut(BaseModel):
    decision: Decision
    next: EngineTargetIn
    reason: str


@app.post("/engine/progress", response_model=EngineProgressOut)
def engine_progress(body: EngineProgressIn) -> EngineProgressOut:
    """Stateless preview of the progression engine (handy for the app before the DB exists)."""
    target = ExerciseTarget(**body.target.model_dump())
    result = progress(target, [LoggedSet(**s.model_dump()) for s in body.sets])
    return EngineProgressOut(
        decision=result.decision,
        next=EngineTargetIn.model_validate(result.next, from_attributes=True),
        reason=result.reason,
    )


def run() -> None:
    import uvicorn

    uvicorn.run("overload_api.main:app", host="0.0.0.0", port=8000, reload=True)
