from hypothesis import given
from hypothesis import strategies as st

from overload_api.engine import Decision, ExerciseTarget, LoggedSet, SetType, progress
from overload_api.engine.progression import round_to_increment

T = ExerciseTarget(load_kg=60, rep_min=8, rep_max=12, target_rir=2, sets=3)


def sets(*reps: int, rir: int | None = 2, load: float = 60) -> list[LoggedSet]:
    return [LoggedSet(load, r, rir) for r in reps]


def test_all_sets_at_top_increases_load() -> None:
    p = progress(T, sets(12, 12, 12))
    assert p.decision is Decision.INCREASE_LOAD
    assert p.next.load_kg == 62.5
    assert "+2.5 kg" in p.reason


def test_top_of_range_but_sandbagged_does_not_increase() -> None:
    p = progress(T, sets(12, 12, 12, rir=5))
    assert p.decision is Decision.CHASE_REPS


def test_fewer_sets_than_planned_does_not_increase() -> None:
    assert progress(T, sets(12, 12)).decision is Decision.CHASE_REPS


def test_in_range_chases_reps() -> None:
    p = progress(T, sets(12, 10, 9))
    assert p.decision is Decision.CHASE_REPS
    assert p.next.load_kg == 60


def test_single_miss_holds_and_counts() -> None:
    p = progress(T, sets(9, 8, 6))
    assert p.decision is Decision.HOLD
    assert p.next.consecutive_misses == 1
    assert p.next.load_kg == 60


def test_second_miss_backs_off_to_loadable_weight() -> None:
    t = ExerciseTarget(60, 8, 12, 2, 3, 2.5, consecutive_misses=1)
    p = progress(t, sets(7, 6, 6))
    assert p.decision is Decision.DELOAD
    assert p.next.load_kg == 52.5  # 54 rounded down to 2.5 kg steps
    assert p.next.consecutive_misses == 0


def test_warmups_are_ignored() -> None:
    logged = [LoggedSet(20, 5, None, SetType.WARMUP), *sets(12, 12, 12)]
    assert progress(T, logged).decision is Decision.INCREASE_LOAD


def test_no_working_sets_holds_plan() -> None:
    p = progress(T, [])
    assert p.decision is Decision.HOLD
    assert p.next == T


def test_bodyweight_progresses_rep_range() -> None:
    t = ExerciseTarget(0, 8, 12, 2, 3, rep_step=2)
    p = progress(t, sets(12, 13, 12, load=0))
    assert p.decision is Decision.INCREASE_REPS
    assert (p.next.rep_min, p.next.rep_max, p.next.load_kg) == (10, 14, 0)


def test_weighted_bodyweight_still_adds_load() -> None:
    t = ExerciseTarget(10, 8, 12, 2, 3, rep_step=2)
    assert progress(t, sets(12, 12, 12, load=10)).decision is Decision.INCREASE_LOAD


def test_round_to_increment() -> None:
    assert round_to_increment(54, 2.5) == 52.5
    assert round_to_increment(55, 2.5) == 55
    assert round_to_increment(101, 5) == 100


@given(
    reps=st.lists(st.integers(0, 30), min_size=1, max_size=6),
    rir=st.one_of(st.none(), st.integers(0, 6)),
    misses=st.integers(0, 3),
)
def test_properties(reps: list[int], rir: int | None, misses: int) -> None:
    t = ExerciseTarget(80, 6, 10, 2, 3, 5, consecutive_misses=misses)
    p = progress(t, sets(*reps, rir=rir, load=80))
    # Load only ever moves by one increment up, or down to a loadable value below.
    if p.decision is Decision.INCREASE_LOAD:
        assert p.next.load_kg == 85
    elif p.decision is Decision.DELOAD:
        assert p.next.load_kg < 80 and p.next.load_kg % 5 == 0
    else:
        assert p.next.load_kg == 80
    # Rep range and plan shape never change.
    assert (p.next.rep_min, p.next.rep_max, p.next.sets) == (6, 10, 3)
    assert p.reason
