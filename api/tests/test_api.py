import uuid
from typing import Any

from fastapi.testclient import TestClient

PROFILE = {
    "goal": "hypertrophy",
    "experience": "intermediate",
    "days_per_week": 2,
    "session_minutes": 60,
    "equipment": ["barbell", "dumbbell", "cable", "machine"],
    "unit": "kg",
    "timezone": "Asia/Tokyo",
}


def onboard(client: TestClient, **overrides: Any) -> dict[str, Any]:
    r = client.put("/profile", json={**PROFILE, **overrides})
    assert r.status_code == 200, r.text
    data: dict[str, Any] = r.json()
    return data


def start(client: TestClient, day_id: int, **extra: Any) -> dict[str, Any]:
    r = client.post("/sessions", json={"program_day_id": day_id, **extra})
    assert r.status_code == 200, r.text
    data: dict[str, Any] = r.json()
    return data


def log_plan(
    client: TestClient, session: dict[str, Any], reps: str = "top", load: float = 50
) -> None:
    for item in session["plan"]:
        for i in range(item["sets"]):
            r = reps_for(item, reps)
            body = {
                "exercise_id": item["exercise_id"],
                "exercise_order": item["order"],
                "set_index": i,
                "load_kg": item["load_kg"] if item["load_kg"] is not None else load,
                "reps": r,
                "rir": item["target_rir"],
            }
            res = client.put(f"/sessions/{session['id']}/sets/{uuid.uuid4()}", json=body)
            assert res.status_code == 200, res.text


def reps_for(item: dict[str, Any], mode: str) -> int:
    reps: int = {"top": item["rep_max"], "mid": item["rep_min"], "miss": item["rep_min"] - 2}[mode]
    return reps


def test_health(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}


def test_engine_progress_endpoint(client: TestClient) -> None:
    body = {
        "target": {"load_kg": 60, "rep_min": 8, "rep_max": 12, "target_rir": 2, "sets": 3},
        "sets": [{"load_kg": 60, "reps": 12, "rir": 2}] * 3,
    }
    data = client.post("/engine/progress", json=body).json()
    assert data["decision"] == "increase_load"
    assert data["next"]["load_kg"] == 62.5


def test_engine_progress_validates(client: TestClient) -> None:
    body = {"target": {"load_kg": -1, "rep_min": 8, "rep_max": 12, "target_rir": 2, "sets": 3}}
    assert client.post("/engine/progress", json=body).status_code == 422


def test_no_profile_means_no_program(client: TestClient) -> None:
    assert client.get("/profile").json() is None
    today = client.get("/today").json()
    assert today["day"] is None
    assert client.post("/sessions", json={"program_day_id": 1}).status_code == 409


def test_onboarding_generates_program(client: TestClient) -> None:
    prog = onboard(client)
    assert prog["split"] == "full_body"
    assert len(prog["days"]) == 2
    assert all(d["exercises"] for d in prog["days"])
    assert client.get("/today").json()["day"]["id"] == prog["days"][0]["id"]


def test_full_session_flow_calibrates_then_progresses(client: TestClient) -> None:
    prog = onboard(client)
    day = prog["days"][0]

    # Fresh user: no loads yet -> first finish calibrates.
    s1 = start(client, day["id"])
    assert all(item["load_kg"] is None or item["is_bodyweight"] for item in s1["plan"])
    log_plan(client, s1, "top", load=40)
    f1 = client.post(f"/sessions/{s1['id']}/finish").json()
    decisions = {c["decision"] for c in f1["changes"]}
    assert "calibrated" in decisions
    assert f1["totals"]["sets"] > 0

    # Finishing twice is idempotent.
    again = client.post(f"/sessions/{s1['id']}/finish").json()
    assert again["changes"] == f1["changes"]

    # Day 2 completes week 1 -> program rolls to week 2.
    s2 = start(client, prog["days"][1]["id"])
    log_plan(client, s2, "top", load=40)
    f2 = client.post(f"/sessions/{s2['id']}/finish").json()
    assert f2["week_completed"] is True
    assert f2["program_week"] == 2

    # Week 2, day 1: hitting the top of the range now adds load.
    s3 = start(client, day["id"])
    weighted = [i for i in s3["plan"] if not i["is_bodyweight"]]
    assert weighted and all(i["load_kg"] == 40 for i in weighted)
    log_plan(client, s3, "top")
    f3 = client.post(f"/sessions/{s3['id']}/finish").json()
    inc = [c for c in f3["changes"] if c["decision"] == "increase_load"]
    assert inc and all(c["after"]["load_kg"] > c["before"]["load_kg"] for c in inc)


