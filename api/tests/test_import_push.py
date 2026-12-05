"""Importer tests against a small synthetic export in PUSH's format (not real user data)."""

from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from overload_api.importers.push import import_push
from overload_api.models import LoggedSet, WorkoutSession


def _set(
    i: int, w: float, reps: int, unit: str = "kg", done: bool = True, **extra: Any
) -> dict[str, Any]:
    return {
        "id": f"set-{w}-{i}-{reps}-{unit}-{done}-{extra.get('tag', '')}",
        "weight": w,
        "unit": unit,
        "reps": reps,
        "rir": None,
        "index": i,
        "done": done,
        "variation": "straight",
        "subSets": [],
        "completedAt": "2026-03-01T10:10:00.000Z",
        **{k: v for k, v in extra.items() if k != "tag"},
    }


EXPORT = [
    {
        "workoutDetails": {
            "id": "w1",
            "name": "Push",
            "notes": [],
            "startTime": "2026-03-01T10:00:00.000Z",
            "endTime": "2026-03-01T11:00:00.000Z",
            "timezone": "Asia/Tokyo",
        },
        "exercises": [
            {
                "name": "Barbell Bench Press",
                "index": 0,
                "sets": [_set(0, 60, 8), _set(1, 60, 7), _set(2, 60, 5, done=False)],
            },
            {
                "name": "Machine Seated Shoulder Press",
                "index": 1,
                "sets": [
                    _set(
                        0,
                        100,
                        10,
                        unit="lbs",
                        subSets=[
                            {"id": "drop-1", "weight": 70, "unit": "lbs", "reps": 6, "rir": None}
                        ],
                    )
                ],
            },
            {"name": "Front Elbow Plank", "index": 2, "sets": [_set(0, 0, 60, timed=True)]},
            {
                "name": "Walking Lunge",
                "index": 3,
                "sets": [
                    _set(0, 10, 8, unilateral={"side": "left"}, tag="l"),
                    _set(0, 10, 8, unilateral={"side": "right"}, tag="r"),
                ],
            },
            {"name": "Some Brand New Machine", "index": 4, "sets": [_set(0, 20, 12)]},
        ],
    },
    {
        "workoutDetails": {
            "id": "w2",
            "name": "Empty",
            "notes": [],
            "startTime": "2026-03-02T10:00:00.000Z",
            "endTime": None,
        },
        "exercises": [
            {"name": "Barbell Bench Press", "index": 0, "sets": [_set(0, 60, 8, done=False)]}
        ],
    },
]


def test_import_maps_and_converts(db: Session) -> None:
    report = import_push(db, EXPORT)
    assert report.sessions_added == 1 and report.sessions_skipped == 1
    assert report.sets_skipped_not_done == 2
    assert report.custom_exercises == ["Some Brand New Machine"]
    assert report.timezone == "Asia/Tokyo"

    sets = {(s.exercise_id, s.set_type, s.side): s for s in db.scalars(select(LoggedSet))}
    assert sets[("machine-seated-shoulder-press", "working", None)].load_kg == 45.36
    assert sets[("machine-seated-shoulder-press", "drop", None)].load_kg == 31.75
    assert sets[("front-elbow-plank", "working", None)].reps == 60
    assert {k[2] for k in sets if k[0] == "walking-lunge"} == {"left", "right"}

    ws = db.get(WorkoutSession, "w1")
    assert ws is not None and ws.source == "push" and ws.finished_at is not None


def test_import_is_idempotent(db: Session) -> None:
    import_push(db, EXPORT)
    again = import_push(db, EXPORT)
    assert again.sessions_added == 0 and again.sets_added == 0


def test_history_feeds_generator_and_analytics(db: Session, client: TestClient) -> None:
    import_push(db, EXPORT)
    prog = client.put("/profile", json={"days_per_week": 3}).json()
    bench = [
        e
        for d in prog["days"]
        for e in d["exercises"]
        if e["exercise"]["id"] == "barbell-bench-press"
    ]
    assert bench and bench[0]["load_kg"] == 60

    sessions = client.get("/sessions").json()
    assert [s["name"] for s in sessions] == ["Push"]
    series = client.get("/analytics/e1rm/barbell-bench-press").json()
    assert series and series[0]["load_kg"] == 60
    hist = client.get("/exercises/barbell-bench-press/history").json()
    assert len(hist[0]["sets"]) == 2
    assert client.get("/analytics/overview").json()["sessions_total"] == 1
