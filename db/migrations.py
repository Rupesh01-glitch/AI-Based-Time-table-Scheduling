"""Versioned database migrations with forward (up) and rollback (down) support."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable

from sqlalchemy import Connection, Engine, delete, insert, select

from .schema import CORE_TABLES, metadata, room_blocks, schema_migrations


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    up: Callable[[Connection], None]
    down: Callable[[Connection], None]


def _v1_up(conn: Connection) -> None:
    metadata.create_all(conn, tables=CORE_TABLES, checkfirst=True)


def _v1_down(conn: Connection) -> None:
    for table in reversed(CORE_TABLES):
        table.drop(conn, checkfirst=True)


def _v2_up(conn: Connection) -> None:
    room_blocks.create(conn, checkfirst=True)


def _v2_down(conn: Connection) -> None:
    room_blocks.drop(conn, checkfirst=True)


MIGRATIONS: list[Migration] = [
    Migration(
        version=1,
        name="create_core_scheduler_tables",
        up=_v1_up,
        down=_v1_down,
    ),
    Migration(
        version=2,
        name="add_room_blocks_table",
        up=_v2_up,
        down=_v2_down,
    ),
]


def _ensure_migrations_table(engine: Engine) -> None:
    schema_migrations.create(engine, checkfirst=True)


def get_current_version(engine: Engine) -> int:
    """Return the highest applied migration version, or 0 if uninitialized."""
    _ensure_migrations_table(engine)
    with engine.connect() as conn:
        row = conn.execute(
            select(schema_migrations.c.version).order_by(schema_migrations.c.version.desc()).limit(1)
        ).first()
        return int(row[0]) if row else 0


def run_migrations(engine: Engine, target_version: int | None = None) -> list[int]:
    """Apply all pending migrations up to target_version (defaults to latest)."""
    _ensure_migrations_table(engine)
    latest = max((m.version for m in MIGRATIONS), default=0)
    goal = latest if target_version is None else target_version
    applied: list[int] = []

    with engine.begin() as conn:
        existing = {
            int(row[0]) for row in conn.execute(select(schema_migrations.c.version)).all()
        }
        for migration in sorted(MIGRATIONS, key=lambda m: m.version):
            if migration.version <= goal and migration.version not in existing:
                migration.up(conn)
                conn.execute(
                    insert(schema_migrations).values(
                        version=migration.version,
                        name=migration.name,
                        applied_at=_utc_now_iso(),
                    )
                )
                applied.append(migration.version)
    return applied


def rollback_migrations(engine: Engine, target_version: int = 0) -> list[int]:
    """Rollback applied migrations down to target_version (exclusive)."""
    _ensure_migrations_table(engine)
    rolled_back: list[int] = []

    with engine.begin() as conn:
        existing = {
            int(row[0]) for row in conn.execute(select(schema_migrations.c.version)).all()
        }
        for migration in sorted(MIGRATIONS, key=lambda m: m.version, reverse=True):
            if migration.version > target_version and migration.version in existing:
                migration.down(conn)
                conn.execute(
                    delete(schema_migrations).where(
                        schema_migrations.c.version == migration.version
                    )
                )
                rolled_back.append(migration.version)
    return rolled_back