def test_set_upsert_is_idempotent(client: TestClient) -> None:
    prog = onboard(client)
    s = start(client, prog["days"][0]["id"])
    item = s["plan"][0]
    set_id = str(uuid.uuid4())
    body = {
        "exercise_id": item["exercise_id"],
        "exercise_order": 0,
        "set_index": 0,
        "load_kg": 50,
        "reps": 8,
    }
    client.put(f"/sessions/{s['id']}/sets/{set_id}", json=body)
    client.put(f"/sessions/{s['id']}/sets/{set_id}", json={**body, "reps": 9})
    sets = client.get(f"/sessions/{s['id']}").json()["sets"]
    assert len(sets) == 1 and sets[0]["reps"] == 9
    client.delete(f"/sessions/{s['id']}/sets/{set_id}")
    assert client.get(f"/sessions/{s['id']}").json()["sets"] == []


def test_start_resumes_active_session(client: TestClient) -> None:
    prog = onboard(client)
    a = start(client, prog["days"][0]["id"])
    b = start(client, prog["days"][1]["id"])
    assert a["id"] == b["id"]
    assert client.get("/today").json()["active_session_id"] == a["id"]
    assert client.delete(f"/sessions/{a['id']}").status_code == 204
    assert client.get("/today").json()["active_session_id"] is None


def test_swap_exercise_resets_load(client: TestClient) -> None:
    prog = onboard(client)
    pe = prog["days"][0]["exercises"][0]
    r = client.patch(
        f"/program/exercises/{pe['id']}", json={"exercise_id": "goblet-squat", "sets": 4}
    )
    assert r.status_code == 200
    assert r.json()["exercise"]["id"] == "goblet-squat"
    assert r.json()["load_kg"] is None and r.json()["sets"] == 4


def test_mesocycle_deload_and_reset(client: TestClient) -> None:
    prog = onboard(client, days_per_week=1)
    day_id = prog["days"][0]["id"]
    for week in range(1, 6):
        s = start(client, day_id)
        if week == 5:
            base = {
                e["id"]: e["sets"] for e in client.get("/program").json()["days"][0]["exercises"]
            }
            assert all(
                i["sets"] <= max(1, round(base[i["program_exercise_id"]] * 0.5)) for i in s["plan"]
            )
        log_plan(client, s, "mid", load=30)
        f = client.post(f"/sessions/{s['id']}/finish").json()
        assert f["week_completed"]
    p = client.get("/program").json()
    assert (p["mesocycle"], p["current_week"]) == (2, 1)


def test_custom_exercise_and_listing(client: TestClient) -> None:
    r = client.post(
        "/exercises",
        json={
            "name": "Landmine Press",
            "primary_muscle": "chest",
            "equipment": "barbell",
            "pattern": "v_push",
        },
    )
    assert r.status_code == 201 and r.json()["is_custom"]
    assert (
        client.post(
            "/exercises",
            json={
                "name": "Landmine Press",
                "primary_muscle": "chest",
                "equipment": "barbell",
                "pattern": "v_push",
            },
        ).status_code
        == 409
    )
    names = [e["name"] for e in client.get("/exercises", params={"q": "landmine"}).json()]
    assert names == ["Landmine Press"]


