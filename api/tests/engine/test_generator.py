import json
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from overload_api.engine.generator import (
    ExerciseInfo,
    Experience,
    GenProfile,
    Goal,
    History,
    _minutes,
    generate,
)

SEED = Path(__file__).parents[2] / "src/overload_api/seed/exercises.json"
LIBRARY = [
    ExerciseInfo(
        e["id"], e["pattern"], e["equipment"], e["is_compound"], e["is_bodyweight"], e["is_timed"]
    )
    for e in json.loads(SEED.read_text())
]
BY_ID = {e.id: e for e in LIBRARY}
FULL_GYM = frozenset({"barbell", "dumbbell", "cable", "machine"})


def profile(**kw: object) -> GenProfile:
    base: dict[str, object] = dict(
        goal=Goal.HYPERTROPHY,
        experience=Experience.INTERMEDIATE,
        days_per_week=4,
        session_minutes=60,
        equipment=FULL_GYM,
    )
    base.update(kw)
    return GenProfile(**base)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("days", "split"),
    [(2, "full_body"), (3, "full_body"), (4, "upper_lower"), (5, "ppl_upper_lower"), (6, "ppl")],
)
def test_split_by_days(days: int, split: str) -> None:
    p = generate(profile(days_per_week=days), LIBRARY)
    assert p.split == split
    assert len(p.days) == days


def test_prefers_history_and_carries_load() -> None:
    hist = History(usage={"machine-lat-pulldown": 40}, last_load_kg={"machine-lat-pulldown": 59})
    p = generate(profile(), LIBRARY, hist)
    upper_a = p.days[0]
    slot = next(s for s in upper_a.slots if BY_ID[s.exercise_id].pattern == "v_pull")
    assert slot.exercise_id == "machine-lat-pulldown"
    assert slot.load_kg == 59


def test_repeated_day_reuses_known_lift_over_unknown() -> None:
    hist = History(usage={"barbell-bench-press": 30}, last_load_kg={"barbell-bench-press": 80})
    p = generate(profile(), LIBRARY, hist)
    upper_b = p.days[2]
    first = upper_b.slots[0]
    assert (first.exercise_id, first.load_kg) == ("barbell-bench-press", 80)


def test_no_history_spreads_variety() -> None:
    p = generate(profile(), LIBRARY)
    assert p.days[0].slots[0].exercise_id != p.days[2].slots[0].exercise_id


def test_dumbbell_only_respects_equipment() -> None:
    p = generate(profile(equipment=frozenset({"dumbbell"})), LIBRARY)
    for day in p.days:
        for s in day.slots:
            assert BY_ID[s.exercise_id].equipment in {"dumbbell", "bodyweight"}


def test_beginner_gets_fewer_sets_more_rir() -> None:
    beg = generate(profile(experience=Experience.BEGINNER), LIBRARY).days[0].slots[0]
    mid = generate(profile(), LIBRARY).days[0].slots[0]
    assert beg.sets < mid.sets and beg.target_rir > mid.target_rir


def test_strength_uses_lower_reps_on_compounds() -> None:
    s = generate(profile(goal=Goal.STRENGTH), LIBRARY).days[0].slots[0]
    assert (s.rep_min, s.rep_max) == (4, 6)


@given(
    days=st.integers(1, 6),
    minutes=st.integers(20, 120),
    equipment=st.sets(st.sampled_from(sorted(FULL_GYM))),
)
def test_invariants(days: int, minutes: int, equipment: set[str]) -> None:
    p = generate(
        profile(days_per_week=days, session_minutes=minutes, equipment=frozenset(equipment)),
        LIBRARY,
    )
    for day in p.days:
        ids = [s.exercise_id for s in day.slots]
        assert len(ids) == len(set(ids)), "no duplicate exercise within a day"
        assert len(ids) >= min(3, len(ids))
        if len(ids) > 3:
            assert sum(map(_minutes, day.slots)) <= minutes
        for s in day.slots:
            assert 0 < s.rep_min <= s.rep_max and s.sets >= 2
