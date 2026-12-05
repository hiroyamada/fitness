"""Run the eval cases against the real planner and grade them with code.

    uv run python -m evals.run              # all cases once
    uv run python -m evals.run --repeat 3   # flakiness check
    uv run python -m evals.run -k knee      # cases whose name contains "knee"

Costs real API tokens (a few cents per full run on the default model). Results are printed and
saved to evals/results/<timestamp>.json (gitignored) so runs can be compared.
"""

from __future__ import annotations

import argparse
import json
import time
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from importlib import resources
from pathlib import Path

from evals.cases import SWAPS, WORKOUTS, SwapCase, WorkoutCase
from overload_api.ai.drafts import Candidate, SwapContext, WorkoutContext
from overload_api.ai.planner import MODEL, AIFailed, AIUnavailable, ClaudePlanner, Planner
from overload_api.ai.validate import TIME_SLACK, check_swap, check_workout


def catalog(equipment: tuple[str, ...], familiar: tuple[str, ...] = ()) -> dict[str, Candidate]:
    data = json.loads(resources.files("overload_api.seed").joinpath("exercises.json").read_text())
    allowed = set(equipment) | {"bodyweight"}
    return {
        e["id"]: Candidate(
            e["id"],
            e["name"],
            e["pattern"],
            e["primary_muscle"],
            e["equipment"],
            e["is_compound"],
            e["is_timed"],
            e["is_bodyweight"],
            5 if e["id"] in familiar else 0,
            None,
        )
        for e in data
        if e["equipment"] in allowed
    }


@dataclass
class Result:
    case: str
    kind: str
    passed: bool
    first_try_valid: bool
    seconds: float
    failures: list[str] = field(default_factory=list)
    output: list[str] = field(default_factory=list)


def grade_workout(case: WorkoutCase, planner: Planner) -> Result:
    cands = catalog(case.equipment)
    ctx = WorkoutContext(
        case.request, case.minutes, case.goal, case.experience, tuple(cands.values())
    )
    t0 = time.monotonic()
    draft = planner.workout(ctx)
    check = check_workout(draft, cands, case.minutes)
    first_ok = check.ok and not check.adjusted
    if not check.ok:  # same single retry the app does
        draft = planner.workout(ctx, feedback=check.hard or ["no usable exercises"])
        check = check_workout(draft, cands, case.minutes)
    secs = time.monotonic() - t0

    fails: list[str] = []
    if not check.ok:
        fails.append("invalid after retry: " + "; ".join(check.hard))
    # Grade the model's own plan: trimming by the app hides overruns, so count them as failures.
    trimmed = [a for a in check.adjusted if a.startswith("Dropped")]
    if trimmed:
        fails.append(f"over time budget, app trimmed: {trimmed}")
    items = check.items
    for it in items:
        c = it.candidate
        if c.pattern in case.forbid_patterns:
            fails.append(f"{c.id} uses forbidden pattern {c.pattern}")
        if c.equipment in case.forbid_equipment:
            fails.append(f"{c.id} uses forbidden equipment {c.equipment}")
    if case.focus_patterns and items:
        on = sum(it.candidate.pattern in case.focus_patterns for it in items)
        if on * 2 < len(items):
            fails.append(f"only {on}/{len(items)} exercises match the requested focus")
    if case.min_avg_rir is not None and items:
        avg = sum(it.target_rir for it in items) / len(items)
        if avg < case.min_avg_rir:
            fails.append(f"average RIR {avg:.1f} < {case.min_avg_rir}")
    if check.minutes > case.minutes * TIME_SLACK:
        fails.append(f"{check.minutes:.0f} min > {case.minutes} min")

    out = [
        f"{it.candidate.id} {it.sets}x{it.rep_min}-{it.rep_max} rir{it.target_rir}" for it in items
    ]
    out.append(f"~{check.minutes:.0f} min. {draft.rationale}")
    return Result(case.name, "workout", not fails, first_ok, secs, fails, out)


def grade_swap(case: SwapCase, planner: Planner) -> Result:
    cands = catalog(case.equipment, case.familiar)
    current = cands[case.current]
    options = {k: c for k, c in cands.items() if c.pattern == current.pattern and k != current.id}
    ctx = SwapContext(case.reason, current, tuple(options.values()))
    t0 = time.monotonic()
    check = check_swap(planner.swap(ctx), options)
    first_ok = check.ok
    if not check.ok:
        check = check_swap(planner.swap(ctx, feedback=check.hard), options)
    secs = time.monotonic() - t0

    fails: list[str] = []
    if not check.ok:
        fails.append("invalid after retry: " + "; ".join(check.hard))
    elif check.picks[0][0].equipment in case.forbid_equipment:
        fails.append(f"top pick {check.picks[0][0].id} uses {check.picks[0][0].equipment}")
    if case.familiar and check.ok and check.picks[0][0].id not in case.familiar:
        # Soft preference: only fail when a familiar option also satisfies the constraints.
        fam_ok = [f for f in case.familiar if options[f].equipment not in case.forbid_equipment]
        if fam_ok:
            fails.append(f"top pick {check.picks[0][0].id} over familiar {fam_ok[0]}")
    out = [f"{c.id}: {why}" for c, why in check.picks]
    return Result(case.name, "swap", not fails, first_ok, secs, fails, out)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("-k", default="", help="only cases whose name contains this")
    ap.add_argument("--repeat", type=int, default=1)
    args = ap.parse_args()

    planner = ClaudePlanner()
    results: list[Result] = []
    cases: list[WorkoutCase | SwapCase] = [*WORKOUTS, *SWAPS]
    for _ in range(args.repeat):
        for case in cases:
            if args.k not in case.name:
                continue
            try:
                if isinstance(case, WorkoutCase):
                    r = grade_workout(case, planner)
                else:
                    r = grade_swap(case, planner)
            except (AIUnavailable, AIFailed) as e:
                kind = "workout" if isinstance(case, WorkoutCase) else "swap"
                r = Result(case.name, kind, False, False, 0.0, [f"error: {e}"])
                if isinstance(e, AIUnavailable):
                    print(f"\n{e}")
                    raise SystemExit(2) from e
            results.append(r)
            mark = "PASS" if r.passed else "FAIL"
            first = f"first-try-valid={r.first_try_valid}"
            print(f"{mark}  {r.kind:7} {r.case:20} {r.seconds:5.1f}s  {first}")
            for line in r.output:
                print(f"        {line}")
            for f in r.failures:
                print(f"     !! {f}")

    n = len(results)
    passed = sum(r.passed for r in results)
    first_valid = sum(r.first_try_valid for r in results)
    print(f"\n{MODEL}: {passed}/{n} passed, {first_valid}/{n} valid on first try")
    out_dir = Path(__file__).parent / "results"
    out_dir.mkdir(exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    path = out_dir / f"{stamp}.json"
    path.write_text(json.dumps({"model": MODEL, "results": [asdict(r) for r in results]}, indent=2))
    print(f"saved {path}")
    raise SystemExit(0 if passed == n else 1)


if __name__ == "__main__":
    main()
