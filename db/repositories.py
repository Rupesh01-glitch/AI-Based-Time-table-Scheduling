"""Pure CRUD repositories for scheduler tables (no business rules or constraint logic)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import Engine, Table, delete, insert, select, update

from .schema import (
    audit_logs,
    batches,
    config_snapshots,
    departments,
    faculty,
    holidays,
    roles,
    room_blocks,
    rooms,
    schedule_assignments,
    schedule_runs,
    subjects,
    time_grids,
    users,
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _decode_json_fields(row_dict: dict[str, Any], json_fields: tuple[str, ...]) -> dict[str, Any]:
    out = dict(row_dict)
    for col in json_fields:
        if col in out and isinstance(out[col], str):
            base_name = col[:-5] if col.endswith("_json") else col
            out[base_name] = json.loads(out[col])
            del out[col]
    return out


class BaseTableRepository:
    """Reusable generic data access helper over a single SQLAlchemy Table."""

    json_fields: tuple[str, ...] = ()

    def __init__(self, engine: Engine, table: Table) -> None:
        self.engine = engine
        self.table = table

    def _serialize(self, data: dict[str, Any]) -> dict[str, Any]:
        payload: dict[str, Any] = {}
        for key, value in data.items():
            json_col = f"{key}_json"
            if json_col in self.json_fields:
                payload[json_col] = json.dumps(value)
            elif key in self.table.c:
                payload[key] = value
        return payload

    def _deserialize(self, row: Any) -> dict[str, Any]:
        return _decode_json_fields(dict(row._mapping), self.json_fields)

    def list_all(self, order_by: str = "id") -> list[dict[str, Any]]:
        col = self.table.c[order_by] if order_by in self.table.c else next(iter(self.table.c))
        with self.engine.connect() as conn:
            rows = conn.execute(select(self.table).order_by(col.asc())).all()
        return [self._deserialize(r) for r in rows]

    def get_by_id(self, entity_id: int) -> dict[str, Any] | None:
        with self.engine.connect() as conn:
            row = conn.execute(select(self.table).where(self.table.c.id == entity_id)).first()
        return self._deserialize(row) if row else None

    def get_by_field(self, field: str, value: Any) -> dict[str, Any] | None:
        with self.engine.connect() as conn:
            row = conn.execute(select(self.table).where(self.table.c[field] == value)).first()
        return self._deserialize(row) if row else None

    def create(self, data: dict[str, Any]) -> dict[str, Any]:
        payload = self._serialize(data)
        if "created_at" in self.table.c and "created_at" not in payload:
            payload["created_at"] = utc_now_iso()
        if "updated_at" in self.table.c and "updated_at" not in payload:
            payload["updated_at"] = utc_now_iso()
        with self.engine.begin() as conn:
            result = conn.execute(insert(self.table).values(**payload))
            pk = result.inserted_primary_key[0]
            pk_col = next(iter(self.table.primary_key.columns))
            row = conn.execute(select(self.table).where(pk_col == pk)).first()
        return self._deserialize(row)

    def update(self, entity_id: int, data: dict[str, Any]) -> dict[str, Any] | None:
        payload = self._serialize(data)
        if "updated_at" in self.table.c:
            payload["updated_at"] = utc_now_iso()
        with self.engine.begin() as conn:
            conn.execute(update(self.table).where(self.table.c.id == entity_id).values(**payload))
            row = conn.execute(select(self.table).where(self.table.c.id == entity_id)).first()
        return self._deserialize(row) if row else None

    def delete(self, entity_id: int) -> bool:
        with self.engine.begin() as conn:
            res = conn.execute(delete(self.table).where(self.table.c.id == entity_id))
        return res.rowcount > 0


class ConfigSnapshotRepository(BaseTableRepository):
    json_fields = ("payload_json",)

    def __init__(self, engine: Engine) -> None:
        super().__init__(engine, config_snapshots)

    def get_active(self) -> dict[str, Any] | None:
        with self.engine.connect() as conn:
            row = conn.execute(
                select(config_snapshots)
                .where(config_snapshots.c.is_active.is_(True))
                .order_by(config_snapshots.c.id.desc())
                .limit(1)
            ).first()
        return self._deserialize(row) if row else None

    def set_active_snapshot(self, config_version: str, payload: dict[str, Any]) -> dict[str, Any]:
        with self.engine.begin() as conn:
            conn.execute(update(config_snapshots).values(is_active=False))
            res = conn.execute(
                insert(config_snapshots).values(
                    config_version=config_version,
                    payload_json=json.dumps(payload),
                    is_active=True,
                    created_at=utc_now_iso(),
                )
            )
            new_id = res.inserted_primary_key[0]
            row = conn.execute(
                select(config_snapshots).where(config_snapshots.c.id == new_id)
            ).first()
        return self._deserialize(row)


class TimeGridRepository(BaseTableRepository):
    json_fields = ("days_json", "slots_json")

    def __init__(self, engine: Engine) -> None:
        super().__init__(engine, time_grids)

    def get_default(self) -> dict[str, Any] | None:
        with self.engine.connect() as conn:
            row = conn.execute(
                select(time_grids).where(time_grids.c.is_default.is_(True)).limit(1)
            ).first()
            if not row:
                row = conn.execute(select(time_grids).order_by(time_grids.c.id.asc()).limit(1)).first()
        return self._deserialize(row) if row else None


class DepartmentRepository(BaseTableRepository):
    json_fields = ("metadata_json",)

    def __init__(self, engine: Engine) -> None:
        super().__init__(engine, departments)


class BatchRepository(BaseTableRepository):
    json_fields = ("metadata_json",)

    def __init__(self, engine: Engine) -> None:
        super().__init__(engine, batches)


class RoomRepository(BaseTableRepository):
    json_fields = ("features_json",)

    def __init__(self, engine: Engine) -> None:
        super().__init__(engine, rooms)


class RoomBlockRepository(BaseTableRepository):
    """Pure CRUD data access for room availability and maintenance blocks."""

    def __init__(self, engine: Engine) -> None:
        super().__init__(engine, room_blocks)

    def list_for_room(self, room_id: int, include_inactive: bool = False) -> list[dict[str, Any]]:
        stmt = (
            select(room_blocks)
            .where(room_blocks.c.room_id == room_id)
            .order_by(room_blocks.c.is_active.desc(), room_blocks.c.id.desc())
        )
        if not include_inactive:
            stmt = stmt.where(room_blocks.c.is_active.is_(True))
        with self.engine.connect() as conn:
            rows = conn.execute(stmt).all()
        return [self._deserialize(r) for r in rows]

    def list_active(self, room_id: int | None = None) -> list[dict[str, Any]]:
        stmt = (
            select(room_blocks)
            .where(room_blocks.c.is_active.is_(True))
            .order_by(room_blocks.c.room_id.asc(), room_blocks.c.id.asc())
        )
        if room_id is not None:
            stmt = stmt.where(room_blocks.c.room_id == room_id)
        with self.engine.connect() as conn:
            rows = conn.execute(stmt).all()
        return [self._deserialize(r) for r in rows]

    def soft_delete(self, block_id: int) -> dict[str, Any] | None:
        return self.update(block_id, {"is_active": False})


class FacultyRepository(BaseTableRepository):
    json_fields = ("availability_json", "preferences_json")

    def __init__(self, engine: Engine) -> None:
        super().__init__(engine, faculty)


class SubjectRepository(BaseTableRepository):
    json_fields = ("allowed_room_types_json", "preferred_room_codes_json", "metadata_json")

    def __init__(self, engine: Engine) -> None:
        super().__init__(engine, subjects)

    def list_by_batch(self, batch_id: int) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            rows = conn.execute(
                select(subjects).where(subjects.c.batch_id == batch_id).order_by(subjects.c.id.asc())
            ).all()
        return [self._deserialize(r) for r in rows]


class HolidayRepository(BaseTableRepository):
    json_fields = ("blocked_slots_json",)

    def __init__(self, engine: Engine) -> None:
        super().__init__(engine, holidays)

    def list_for_grid(self, time_grid_id: int) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            rows = conn.execute(
                select(holidays).where(
                    (holidays.c.time_grid_id == time_grid_id) | (holidays.c.time_grid_id.is_(None))
                )
            ).all()
        return [self._deserialize(r) for r in rows]


class RoleRepository(BaseTableRepository):
    json_fields = ("permissions_json",)

    def __init__(self, engine: Engine) -> None:
        super().__init__(engine, roles)

    def upsert(self, code: str, label: str, description: str, permissions: list[str]) -> dict[str, Any]:
        now = utc_now_iso()
        with self.engine.begin() as conn:
            existing = conn.execute(select(roles).where(roles.c.code == code)).first()
            if existing:
                conn.execute(
                    update(roles)
                    .where(roles.c.code == code)
                    .values(
                        label=label,
                        description=description,
                        permissions_json=json.dumps(permissions),
                        updated_at=now,
                    )
                )
            else:
                conn.execute(
                    insert(roles).values(
                        code=code,
                        label=label,
                        description=description,
                        permissions_json=json.dumps(permissions),
                        updated_at=now,
                    )
                )
            row = conn.execute(select(roles).where(roles.c.code == code)).first()
        return self._deserialize(row)

    def list_all(self, order_by: str = "code") -> list[dict[str, Any]]:
        return super().list_all(order_by=order_by)


class UserRepository(BaseTableRepository):
    def __init__(self, engine: Engine) -> None:
        super().__init__(engine, users)


class ScheduleRunRepository(BaseTableRepository):
    json_fields = ("stats_json", "diagnostics_json", "input_snapshot_json")

    def __init__(self, engine: Engine) -> None:
        super().__init__(engine, schedule_runs)

    def create_with_assignments(
        self,
        run_data: dict[str, Any],
        assignments: list[dict[str, Any]],
    ) -> dict[str, Any]:
        now = utc_now_iso()
        payload = self._serialize(run_data)
        payload.setdefault("created_at", now)
        payload.setdefault("updated_at", now)
        with self.engine.begin() as conn:
            res = conn.execute(insert(schedule_runs).values(**payload))
            run_id = int(res.inserted_primary_key[0])
            if assignments:
                rows = [
                    {
                        "run_id": run_id,
                        "session_id": a["session_id"],
                        "subject_id": a["subject_id"],
                        "batch_id": a["batch_id"],
                        "faculty_id": a["faculty_id"],
                        "room_id": a["room_id"],
                        "day_key": a["day_key"],
                        "slot_indices_json": json.dumps(list(a["slot_indices"])),
                        "is_manual_override": bool(a.get("is_manual_override", False)),
                        "soft_score": float(a.get("soft_score", 0.0)),
                        "metadata_json": json.dumps(a.get("metadata", {})),
                    }
                    for a in assignments
                ]
                conn.execute(insert(schedule_assignments), rows)
            row = conn.execute(select(schedule_runs).where(schedule_runs.c.id == run_id)).first()
        return self._deserialize(row)

    def list_runs(self, status: str | None = None) -> list[dict[str, Any]]:
        stmt = select(schedule_runs).order_by(schedule_runs.c.id.desc())
        if status:
            stmt = stmt.where(schedule_runs.c.status == status)
        with self.engine.connect() as conn:
            rows = conn.execute(stmt).all()
        return [self._deserialize(r) for r in rows]

    def get_assignments(self, run_id: int) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            rows = conn.execute(
                select(schedule_assignments)
                .where(schedule_assignments.c.run_id == run_id)
                .order_by(schedule_assignments.c.id.asc())
            ).all()
        return [
            _decode_json_fields(dict(r._mapping), ("slot_indices_json", "metadata_json"))
            for r in rows
        ]

    def update_status(self, run_id: int, status: str) -> dict[str, Any] | None:
        return self.update(run_id, {"status": status})


class AuditRepository(BaseTableRepository):
    json_fields = ("details_json",)

    def __init__(self, engine: Engine) -> None:
        super().__init__(engine, audit_logs)

    def list_recent(self, limit: int = 100) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            rows = conn.execute(
                select(audit_logs).order_by(audit_logs.c.id.desc()).limit(limit)
            ).all()
        return [self._deserialize(r) for r in rows]
