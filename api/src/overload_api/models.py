"""ORM tables. Single-user app: no user_id columns (see DESIGN.md tradeoffs).

All loads are stored in kg; conversion happens at the edges.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Integer, String, Text, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from overload_api.db import Base, UTCDateTime, now


class Exercise(Base):
    __tablename__ = "exercises"

    id: Mapped[str] = mapped_column(String, primary_key=True)  # slug
    name: Mapped[str] = mapped_column(String, unique=True)
    primary_muscle: Mapped[str] = mapped_column(String, index=True)
    secondary_muscles: Mapped[list[str]] = mapped_column(JSON, default=list)
    equipment: Mapped[str] = mapped_column(String)
    pattern: Mapped[str] = mapped_column(String, index=True)
    is_compound: Mapped[bool] = mapped_column(Boolean, default=False)
    load_increment_kg: Mapped[float] = mapped_column(Float, default=2.5)
    is_bodyweight: Mapped[bool] = mapped_column(Boolean, default=False)
    is_timed: Mapped[bool] = mapped_column(Boolean, default=False)
    is_custom: Mapped[bool] = mapped_column(Boolean, default=False)


class Profile(Base):
    __tablename__ = "profile"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    goal: Mapped[str] = mapped_column(String, default="hypertrophy")
    experience: Mapped[str] = mapped_column(String, default="intermediate")
    days_per_week: Mapped[int] = mapped_column(Integer, default=4)
    session_minutes: Mapped[int] = mapped_column(Integer, default=60)
    equipment: Mapped[list[str]] = mapped_column(JSON, default=list)
    unit: Mapped[str] = mapped_column(String, default="kg")
    timezone: Mapped[str] = mapped_column(String, default="UTC")


class Program(Base):
    __tablename__ = "programs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    split: Mapped[str] = mapped_column(String)
    status: Mapped[str] = mapped_column(String, default="active", index=True)  # active|archived
    mesocycle: Mapped[int] = mapped_column(Integer, default=1)
    current_week: Mapped[int] = mapped_column(Integer, default=1)
    weeks_per_mesocycle: Mapped[int] = mapped_column(Integer, default=5)  # last is deload
    name: Mapped[str | None] = mapped_column(String, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Generated programs add sets week to week and deload; a written plan keeps its sets fixed
    # and only progresses load/reps per exercise.
    adaptive_volume: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    # Per-muscle volume bookkeeping across weeks, e.g. {"chest": {"drops_in_a_row": 1}}.
    muscle_state: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now)

    days: Mapped[list[ProgramDay]] = relationship(
        back_populates="program", order_by="ProgramDay.day_index", cascade="all, delete-orphan"
    )


class ProgramDay(Base):
    __tablename__ = "program_days"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    program_id: Mapped[int] = mapped_column(ForeignKey("programs.id", ondelete="CASCADE"))
    day_index: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String)
    kind: Mapped[str] = mapped_column(String)  # full|upper|lower|push|pull|legs

    program: Mapped[Program] = relationship(back_populates="days")
    exercises: Mapped[list[ProgramExercise]] = relationship(
        back_populates="day", order_by="ProgramExercise.order", cascade="all, delete-orphan"
    )


class ProgramExercise(Base):
    """Current target for one exercise slot. The engine mutates this after each session."""

    __tablename__ = "program_exercises"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    day_id: Mapped[int] = mapped_column(ForeignKey("program_days.id", ondelete="CASCADE"))
    exercise_id: Mapped[str] = mapped_column(ForeignKey("exercises.id"))
    order: Mapped[int] = mapped_column(Integer)
    superset_group: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sets: Mapped[int] = mapped_column(Integer)
    baseline_sets: Mapped[int] = mapped_column(Integer)
    rep_min: Mapped[int] = mapped_column(Integer)
    rep_max: Mapped[int] = mapped_column(Integer)
    target_rir: Mapped[int] = mapped_column(Integer)
    rest_sec: Mapped[int] = mapped_column(Integer)
    load_kg: Mapped[float | None] = mapped_column(Float, nullable=True)  # None = calibrate
    consecutive_misses: Mapped[int] = mapped_column(Integer, default=0)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    day: Mapped[ProgramDay] = relationship(back_populates="exercises")
    exercise: Mapped[Exercise] = relationship()


class WorkoutSession(Base):
    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String, primary_key=True)  # UUID (client or import)
    name: Mapped[str] = mapped_column(String)
    program_day_id: Mapped[int | None] = mapped_column(
        ForeignKey("program_days.id", ondelete="SET NULL"), nullable=True
    )
    mesocycle: Mapped[int | None] = mapped_column(Integer, nullable=True)
    week: Mapped[int | None] = mapped_column(Integer, nullable=True)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    source: Mapped[str] = mapped_column(String, default="app")  # app|push
    external_id: Mapped[str | None] = mapped_column(String, nullable=True, unique=True)
    readiness: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    # Snapshot of what was planned when the session started (readiness-adjusted).
    plan: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    # Engine output computed on finish, kept so the summary can be re-shown.
    changes: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)

    sets: Mapped[list[LoggedSet]] = relationship(
        back_populates="session",
        order_by="(LoggedSet.exercise_order, LoggedSet.set_index)",
        cascade="all, delete-orphan",
    )


class LoggedSet(Base):
    __tablename__ = "logged_sets"
    id: Mapped[str] = mapped_column(String, primary_key=True)  # client-generated UUID
    session_id: Mapped[str] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"))
    exercise_id: Mapped[str] = mapped_column(ForeignKey("exercises.id"), index=True)
    exercise_order: Mapped[int] = mapped_column(Integer)
    set_index: Mapped[int] = mapped_column(Integer)
    set_type: Mapped[str] = mapped_column(String, default="working")  # warmup|working|drop
    load_kg: Mapped[float] = mapped_column(Float, default=0)
    reps: Mapped[int] = mapped_column(Integer, default=0)  # seconds for timed exercises
    rir: Mapped[int | None] = mapped_column(Integer, nullable=True)
    side: Mapped[str | None] = mapped_column(String, nullable=True)  # left|right for unilateral
    superset_group: Mapped[int | None] = mapped_column(Integer, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    session: Mapped[WorkoutSession] = relationship(back_populates="sets")
    exercise: Mapped[Exercise] = relationship()
