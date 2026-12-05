"""Import a PUSH app JSON export into Overload's history.

Mapping decisions:
- Only sets marked done are imported (not-done sets were planned, not lifted).
- lbs are converted to kg; everything is stored in kg.
- Timed sets (planks) keep seconds in `reps`; the exercise is flagged is_timed.
- Unilateral sets keep their side; PUSH drop-set `subSets` become `drop` sets.
- Consecutive exercises flagged as a superset share a superset_group.
- Re-running is safe: sessions are keyed by PUSH's workout id.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from overload_api.db import SessionLocal
from overload_api.models import Exercise, LoggedSet, Profile, WorkoutSession
from overload_api.services.catalog import seed_exercises

LB_TO_KG = 0.45359237
DROP_INDEX_OFFSET = 100  # drop sets get set_index 100+ so they never collide with main sets


@dataclass
class ImportReport:
    sessions_added: int = 0
    sessions_skipped: int = 0
    sets_added: int = 0
    sets_skipped_not_done: int = 0
    custom_exercises: list[str] = field(default_factory=list)
    timezone: str | None = None


def _ts(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)


def _kg(weight: float | None, unit: str | None) -> float:
    w = float(weight or 0)
    return round(w * LB_TO_KG, 2) if unit == "lbs" else round(w, 2)


def _exercise(db: Session, name: str, cache: dict[str, Exercise], report: ImportReport) -> Exercise:
    if name in cache:
        return cache[name]
    ex = db.scalars(select(Exercise).where(Exercise.name == name)).first()
    if ex is None:
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
        ex = Exercise(
            id=slug,
            name=name,
            primary_muscle="other",
            secondary_muscles=[],
            equipment="machine",
            pattern="other",
            is_custom=True,
        )
        db.add(ex)
        report.custom_exercises.append(name)
    cache[name] = ex
    return ex


def import_push(db: Session, workouts: list[dict[str, Any]]) -> ImportReport:
    report = ImportReport()
    cache: dict[str, Exercise] = {}
    existing = set(
        db.scalars(select(WorkoutSession.external_id).where(WorkoutSession.source == "push"))
    )
    latest_tz: tuple[datetime, str] | None = None

    for w in workouts:
        wd = w["workoutDetails"]
        started = _ts(wd.get("startTime"))
        if started is None:
            continue
        if wd.get("timezone") and (latest_tz is None or started > latest_tz[0]):
            latest_tz = (started, wd["timezone"])
        if wd["id"] in existing:
            report.sessions_skipped += 1
            continue

        session = WorkoutSession(
            id=wd["id"],
            external_id=wd["id"],
            name=wd.get("name") or "Workout",
            source="push",
            started_at=started,
            plan=[],
            changes=[],
        )
        last_done: datetime | None = None
        group: int | None = None
        for order, e in enumerate(sorted(w["exercises"], key=lambda e: e.get("index", 0))):
            ex = _exercise(db, e["name"], cache, report)
            is_superset = any("superset" in s for s in e["sets"])
            group = (group if group is not None else order) if is_superset else None
            if any(s.get("timed") for s in e["sets"]) and not ex.is_timed and ex.is_custom:
                ex.is_timed = True

            for s in e["sets"]:
                if not s.get("done"):
                    report.sets_skipped_not_done += 1
                    continue
                done_at = _ts(s.get("completedAt"))
                if done_at and (last_done is None or done_at > last_done):
                    last_done = done_at
                side = (s.get("unilateral") or {}).get("side")
                session.sets.append(
                    LoggedSet(
                        id=s["id"],
                        exercise_id=ex.id,
                        exercise_order=order,
                        set_index=int(s.get("index", 0)),
                        set_type="working",
                        load_kg=_kg(s.get("weight"), s.get("unit")),
                        reps=int(s.get("reps") or 0),
                        rir=s.get("rir"),
                        side=side if side in ("left", "right") else None,
                        superset_group=group,
                        completed_at=done_at,
                    )
                )
                report.sets_added += 1
                for j, sub in enumerate(s.get("subSets") or []):
                    session.sets.append(
                        LoggedSet(
                            id=sub["id"],
                            exercise_id=ex.id,
                            exercise_order=order,
                            set_index=DROP_INDEX_OFFSET + int(s.get("index", 0)) * 10 + j,
                            set_type="drop",
                            load_kg=_kg(sub.get("weight"), sub.get("unit")),
                            reps=int(sub.get("reps") or 0),
                            rir=sub.get("rir"),
                            superset_group=group,
                            completed_at=done_at,
                        )
                    )
                    report.sets_added += 1

        session.finished_at = _ts(wd.get("endTime")) or last_done or started
        if session.sets:
            db.add(session)
            report.sessions_added += 1
        else:
            report.sessions_skipped += 1

    if latest_tz:
        report.timezone = latest_tz[1]
        profile = db.get(Profile, 1)
        if profile is not None and profile.timezone == "UTC":
            profile.timezone = latest_tz[1]
    db.commit()
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Import a PUSH JSON export into Overload")
    parser.add_argument("path", type=Path)
    args = parser.parse_args(argv)
    data = json.loads(args.path.read_text())
    with SessionLocal() as db:
        seed_exercises(db)
        report = import_push(db, data)
    print(
        f"sessions: +{report.sessions_added} (skipped {report.sessions_skipped}) | "
        f"sets: +{report.sets_added} (not-done skipped {report.sets_skipped_not_done})"
    )
    if report.custom_exercises:
        print("created custom exercises:", ", ".join(report.custom_exercises))
    if report.timezone:
        print("latest timezone in export:", report.timezone)
    return 0


if __name__ == "__main__":
    sys.exit(main())
