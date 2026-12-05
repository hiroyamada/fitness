"""AI features with a fake planner (no network), plus the Claude planner against a stub client."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import anthropic
import pytest
from fastapi.testclient import TestClient

from overload_api.ai.drafts import (
    Candidate,
    DraftExercise,
    SwapContext,
    SwapDraft,
    SwapPick,
    WorkoutContext,
    WorkoutDraft,
)
from overload_api.ai.planner import AIFailed, AIUnavailable, ClaudePlanner
from overload_api.ai.validate import check_swap, check_workout
from overload_api.main import app
from overload_api.routers.api import get_planner
from tests.test_api import log_plan, onboard, start


def ex(eid: str, sets: int = 3, lo: int = 8, hi: int = 12, rest: int = 90, rir: int = 2):  # type: ignore[no-untyped-def]
    return DraftExercise(
        exercise_id=eid, sets=sets, rep_min=lo, rep_max=hi, rest_sec=rest, target_rir=rir
    )


def workout(*items: DraftExercise, name: str = "Test day") -> WorkoutDraft:
    return WorkoutDraft(name=name, rationale="Because.", exercises=list(items))


@dataclass
class FakePlanner:
    """Returns queued drafts in order and records what it was asked."""

    workouts: list[WorkoutDraft | Exception] = field(default_factory=list)
    swaps: list[SwapDraft | Exception] = field(default_factory=list)
    workout_calls: list[tuple[WorkoutContext, list[str] | None]] = field(default_factory=list)
    swap_calls: list[tuple[SwapContext, list[str] | None]] = field(default_factory=list)

    def workout(self, ctx: WorkoutContext, feedback: list[str] | None = None) -> WorkoutDraft:
        self.workout_calls.append((ctx, feedback))
        nxt = self.workouts.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt

    def swap(self, ctx: SwapContext, feedback: list[str] | None = None) -> SwapDraft:
        self.swap_calls.append((ctx, feedback))
        nxt = self.swaps.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt


@pytest.fixture
def fake() -> Iterator[FakePlanner]:
    f = FakePlanner()
    app.dependency_overrides[get_planner] = lambda: f
    yield f
    app.dependency_overrides.pop(get_planner, None)


def cand(eid: str, timed: bool = False) -> Candidate:
    return Candidate(eid, eid.title(), "h_push", "chest", "barbell", True, timed, False, 0, None)


# --- validate (pure) ----------------------------------------------------------------


def test_check_rejects_unknown_and_duplicate_ids() -> None:
    cands = {"a": cand("a")}
    c = check_workout(workout(ex("a"), ex("a"), ex("nope")), cands, 60)
    assert [i.candidate.id for i in c.items] == ["a"]
    assert len(c.hard) == 2
    assert not c.ok


def test_check_clamps_out_of_range_targets_and_reports_it() -> None:
    cands = {"a": cand("a"), "t": cand("t", timed=True)}
    c = check_workout(
        workout(ex("a", sets=20, lo=12, hi=3, rest=5, rir=9), ex("t", lo=5, hi=500)), cands, 90
    )
    a, t = c.items
    assert (a.sets, a.rep_min, a.rep_max, a.rest_sec, a.target_rir) == (6, 3, 12, 30, 4)
    assert (t.rep_min, t.rep_max) == (10, 120)  # timed bounds are seconds
    assert c.ok and len(c.adjusted) == 2


def test_check_trims_from_the_end_to_fit_time() -> None:
    cands = {k: cand(k) for k in "abcdef"}
    draft = workout(*(ex(k, sets=4, rest=180) for k in "abcdef"))  # ~16.5 min each
    c = check_workout(draft, cands, 40)
    assert [i.candidate.id for i in c.items] == ["a", "b"]
    assert c.minutes <= 40 * 1.1
    assert any("Dropped F" in a for a in c.adjusted)


def test_check_empty_draft_is_hard_failure() -> None:
    assert not check_workout(workout(), {"a": cand("a")}, 60).ok


def test_check_swap_filters_unknown_and_caps_at_three() -> None:
    cands = {k: cand(k) for k in "abcd"}
    picks = [SwapPick(exercise_id=k, reason="r") for k in ["x", "a", "a", "b", "c", "d"]]
    c = check_swap(SwapDraft(picks=picks), cands)
    assert [p.id for p, _ in c.picks] == ["a", "b", "c"]
    assert c.hard == ["'x' is not in the candidate list"]


# --- /ai/workout ------------------------------------------------------------------


def test_workout_needs_profile(client: TestClient, fake: FakePlanner) -> None:
    r = client.post("/ai/workout", json={"prompt": "legs"})
    assert r.status_code == 409
    assert fake.workout_calls == []


def test_workout_proposal_uses_history_loads_and_only_allowed_equipment(
    client: TestClient, fake: FakePlanner
) -> None:
    prog = onboard(client, equipment=["dumbbell", "machine"])
    # Log one program day so some exercises have a known load.
    s = start(client, prog["days"][0]["id"])
    log_plan(client, s, load=40)
    assert client.post(f"/sessions/{s['id']}/finish").status_code == 200
    known = s["plan"][0]["exercise_id"]

    fake.workouts = [workout(ex(known), ex("push-up", rest=60), name="Quick upper")]
    r = client.post("/ai/workout", json={"prompt": "quick upper body", "minutes": 30})
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["name"] == "Quick upper" and p["adjustments"] == []
    loads = {i["exercise_id"]: i["load_kg"] for i in p["items"]}
    assert loads[known] is not None and loads[known] >= 40  # program target after progression
    assert loads["push-up"] == 0  # bodyweight
    assert p["items"][0]["familiar"] is True

    ctx, feedback = fake.workout_calls[0]
    assert feedback is None and ctx.minutes == 30 and ctx.request == "quick upper body"
    equipment = {c.equipment for c in ctx.candidates}
    assert equipment <= {"dumbbell", "machine", "bodyweight"}  # code filtered, not the model
    assert any(c.id == known and c.recent_sessions == 1 for c in ctx.candidates)


def test_workout_retries_once_with_the_issues(client: TestClient, fake: FakePlanner) -> None:
    onboard(client)
    fake.workouts = [workout(ex("made-up-lift")), workout(ex("barbell-bench-press"))]
    r = client.post("/ai/workout", json={"prompt": "chest"})
    assert r.status_code == 200, r.text
    assert [c[1] for c in fake.workout_calls] == [
        None,
        ["'made-up-lift' is not in the candidate list"],
    ]


def test_workout_rejects_equipment_the_lifter_lacks(client: TestClient, fake: FakePlanner) -> None:
    onboard(client, equipment=["dumbbell"])
    fake.workouts = [workout(ex("barbell-bench-press")), workout(ex("barbell-bench-press"))]
    r = client.post("/ai/workout", json={"prompt": "bench"})
    assert r.status_code == 502
    assert "not in the candidate list" in r.json()["detail"]


def test_workout_unavailable_maps_to_503(client: TestClient, fake: FakePlanner) -> None:
    onboard(client)
    fake.workouts = [AIUnavailable("not connected")]
    r = client.post("/ai/workout", json={"prompt": "x"})
    assert r.status_code == 503 and r.json()["detail"] == "not connected"


def test_proposal_starts_as_custom_session_and_finishes_without_touching_program(
    client: TestClient, fake: FakePlanner
) -> None:
    prog = onboard(client)
    fake.workouts = [workout(ex("goblet-squat"), ex("planks", lo=30, hi=45, rest=60))]
    p = client.post("/ai/workout", json={"prompt": "legs"}).json()

    sid = str(uuid.uuid4())
    body = {"id": sid, "name": p["name"], "items": p["items"]}  # extra fields are ignored
    r = client.post("/sessions/custom", json=body)
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["program_day_id"] is None and [i["exercise_id"] for i in s["plan"]] == [
        "goblet-squat",
        "planks",
    ]
    assert client.post("/sessions/custom", json=body).json()["id"] == sid  # idempotent

    log_plan(client, s, load=20)
    fin = client.post(f"/sessions/{sid}/finish").json()
    assert fin["changes"] == [] and fin["totals"]["sets"] == 6
    assert client.get("/program").json() == prog  # program untouched


def test_custom_session_unknown_exercise_is_404(client: TestClient) -> None:
    item = {
        "exercise_id": "nope",
        "sets": 3,
        "rep_min": 8,
        "rep_max": 12,
        "rest_sec": 90,
        "target_rir": 2,
    }
    r = client.post("/sessions/custom", json={"name": "x", "items": [item]})
    assert r.status_code == 404


# --- swap suggestions -----------------------------------------------------------------


def test_swap_offers_same_pattern_with_equipment_and_reasons(
    client: TestClient, fake: FakePlanner
) -> None:
    prog = onboard(client)
    slot = prog["days"][0]["exercises"][0]
    pattern = slot["exercise"]["pattern"]
    in_day = {e["exercise"]["id"] for e in prog["days"][0]["exercises"]}

    def picks(ctx: SwapContext) -> SwapDraft:
        return SwapDraft(
            picks=[SwapPick(exercise_id=c.id, reason="easier") for c in ctx.candidates][:2]
        )

    class Ranker(FakePlanner):
        def swap(self, ctx: SwapContext, feedback: list[str] | None = None) -> SwapDraft:
            self.swap_calls.append((ctx, feedback))
            return picks(ctx)

    ranker = Ranker()
    app.dependency_overrides[get_planner] = lambda: ranker
    r = client.post(
        f"/program/exercises/{slot['id']}/swap-suggestions", json={"reason": "elbow hurts"}
    )
    assert r.status_code == 200, r.text
    sugg = r.json()["suggestions"]
    assert 1 <= len(sugg) <= 2 and all(s["reason"] == "easier" for s in sugg)

    ctx, _ = ranker.swap_calls[0]
    assert ctx.reason == "elbow hurts" and ctx.current.id == slot["exercise"]["id"]
    assert all(c.pattern == pattern and c.id not in in_day for c in ctx.candidates)


def test_swap_with_no_alternatives_skips_the_model(client: TestClient, fake: FakePlanner) -> None:
    prog = onboard(client, equipment=[])  # bodyweight only: push-up is the only h_push
    slot = next(e for d in prog["days"] for e in d["exercises"] if e["exercise"]["id"] == "push-up")
    r = client.post(f"/program/exercises/{slot['id']}/swap-suggestions", json={})
    assert r.status_code == 200, r.text
    assert r.json() == {"suggestions": []}
    assert fake.swap_calls == []


def test_swap_unknown_slot_is_404(client: TestClient, fake: FakePlanner) -> None:
    onboard(client)
    assert client.post("/program/exercises/9999/swap-suggestions", json={}).status_code == 404


def test_ai_status(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    assert client.get("/ai/status").json()["configured"] is True
    monkeypatch.setenv("OVERLOAD_AI", "off")
    assert client.get("/ai/status").json()["configured"] is False


# --- ClaudePlanner against a stub client (request shape, error mapping) ----------------


class StubMessages:
    def __init__(self, result: Any) -> None:
        self.result = result
        self.kwargs: dict[str, Any] = {}

    def parse(self, **kwargs: Any) -> Any:
        self.kwargs = kwargs
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def stub_client(result: Any) -> tuple[Any, StubMessages]:
    msgs = StubMessages(result)
    return SimpleNamespace(beta=SimpleNamespace(messages=msgs)), msgs


CTX = WorkoutContext("legs, knees sore", 45, "hypertrophy", "intermediate", (cand("goblet-squat"),))


def test_claude_planner_request_shape() -> None:
    draft = workout(ex("goblet-squat"))
    client, msgs = stub_client(SimpleNamespace(stop_reason="end_turn", parsed_output=draft))
    out = ClaudePlanner(client=client).workout(CTX, feedback=["'x' is not in the candidate list"])
    assert out == draft
    kw = msgs.kwargs
    assert kw["model"] == "claude-opus-5-5"
    assert kw["output_format"] is WorkoutDraft
    assert kw["output_config"] == {"effort": "medium"}
    assert kw["fallbacks"] == "default" and kw["betas"] == ["server-side-fallback-2026-07-01"]
    prompt = kw["messages"][0]["content"]
    assert "goblet-squat" in prompt and "knees sore" in prompt and "45 minutes" in prompt
    assert "rejected" in prompt and "'x' is not in the candidate list" in prompt


@pytest.mark.parametrize(
    ("result", "error"),
    [
        (SimpleNamespace(stop_reason="refusal", parsed_output=None), AIFailed),
        (SimpleNamespace(stop_reason="max_tokens", parsed_output=None), AIFailed),
        (SimpleNamespace(stop_reason="end_turn", parsed_output=None), AIFailed),
        (anthropic.APIConnectionError(request=None), AIUnavailable),  # type: ignore[arg-type]
        (TypeError('"Could not resolve authentication method."'), AIUnavailable),
    ],
)
def test_claude_planner_failures(result: Any, error: type[Exception]) -> None:
    client, _ = stub_client(result)
    with pytest.raises(error):
        ClaudePlanner(client=client).workout(CTX)
