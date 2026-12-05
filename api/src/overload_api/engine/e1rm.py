"""Estimated one-rep max."""

from __future__ import annotations

from overload_api.engine.models import LoggedSet, SetType


def e1rm(load_kg: float, reps: int, rir: int | None = None) -> float:
    """Epley estimate, counting reps-in-reserve as reps you could have done.

    A single rep with nothing left in the tank is the load itself.
    """
    if load_kg < 0 or reps < 0:
        raise ValueError("load and reps must be non-negative")
    if reps == 0:
        return 0.0
    effective_reps = reps + (rir or 0)
    if effective_reps == 1:
        return load_kg
    return load_kg * (1 + effective_reps / 30)


def best_e1rm(sets: list[LoggedSet]) -> float:
    """Best estimate across a session's working sets (0 if none)."""
    return max(
        (e1rm(s.load_kg, s.reps, s.rir) for s in sets if s.set_type is SetType.WORKING),
        default=0.0,
    )