def test_replace_item_in_session_only(client: TestClient) -> None:
    prog = onboard(client)
    day = prog["days"][0]
    s = start(client, day["id"])
    item = s["plan"][1]
    old_set = {
        "exercise_id": item["exercise_id"],
        "exercise_order": item["order"],
        "set_index": 0,
        "load_kg": 40,
        "reps": 8,
    }
    client.put(f"/sessions/{s['id']}/sets/{uuid.uuid4()}", json=old_set)

    r = client.put(
        f"/sessions/{s['id']}/plan/{item['order']}", json={"exercise_id": "goblet-squat"}
    )
    assert r.status_code == 200, r.text
    new = r.json()["plan"][1]
    assert new["exercise_id"] == "goblet-squat" and new["name"] == "Goblet Squat"
    assert new["program_exercise_id"] is None
    assert (new["sets"], new["rep_min"], new["order"]) == (
        item["sets"],
        item["rep_min"],
        item["order"],
    )
    assert r.json()["sets"] == []  # the old lift's logged set went with it

    # The program slot is untouched and isn't progressed by the replacement's sets.
    log_plan(client, r.json())
    fin = client.post(f"/sessions/{s['id']}/finish").json()
    assert all(c["exercise_id"] != "goblet-squat" for c in fin["changes"])
    slot = client.get("/program").json()["days"][0]["exercises"][1]
    assert slot["exercise"]["id"] == item["exercise_id"]

    bad = client.put(f"/sessions/{s['id']}/plan/0", json={"exercise_id": "goblet-squat"})
    assert bad.status_code == 409
    assert (
        client.put(f"/sessions/{uuid.uuid4()}/plan/0", json={"exercise_id": "x"}).status_code == 404
    )


def test_login_required_when_password_set(client: TestClient, monkeypatch: Any) -> None:
    assert client.get("/profile").status_code == 200  # open without a password
    monkeypatch.setenv("OVERLOAD_PASSWORD", "correct horse")
    assert client.get("/health").status_code == 200
    assert client.get("/profile").status_code == 401
    assert client.get("/auth/status").json() == {
        "required": True,
        "signed_in": False,
        "configured": True,
    }
    assert client.post("/auth/login", json={"password": "nope"}).status_code == 401

    r = client.post("/auth/login", json={"password": "correct horse"})
    assert r.status_code == 200
    token = r.json()["token"]
    assert client.get("/profile").status_code == 200  # cookie
    assert client.get("/auth/status").json()["signed_in"] is True

    client.post("/auth/logout")
    client.cookies.clear()
    assert client.get("/profile").status_code == 401
    bearer = {"Authorization": f"Bearer {token}"}
    assert client.get("/profile", headers=bearer).status_code == 200
    assert client.get("/profile", headers={"Authorization": "Bearer 1.forged"}).status_code == 401

    monkeypatch.setenv("OVERLOAD_SECRET", "rotated")  # signs every device out
    assert client.get("/profile", headers=bearer).status_code == 401


def test_vercel_without_password_fails_closed(client: TestClient, monkeypatch: Any) -> None:
    monkeypatch.setenv("VERCEL", "1")
    assert client.get("/profile").status_code == 401
    assert client.post("/auth/login", json={"password": ""}).status_code == 503


def test_checks_reset_each_calendar_week(client: TestClient) -> None:
    from datetime import timedelta

    from overload_api.db import SessionLocal
    from overload_api.models import WorkoutSession

    prog = onboard(client, days_per_week=2)
    first = prog["days"][0]
    s = start(client, first["id"])
    log_plan(client, s, "mid", load=30)
    client.post(f"/sessions/{s['id']}/finish")
    days = client.get("/program").json()["days"]
    assert [d["done_this_week"] for d in days] == [True, False]
    assert client.get("/today").json()["day"]["id"] == days[1]["id"]

    # The same workout a week earlier no longer counts: the checks start over.
    with SessionLocal() as db:
        ws = db.get(WorkoutSession, s["id"])
        assert ws is not None and ws.finished_at is not None
        ws.started_at -= timedelta(days=8)
        ws.finished_at -= timedelta(days=8)
        db.commit()
        started = ws.started_at
    days = client.get("/program").json()["days"]
    assert not any(d["done_this_week"] for d in days)
    assert client.get("/today").json()["day"]["id"] == first["id"]

    # The history list filters by start time, for the calendar.
    q = {"since": (started - timedelta(hours=1)).isoformat()}
    assert [
        x["id"]
        for x in client.get(
            "/sessions", params={**q, "until": (started + timedelta(hours=1)).isoformat()}
        ).json()
    ] == [s["id"]]
    assert (
        client.get("/sessions", params={"since": (started + timedelta(hours=1)).isoformat()}).json()
        == []
    )
