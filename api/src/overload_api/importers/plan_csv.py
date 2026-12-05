"""Import a written training plan from a CSV (e.g. a Google Sheet export).

Expected shape: optional free-text lines first (they become the plan's notes), then a header
row with Day, Exercise, Sets, Reps and optionally Start (kg), Rest, RIR, Notes. Rows are grouped
into days in the order the days first appear. Days can be labelled "Mon – Lower"; the part
after the dash becomes the day's name.

    overload-import-plan plan.csv --name "3 Upper 1 Lower" [--dry-run]
"""

from __future__ import annotations

import argparse
import csv
import io
import re
import sys
from pathlib import Path

from overload_api.db import SessionLocal
from overload_api.schemas import PlanDayIn, PlanExerciseIn, PlanIn
from overload_api.services.catalog import seed_exercises
from overload_api.services.plan import replace_program, resolve_exercise
from overload_api.services.program import NotFound

DASHES = r"[–—-]"
COLUMNS = {
    "day": "day",
    "exercise": "exercise",
    "sets": "sets",
    "reps": "reps",
    "start": "load",
    "load": "load",
    "weight": "load",
    "rest": "rest",
    "rir": "rir",
    "notes": "notes",
}


class PlanCSVError(ValueError):
    pass


def _numbers(s: str) -> list[float]:
    return [float(n) for n in re.findall(r"\d+(?:\.\d+)?", s)]


def parse_range(s: str) -> tuple[int, int]:
    nums = _numbers(s)
    if not nums:
        raise PlanCSVError(f"can't read a rep range from '{s}'")
    return int(min(nums)), int(max(nums))


def parse_load(s: str) -> float | None:
    """'95' -> 95, '≈26' -> 26, 'BW' or '' -> None (bodyweight or calibrate)."""
    nums = _numbers(s)
    return nums[0] if nums else None


def parse_rest(s: str, default: int = 120) -> int:
    """'3 min' -> 180, '2–3 min' -> 150, '60–90 s' -> 75, '90' -> 90 (seconds)."""
    nums = _numbers(s)
    if not nums:
        return default
    secs = sum(nums) / len(nums) * (60 if "min" in s.lower() else 1)
    return int(round(secs / 15) * 15)


def split_day(label: str) -> str:
    parts = re.split(rf"\s+{DASHES}\s+", label.strip(), maxsplit=1)
    return parts[-1].strip()


def parse_plan_csv(text: str, name: str) -> PlanIn:
    # Spreadsheet exports often start with a byte-order mark, which hides the first quote.
    rows = list(csv.reader(io.StringIO(text.removeprefix("\ufeff"))))
    header_at = next(
        (
            i
            for i, r in enumerate(rows)
            if [c.strip().lower() for c in r[:2]] == ["day", "exercise"]
        ),
        None,
    )
    if header_at is None:
        raise PlanCSVError("no header row starting with Day, Exercise")
    notes = [r[0].strip() for r in rows[:header_at] if r and r[0].strip()]
    cols: dict[str, int] = {}
    for i, h in enumerate(rows[header_at]):
        key = h.strip().lower().split(" ")[0]
        if key in COLUMNS:
            cols.setdefault(COLUMNS[key], i)
    for needed in ("day", "exercise", "sets", "reps"):
        if needed not in cols:
            raise PlanCSVError(f"missing column '{needed}'")

    def cell(r: list[str], key: str) -> str:
        i = cols.get(key)
        return r[i].strip() if i is not None and i < len(r) else ""

    days: dict[str, list[PlanExerciseIn]] = {}
    for n, r in enumerate(rows[header_at + 1 :], start=header_at + 2):
        if not any(c.strip() for c in r):
            continue
        day, ex = cell(r, "day"), cell(r, "exercise")
        if not day or not ex:
            raise PlanCSVError(f"row {n}: needs a day and an exercise")
        lo, hi = parse_range(cell(r, "reps"))
        rir = _numbers(cell(r, "rir"))
        days.setdefault(split_day(day), []).append(
            PlanExerciseIn(
                exercise=ex,
                sets=int(_numbers(cell(r, "sets"))[0]) if _numbers(cell(r, "sets")) else 3,
                rep_min=lo,
                rep_max=hi,
                rest_sec=parse_rest(cell(r, "rest")),
                target_rir=int(rir[0]) if rir else 2,
                load_kg=parse_load(cell(r, "load")),
                notes=cell(r, "notes") or None,
            )
        )
    if not days:
        raise PlanCSVError("no exercise rows under the header")
    return PlanIn(
        name=name,
        notes="\n".join(notes) or None,
        days=[PlanDayIn(name=d, exercises=exs) for d, exs in days.items()],
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Replace the active plan with one from a CSV")
    parser.add_argument("path", type=Path)
    parser.add_argument("--name", help="plan name (default: the file name)")
    parser.add_argument("--dry-run", action="store_true", help="parse and check, write nothing")
    args = parser.parse_args(argv)
    try:
        spec = parse_plan_csv(args.path.read_text(encoding="utf-8"), args.name or args.path.stem)
    except PlanCSVError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1

    with SessionLocal() as db:
        seed_exercises(db)
        try:
            for d in spec.days:
                for item in d.exercises:
                    resolve_exercise(db, item.exercise)
        except NotFound as err:
            print(f"error: {err}", file=sys.stderr)
            return 1
        for d in spec.days:
            print(f"{d.name}:")
            for item in d.exercises:
                ex = resolve_exercise(db, item.exercise)
                load = "BW/calibrate" if item.load_kg is None else f"{item.load_kg:g} kg"
                reps = f"{item.sets} x {item.rep_min}-{item.rep_max}"
                print(f"  {ex.name:<44} {reps:<10} {load:<12} rest {item.rest_sec}s")
        if args.dry_run:
            print("dry run: nothing written")
            return 0
        program = replace_program(db, spec)
        print(f"active plan is now '{program.name}' (id {program.id}), {len(program.days)} days")
    return 0


if __name__ == "__main__":
    sys.exit(main())
