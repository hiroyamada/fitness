"""Copy every row from one Overload database to another, e.g. SQLite to Postgres.

    uv run overload-copy-db sqlite:///path/to/overload.db "postgresql+psycopg://..."

The target must already be migrated (`alembic upgrade head`) and empty. Rows go through the
SQLAlchemy models' column types, so timestamps, JSON and booleans convert between dialects.
"""

from __future__ import annotations

import argparse

from sqlalchemy import func, select, text

from overload_api import models  # noqa: F401  (register tables)
from overload_api.db import Base, make_engine

BATCH = 500


def copy(src_url: str, dst_url: str) -> dict[str, int]:
    src, dst = make_engine(src_url), make_engine(dst_url)
    counts: dict[str, int] = {}
    with src.connect() as s, dst.begin() as d:
        for table in Base.metadata.sorted_tables:  # parents before children
            if d.execute(select(func.count()).select_from(table)).scalar_one():
                raise SystemExit(f"target table {table.name} is not empty; refusing to copy")
            rows = [dict(r._mapping) for r in s.execute(select(table))]
            for i in range(0, len(rows), BATCH):
                d.execute(table.insert(), rows[i : i + BATCH])
            counts[table.name] = len(rows)
        if dst.dialect.name == "postgresql":
            # Inserting explicit ids doesn't advance Postgres sequences; move them past the max.
            for table in Base.metadata.sorted_tables:
                pk = list(table.primary_key.columns)
                if (
                    len(pk) == 1
                    and pk[0].autoincrement is not False
                    and pk[0].type.python_type is int
                ):
                    d.execute(
                        text(
                            "select setval(pg_get_serial_sequence(:t, :c), "
                            f"coalesce((select max({pk[0].name}) from {table.name}), 0) + 1, false)"
                        ),
                        {"t": table.name, "c": pk[0].name},
                    )
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description="Copy all rows between Overload databases")
    parser.add_argument("source", help="SQLAlchemy URL to copy from")
    parser.add_argument("target", help="SQLAlchemy URL to copy into (migrated, empty)")
    args = parser.parse_args()
    for name, n in copy(args.source, args.target).items():
        print(f"{name}: {n}")


if __name__ == "__main__":
    main()
