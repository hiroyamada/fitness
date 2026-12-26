import pytest
from hypothesis import given
from hypothesis import strategies as st

from overload_api.engine import LoggedSet, SetType, best_e1rm, e1rm
from overload_api.engine.volume import MAX_WEEKLY_SETS, MuscleWeek, Trend, next_week

# --- e1RM -------------------------------------------------------------------


def test_e1rm_single_to_failure_is_the_load() -> None:
    assert e1rm(100, 1, 0) == 100


def test_e1rm_epley() -> None:
    assert e1rm(100, 10) == pytest.approx(133.33, abs=0.01)


def test_e1rm_counts_rir_as_reps() -> None:
    assert e1rm(100, 8, 2) == e1rm(100, 10)


def test_best_e1rm_ignores_warmups() -> None:
    logged = [LoggedSet(200, 5, set_type=SetType.WARMUP), LoggedSet(100, 5)]
    assert best_e1rm(logged) == e1rm(100, 5)
    assert best_e1rm([]) == 0


@given(st.floats(1, 300), st.integers(1, 20))
def test_e1rm_monotonic_in_reps(load: float, reps: int) -> None:
    assert e1rm(load, reps + 1) >= e1rm(load, reps) >= load


# --- volume -----------------------------------------------------------------


def test_volume_bumps_when_recovering() -> None:
    assert next_week(MuscleWeek(10, Trend.IMPROVED)).next_sets == 12
    assert next_week(MuscleWeek(10, Trend.HELD)).next_sets == 11


def test_two_drops_trigger_deload() -> None:
    first = next_week(MuscleWeek(12, Trend.DROPPED))
    assert not first.deload and first.drops_in_a_row == 1
    second = next_week(MuscleWeek(12, Trend.DROPPED, drops_in_a_row=1))
    assert second.deload and second.next_sets == 6


def test_planned_deload_and_ceiling() -> None:
    assert next_week(MuscleWeek(16, Trend.IMPROVED), is_deload_week=True).next_sets == 8
    assert next_week(MuscleWeek(MAX_WEEKLY_SETS, Trend.IMPROVED)).next_sets == MAX_WEEKLY_SETS
