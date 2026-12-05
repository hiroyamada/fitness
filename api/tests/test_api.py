from fastapi.testclient import TestClient

from overload_api.main import app

client = TestClient(app)


def test_health() -> None:
    assert client.get("/health").json() == {"status": "ok"}


def test_engine_progress_endpoint() -> None:
    body = {
        "target": {"load_kg": 60, "rep_min": 8, "rep_max": 12, "target_rir": 2, "sets": 3},
        "sets": [{"load_kg": 60, "reps": 12, "rir": 2}] * 3,
    }
    r = client.post("/engine/progress", json=body)
    assert r.status_code == 200
    data = r.json()
    assert data["decision"] == "increase_load"
    assert data["next"]["load_kg"] == 62.5


def test_engine_progress_validates() -> None:
    body = {"target": {"load_kg": -1, "rep_min": 8, "rep_max": 12, "target_rir": 2, "sets": 3}}
    assert client.post("/engine/progress", json=body).status_code == 422
