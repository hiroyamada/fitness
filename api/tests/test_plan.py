"""Written plans: CSV import, editing service, non-adaptive weeks, and the MCP server."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from mcp import Client
from sqlalchemy.orm import Session

from overload_api.importers.plan_csv import (
    PlanCSVError,
    parse_load,
    parse_plan_csv,
    parse_range,
    parse_rest,
)
from overload_api.mcp_server import mcp
from overload_api.schemas import PlanExerciseIn, PlanIn, ProgramExercisePatch
from overload_api.services import plan as plans
from overload_api.services.program import NotFound, active_program
from tests.test_api import log_plan, onboard, start

NOTE = "Last: 95 \u00d7 8. Do this first."
CSV = f"""\
"Week: Mon Lower · Tue Upper A. Do Lower first.",,,,,,
"Progression: add the smallest jump at the top of the range.",,,,,,
,,,,,,
Day,Exercise,Sets,Reps,Start (kg),Rest,Notes
Mon \u2013 Lower,Leg Press (Plate-Loaded),4,6\u201310,95,3 min,"{NOTE}"
Mon \u2013 Lower,Hanging Leg Raise,3,8\u201312,BW,60 s,Optional.
Tue \u2013 Upper A,Barbell Bench Press,4,6\u201310,75,3 min,
Tue \u2013 Upper A,Dumbbell Incline Bench Press,3,8\u201312,≈26,2\u20133 min,Pick a weight for ~10.
Tue \u2013 Upper A,dumbbell-lateral-raise,3,10\u201315,16,60\u201390 s,
"""


def _spec() -> PlanIn:
    return parse_plan_csv(CSV, "Test plan")


# --- CSV parsing ---------------------------------------------------------------


def test_parse_cells() -> None:
    assert parse_range("6\u201310") == (6, 10)
    assert parse_range("12") == (12, 12)
    assert parse_load("≈26") == 26
    assert parse_load("BW") is None
    assert parse_load("21.25") == 21.25
    assert parse_rest("3 min") == 180
    assert parse_rest("2\u20133 min") == 150
    assert parse_rest("60\u201390 s") == 75
    assert parse_rest("") == 120


def test_parse_plan_csv_groups_days_and_keeps_notes() -> None:
    spec = _spec()
    assert [d.name for d in spec.days] == ["Lower", "Upper A"]
    assert spec.notes is not None and spec.notes.startswith("Week: Mon Lower")
    first = spec.days[0].exercises[0]
    assert (first.sets, first.rep_min, first.rep_max, first.load_kg, first.rest_sec) == (
        4,
        6,
        10,
        95,
        180,
    )
    assert first.notes == NOTE
    assert spec.days[1].exercises[1].load_kg == 26


def test_parse_plan_csv_ignores_byte_order_mark() -> None:
    spec = parse_plan_csv("\ufeff" + CSV, "Test plan")
    assert spec.notes is not None
    assert spec.notes.splitlines()[0] == "Week: Mon Lower \u00b7 Tue Upper A. Do Lower first."


def test_parse_plan_csv_needs_header() -> None:
    with pytest.raises(PlanCSVError):
        parse_plan_csv("just,some,text\n", "x")


# --- service -------------------------------------------------------------------


def test_replace_program_resolves_names_and_archives_old(db: Session, client: TestClient) -> None:
    onboard(client)
    old_id = active_program(db)
    assert old_id is not None
    p = plans.replace_program(db, _spec())
    assert p.name == "Test plan" and not p.adaptive_volume and p.id != old_id.id
    lower = p.days[0]
    assert lower.kind == "lower" and p.days[1].kind == "upper"
    assert [pe.exercise_id for pe in lower.exercises] == [
        "leg-press-plate-loaded",
        "hanging-leg-raise",
    ]
    assert lower.exercises[1].load_kg == 0  # bodyweight
    assert p.days[1].exercises[2].exercise_id == "dumbbell-lateral-raise"  # by id


def test_replace_program_with_unknown_exercise_changes_nothing(db: Session) -> None:
    spec = _spec()
    spec.days[0].exercises[0].exercise = "Underwater Basket Squat"
    with pytest.raises(NotFound):
        plans.replace_program(db, spec)
    assert active_program(db) is None


def test_edit_slots(db: Session) -> None:
    p = plans.replace_program(db, _spec())
    day = p.days[1]
    ids = [pe.id for pe in day.exercises]

    plans.move_exercise(db, ids[2], 0)
    added = plans.add_exercise(
        db, day.id, PlanExerciseIn(exercise="Face Pulls", sets=3, rep_min=12, rep_max=15), 1
    )
    db.expire_all()
    p2 = active_program(db)
    assert p2 is not None
    order = [pe.exercise_id for pe in p2.days[1].exercises]
    assert order == [
        "dumbbell-lateral-raise",
        "face-pulls",
        "barbell-bench-press",
        "dumbbell-incline-bench-press",
    ]
    assert [pe.order for pe in p2.days[1].exercises] == [0, 1, 2, 3]

    plans.update_exercise(db, added.id, ProgramExercisePatch(notes="Rear delts", load_kg=30))
    plans.remove_exercise(db, ids[0])
    db.expire_all()
    p3 = active_program(db)
    assert p3 is not None
    fp = next(pe for pe in p3.days[1].exercises if pe.exercise_id == "face-pulls")
    assert (fp.notes, fp.load_kg) == ("Rear delts", 30)
    assert len(p3.days[1].exercises) == 3

    with pytest.raises(plans.Invalid):
        lower = p3.days[0]
        plans.remove_exercise(db, lower.exercises[0].id)
        plans.remove_exercise(db, lower.exercises[0].id)


def test_export_round_trips(db: Session) -> None:
    p = plans.replace_program(db, _spec())
    again = plans.replace_program(db, plans.export_plan(p))
    assert [[pe.exercise_id for pe in d.exercises] for d in again.days] == [
        [pe.exercise_id for pe in d.exercises] for d in p.days
    ]


# --- written plans in the app ----------------------------------------------------


def test_written_plan_keeps_sets_and_never_deloads(db: Session, client: TestClient) -> None:
    onboard(client)
    plans.replace_program(db, _spec())
    prog = client.get("/program").json()
    assert prog["name"] == "Test plan" and prog["adaptive_volume"] is False
    assert prog["days"][0]["exercises"][0]["notes"] == NOTE

    for _week in range(6):  # past where a generated program would deload
        for _ in prog["days"]:
            today = client.get("/today").json()
            assert today["is_deload_week"] is False
            s = start(client, today["day"]["id"])
            log_plan(client, s, "mid")
            assert client.post(f"/sessions/{s['id']}/finish").status_code == 200

    after = client.get("/program").json()
    assert after["current_week"] == 7
    sets = [[e["sets"] for e in d["exercises"]] for d in after["days"]]
    assert sets == [[4, 3], [4, 3, 3]]


def test_session_plan_carries_notes(db: Session, client: TestClient) -> None:
    onboard(client)
    plans.replace_program(db, _spec())
    day = client.get("/today").json()["day"]
    s = start(client, day["id"])
    assert s["plan"][0]["notes"] == NOTE
    assert s["plan"][1]["notes"] == "Optional."


# --- MCP -------------------------------------------------------------------------


async def _call(c: Client, tool: str, args: dict[str, Any] | None = None) -> Any:
    r = await c.call_tool(tool, args or {})
    assert not r.is_error, r.content
    return r.structured_content


@pytest.mark.anyio
async def test_mcp_lists_tools_with_annotations() -> None:
    async with Client(mcp) as c:
        tools = {t.name: t for t in (await c.list_tools()).tools}
    assert {"get_plan", "replace_plan", "update_exercise", "recent_sessions"} <= set(tools)
    assert tools["get_plan"].annotations is not None
    assert tools["get_plan"].annotations.read_only_hint is True
    assert tools["replace_plan"].annotations is not None
    assert tools["replace_plan"].annotations.destructive_hint is True


@pytest.mark.anyio
async def test_mcp_edit_flow(db: Session) -> None:
    plans.replace_program(db, _spec())
    async with Client(mcp) as c:
        view = await _call(c, "get_plan")
        assert view["name"] == "Test plan" and view["next_day"] == "Lower"
        bench = view["days"][1]["exercises"][0]
        assert bench["name"] == "Barbell Bench Press" and bench["reps"] == "6-10"

        view = await _call(c, "update_exercise", {"slot_id": bench["slot_id"], "sets": 5})
        assert view["days"][1]["exercises"][0]["sets"] == 5

        found = await _call(c, "search_exercises", {"query": "face pull"})
        fid = found["result"][0]["exercise_id"]
        view = await _call(
            c,
            "add_exercise",
            {
                "day_id": view["days"][1]["day_id"],
                "exercise": fid,
                "sets": 3,
                "rep_min": 12,
                "rep_max": 15,
            },
        )
        assert view["days"][1]["exercises"][-1]["exercise_id"] == "face-pulls"

        bad = await c.call_tool("update_exercise", {"slot_id": 99999, "sets": 3})
        assert bad.is_error
        assert "not in the active plan" in str(bad.content)

        bad = await c.call_tool("update_exercise", {"slot_id": bench["slot_id"], "sets": 50})
        assert bad.is_error


@pytest.mark.anyio
async def test_mcp_replace_plan_and_history(db: Session, client: TestClient) -> None:
    onboard(client)
    plan = {
        "name": "Two day",
        "days": [
            {
                "name": "A",
                "exercises": [
                    {
                        "exercise": "barbell-back-squat",
                        "sets": 3,
                        "rep_min": 5,
                        "rep_max": 8,
                        "load_kg": 80,
                    }
                ],
            },
            {
                "name": "B",
                "exercises": [
                    {"exercise": "Barbell Bench Press", "sets": 3, "rep_min": 6, "rep_max": 10}
                ],
            },
        ],
    }
    async with Client(mcp) as c:
        view = await _call(c, "replace_plan", {"plan": plan})
        assert [d["name"] for d in view["days"]] == ["A", "B"] and view["written_plan"]

        day_a = client.get("/today").json()["day"]
        s = start(client, day_a["id"])
        log_plan(client, s, "top")
        client.post(f"/sessions/{s['id']}/finish")

        recent = await _call(c, "recent_sessions", {"limit": 5})
        assert recent["result"][0]["name"] == "A"
        assert "80x8" in recent["result"][0]["exercises"]["Barbell Back Squat"]
        hist = await _call(c, "exercise_history", {"exercise": "barbell-back-squat"})
        assert hist["sessions"] and hist["sessions"][0]["sets"].startswith("80x8")
        summary = await _call(c, "training_summary")
        assert summary["overview"]["sessions_total"] == 1


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
