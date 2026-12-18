"""Copy every row from one AgentDesk database to another, e.g. a V1 SQLite file into Postgres (AD-40).

    python -m app.dbcopy --source sqlite:///./agentdesk.db --target postgresql+psycopg://user:pass@localhost/agentdesk

The target is built from the Alembic migrations first and must hold no rows yet. Both databases must be on
the same migration, so run `alembic upgrade head` on the source before copying. Ids are kept as they are, and
Postgres id counters are moved past the copied rows so new rows don't clash.
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field

from sqlalchemy import Table, func, inspect, select, text, update
from sqlalchemy.engine import Connection, Engine

from app import models  # noqa: F401  (registers tables on Base.metadata)
from app.db import Base, make_engine
from app.migrations import upgrade_to_head

BATCH = 500


class CopyError(RuntimeError):
    """The copy cannot start: the databases don't match or the target already has data."""


@dataclass
class CopyReport:
    rows: dict[str, int] = field(default_factory=dict)

    @property
    def total(self) -> int:
        return sum(self.rows.values())


def _revision(conn: Connection) -> str | None:
    if "alembic_version" not in inspect(conn).get_table_names():
        return None
    return conn.execute(text("SELECT version_num FROM alembic_version")).scalar()


def _late_columns(tables: list[Table]) -> dict[str, list[str]]:
    """Foreign-key columns that point at a table copied later (or the same table).

    Those rows are inserted with the column empty and filled in at the end, which breaks the two cycles in
    the schema (artifacts <-> artifact_versions and messages -> approvals -> runs -> messages).
    """
    order = {t.name: i for i, t in enumerate(tables)}
    late: dict[str, list[str]] = {}
    for t in tables:
        for fk in t.foreign_keys:
            if order[fk.column.table.name] >= order[t.name]:
                late.setdefault(t.name, []).append(fk.parent.name)
    return late


def _reset_sequences(conn: Connection, tables: list[Table]) -> None:
    if conn.dialect.name != "postgresql":
        return
    for t in tables:
        pk = list(t.primary_key.columns)
        if len(pk) != 1 or pk[0].type.python_type is not int:
            continue
        col = pk[0].name
        seq = conn.execute(text("SELECT pg_get_serial_sequence(:t, :c)"), {"t": t.name, "c": col}).scalar()
        if seq:
            top = conn.execute(select(func.max(t.c[col]))).scalar()
            conn.execute(text("SELECT setval(:s, :v, :called)"), {"s": seq, "v": top or 1, "called": top is not None})


def copy_database(source: Engine, target: Engine) -> CopyReport:
    tables = list(Base.metadata.sorted_tables)
    with source.connect() as src_conn:
        src_rev = _revision(src_conn)
    if src_rev is None:
        raise CopyError("The source has no migration history. Is it an AgentDesk database?")

    upgrade_to_head(target.url.render_as_string(hide_password=False))
    with target.connect() as tgt_conn:
        tgt_rev = _revision(tgt_conn)
        if src_rev != tgt_rev:
            raise CopyError(
                f"The source is on migration {src_rev} but this code is on {tgt_rev}. "
                "Run `alembic upgrade head` on the source first."
            )
        busy = [t.name for t in tables if tgt_conn.execute(select(func.count()).select_from(t)).scalar()]
        if busy:
            raise CopyError("The target already has rows in: " + ", ".join(busy) + ". Copy into an empty database.")

    late = _late_columns(tables)
    report = CopyReport()
    with source.connect() as src_conn, target.begin() as tgt_conn:
        pending: list[tuple[Table, str, dict]] = []
        for t in tables:
            cols = late.get(t.name, [])
            pk = [c.name for c in t.primary_key.columns]
            count = 0
            batch: list[dict] = []
            for row in src_conn.execute(select(t)).mappings():
                values = dict(row)
                fills = {c: values[c] for c in cols if values[c] is not None}
                if fills:
                    # Keep columns like updated_at as they were; the later UPDATE would otherwise refresh them.
                    kept = {c.name: values[c.name] for c in t.columns if c.onupdate is not None}
                    pending.append((t, ",".join(pk), {**{p: values[p] for p in pk}, **kept, **fills}))
                    values.update(dict.fromkeys(fills))
                batch.append(values)
                count += 1
                if len(batch) >= BATCH:
                    tgt_conn.execute(t.insert(), batch)
                    batch = []
            if batch:
                tgt_conn.execute(t.insert(), batch)
            report.rows[t.name] = count
        for t, pk_names, values in pending:
            keys = pk_names.split(",")
            where = [t.c[k] == values[k] for k in keys]
            tgt_conn.execute(update(t).where(*where).values({k: v for k, v in values.items() if k not in keys}))
        _reset_sequences(tgt_conn, tables)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Copy an AgentDesk database into a new, empty one (e.g. SQLite to Postgres).")
    parser.add_argument("--source", required=True, help="database URL to copy from, e.g. sqlite:///./agentdesk.db")
    parser.add_argument("--target", required=True, help="empty database URL to copy into, e.g. postgresql+psycopg://...")
    args = parser.parse_args(argv)
    try:
        report = copy_database(make_engine(args.source), make_engine(args.target))
    except CopyError as exc:
        print(f"Nothing copied: {exc}", file=sys.stderr)
        return 1
    for name, n in report.rows.items():
        print(f"{name}: {n}")
    print(f"Copied {report.total} rows.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
