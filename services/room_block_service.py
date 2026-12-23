"""Service managing admin-only room availability & maintenance window blocks."""

from __future__ import annotations

from datetime import date
from typing import Any

from config import AppConfig
from constraints.room_maintenance_constraint import block_matches_placement
from db import RoomBlockRepository, RoomRepository, ScheduleRunRepository, TimeGridRepository
from schemas import RoomBlockSpec

from .audit_service import AuditService
from .entity_service import ValidationError
from .rbac_service import Actor, RBACService


def _parse_iso_date(value: str | None, field_name: str) -> str | None:
    if value is None or str(value).strip() == "":
        return None
    text = str(value).strip()
    try:
        date.fromisoformat(text)
    except ValueError as exc:
        raise ValidationError(f"Invalid ISO date for '{field_name}': '{text}' (expected YYYY-MM-DD).") from exc
    return text


def row_to_room_block_spec(row: dict[str, Any]) -> RoomBlockSpec:
    """Convert a room_blocks DB row dictionary into a normalized RoomBlockSpec DTO."""
    return RoomBlockSpec(
        id=int(row["id"]),
        room_id=int(row["room_id"]),
        reason_code=str(row["reason_code"]),
        day_key=row.get("day_key"),
        date_start=row.get("date_start"),
        date_end=row.get("date_end"),
        period_start=int(row["period_start"]) if row.get("period_start") is not None else None,
        period_end=int(row["period_end"]) if row.get("period_end") is not None else None,
        all_day=bool(row.get("all_day", False)),
        notes=str(row.get("notes", "")),
        is_active=bool(row.get("is_active", True)),
    )


def _intervals_overlap(lo_a, hi_a, lo_b, hi_b) -> bool:
    """Return True if two inclusive intervals overlap."""
    return lo_a <= hi_b and lo_b <= hi_a


def _dates_overlap(
    a_start: str | None,
    a_end: str | None,
    b_start: str | None,
    b_end: str | None,
) -> bool:
    """Return True if two optional date intervals could overlap."""
    # Unbounded recurring block overlaps any date range.
    if (not a_start and not a_end) or (not b_start and not b_end):
        return True
    return _intervals_overlap(
        a_start or "0001-01-01",
        a_end or "9999-12-31",
        b_start or "0001-01-01",
        b_end or "9999-12-31",
    )


def _days_overlap(a_day: str | None, b_day: str | None) -> bool:
    return (not a_day or not b_day) or (a_day == b_day)


def _periods_overlap(a: dict[str, Any], b: dict[str, Any]) -> bool:
    if a.get("all_day") or b.get("all_day"):
        return True
    a_s, a_e = a.get("period_start"), a.get("period_end")
    b_s, b_e = b.get("period_start"), b.get("period_end")
    if (a_s is None and a_e is None) or (b_s is None and b_e is None):
        return True
    return _intervals_overlap(
        int(a_s if a_s is not None else a_e),
        int(a_e if a_e is not None else a_s),
        int(b_s if b_s is not None else b_e),
        int(b_e if b_e is not None else b_s),
    )


class RoomBlockConflictError(RuntimeError):
    """Raised when creating or updating a room block overlaps an existing active block."""


class RoomBlockService:
    """CRUD, overlap validation, RBAC gating, and published-run conflict preview for room blocks."""

    MANAGE_PERMISSION = "campus:manage_rooms"

    def __init__(
        self,
        config: AppConfig,
        rbac: RBACService,
        audit: AuditService,
        room_blocks: RoomBlockRepository,
        rooms: RoomRepository,
        time_grids: TimeGridRepository,
        runs: ScheduleRunRepository,
    ) -> None:
        self.config = config
        self.rbac = rbac
        self.audit = audit
        self.room_blocks = room_blocks
        self.rooms = rooms
        self.time_grids = time_grids
        self.runs = runs

    def _to_spec(self, row: dict[str, Any]) -> RoomBlockSpec:
        return row_to_room_block_spec(row)

    @staticmethod
    def _build_mutation_response(
        record: dict[str, Any],
        conflicts: list[dict[str, Any]],
    ) -> dict[str, Any]:
        return {
            "block": {
                **record,
                "day_of_week": record.get("day_key"),
                "conflict_count": len(conflicts),
            },
            "published_conflicts": conflicts,
            "has_conflicts": len(conflicts) > 0,
            "warning": (
                f"{len(conflicts)} published class(es) overlap this block. Re-run the solver or manually swap affected sessions."
                if conflicts
                else None
            ),
        }

    def _validate_and_normalize(
        self,
        room_id: int,
        payload: dict[str, Any],
        existing: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        room = self.rooms.get_by_id(room_id)
        if room is None:
            raise KeyError(f"Room #{room_id} not found.")

        merged: dict[str, Any] = dict(existing or {})
        merged.update(payload)
        merged["room_id"] = room_id

        # Support day_of_week alias while storing normalized day_key from the time grid.
        if "day_of_week" in payload and "day_key" not in payload:
            merged["day_key"] = payload["day_of_week"]
        day_key = merged.get("day_key")
        day_key = str(day_key).strip() if day_key is not None and str(day_key).strip() else None

        date_start = _parse_iso_date(merged.get("date_start"), "date_start")
        date_end = _parse_iso_date(merged.get("date_end"), "date_end")
        if date_start and date_end and date_start > date_end:
            raise ValidationError("date_start must be on or before date_end.")
        if bool(date_start) != bool(date_end):
            # Single boundary date normalizes cleanly to a one-day range.
            date_start = date_start or date_end
            date_end = date_end or date_start

        reason_code = str(merged.get("reason_code", "")).strip()
        allowed_reasons = self.config.room_block_reason_keys()
        if not reason_code:
            raise ValidationError("reason_code is required.")
        if allowed_reasons and reason_code not in allowed_reasons:
            raise ValidationError(
                f"Unknown reason_code '{reason_code}'. Allowed reasons: {sorted(allowed_reasons)}"
            )

        all_day = bool(merged.get("all_day", False))
        raw_p_start = merged.get("period_start")
        raw_p_end = merged.get("period_end")
        period_start: int | None = None
        period_end: int | None = None

        if not all_day:
            if raw_p_start is None and raw_p_end is None:
                all_day = True
            else:
                if raw_p_start is None or raw_p_end is None:
                    raise ValidationError("Both period_start and period_end are required when all_day is false.")
                try:
                    period_start = int(raw_p_start)
                    period_end = int(raw_p_end)
                except (TypeError, ValueError) as exc:
                    raise ValidationError("period_start and period_end must be integers.") from exc
                if period_start < 0 or period_end < 0:
                    raise ValidationError("period_start and period_end must be non-negative.")
                if period_start > period_end:
                    raise ValidationError("period_start must be less than or equal to period_end.")

        default_grid = self.time_grids.get_default()
        if default_grid is not None:
            valid_days = {d["key"] for d in default_grid["days"]}
            if day_key is not None and day_key not in valid_days:
                raise ValidationError(
                    f"Unknown day_key '{day_key}'. Available grid days: {sorted(valid_days)}"
                )
            valid_slots = {int(s["index"]) for s in default_grid["slots"]}
            if not all_day and period_start is not None and period_end is not None:
                if period_start not in valid_slots or period_end not in valid_slots:
                    raise ValidationError(
                        f"Period range {period_start}-{period_end} exceeds valid slot indices "
                        f"{sorted(valid_slots)} in grid '{default_grid['code']}'."
                    )

        if day_key is None and date_start is None:
            raise ValidationError("Provide at least a day_key/day_of_week or a date_start/date_end range.")

        is_active = bool(merged.get("is_active", True))
        notes = str(merged.get("notes", "") or "").strip()

        normalized = {
            "room_id": room_id,
            "day_key": day_key,
            "date_start": date_start,
            "date_end": date_end,
            "period_start": None if all_day else period_start,
            "period_end": None if all_day else period_end,
            "all_day": all_day,
            "reason_code": reason_code,
            "notes": notes,
            "is_active": is_active,
        }

        if is_active:
            exclude_id = int(existing["id"]) if existing else None
            for other in self.room_blocks.list_active(room_id=room_id):
                if exclude_id is not None and int(other["id"]) == exclude_id:
                    continue
                if (
                    _days_overlap(normalized["day_key"], other.get("day_key"))
                    and _dates_overlap(
                        normalized["date_start"],
                        normalized["date_end"],
                        other.get("date_start"),
                        other.get("date_end"),
                    )
                    and _periods_overlap(normalized, other)
                ):
                    raise RoomBlockConflictError(
                        f"Block overlaps existing active block #{other['id']} "
                        f"([{other['reason_code']}] on {other.get('day_key') or 'all days'})."
                    )
        return normalized

    def preview_published_conflicts(self, block_row: dict[str, Any]) -> list[dict[str, Any]]:
        """Inspect published schedule_run snapshots without mutating them and list affected classes."""
        if not block_row.get("is_active", True):
            return []
        block_spec = self._to_spec(block_row)
        conflicts: list[dict[str, Any]] = []
        for run in self.runs.list_runs(status="published"):
            snapshot = run["input_snapshot"]
            session_map = {s["session_id"]: s for s in snapshot["sessions"]}
            batch_map = snapshot["batches"]
            faculty_map = snapshot["faculty"]
            room_map = snapshot["rooms"]
            for asgn in self.runs.get_assignments(int(run["id"])):
                if block_matches_placement(
                    block_spec,
                    room_id=int(asgn["room_id"]),
                    day_key=str(asgn["day_key"]),
                    slot_indices=tuple(int(i) for i in asgn["slot_indices"]),
                ):
                    sess = session_map.get(asgn["session_id"], {})
                    batch = batch_map.get(str(asgn["batch_id"]), {})
                    fac = faculty_map.get(str(asgn["faculty_id"]), {})
                    room = room_map.get(str(asgn["room_id"]), {})
                    conflicts.append(
                        {
                            "run_id": int(run["id"]),
                            "run_label": run["label"],
                            "session_id": asgn["session_id"],
                            "subject_code": sess.get("subject_code", ""),
                            "subject_name": sess.get("subject_name", ""),
                            "batch_code": batch.get("code", ""),
                            "faculty_name": fac.get("name", ""),
                            "room_code": room.get("code", ""),
                            "day_key": asgn["day_key"],
                            "slot_indices": asgn["slot_indices"],
                        }
                    )
        return conflicts

    def list_blocks_for_room(
        self,
        actor: Actor,
        room_id: int,
        include_inactive: bool = False,
    ) -> dict[str, Any]:
        self.rbac.require_permission(actor, "entity:read")
        room = self.rooms.get_by_id(room_id)
        if room is None:
            raise KeyError(f"Room #{room_id} not found.")
        rows = self.room_blocks.list_for_room(room_id, include_inactive=include_inactive)
        reason_labels = {r["key"]: r["label"] for r in self.config.room_block_reasons}
        enriched: list[dict[str, Any]] = []
        total_conflicts = 0
        for row in rows:
            pub_conflicts = self.preview_published_conflicts(row) if row.get("is_active") else []
            total_conflicts += len(pub_conflicts)
            enriched.append(
                {
                    **row,
                    "day_of_week": row.get("day_key"),
                    "reason_label": reason_labels.get(row["reason_code"], row["reason_code"]),
                    "published_conflicts": pub_conflicts,
                    "conflict_count": len(pub_conflicts),
                }
            )
        return {
            "room": room,
            "blocks": enriched,
            "total_published_conflicts": total_conflicts,
        }

    def list_active_specs(self) -> tuple[RoomBlockSpec, ...]:
        """Return normalized active blocks across all rooms for solver consumption."""
        return tuple(self._to_spec(row) for row in self.room_blocks.list_active())

    def create_block(self, actor: Actor, room_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        self.rbac.require_permission(actor, self.MANAGE_PERMISSION)
        normalized = self._validate_and_normalize(room_id, payload, existing=None)
        normalized["created_by"] = actor.username
        record = self.room_blocks.create(normalized)
        conflicts = self.preview_published_conflicts(record)
        self.audit.log(
            actor=actor,
            action="room_block:create",
            resource_type="room_blocks",
            resource_id=record["id"],
            details={
                "room_id": room_id,
                "reason_code": record["reason_code"],
                "day_key": record.get("day_key"),
                "published_conflict_count": len(conflicts),
            },
        )
        return self._build_mutation_response(record, conflicts)

    def update_block(self, actor: Actor, block_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        self.rbac.require_permission(actor, self.MANAGE_PERMISSION)
        existing = self.room_blocks.get_by_id(block_id)
        if existing is None:
            raise KeyError(f"Room block #{block_id} not found.")
        normalized = self._validate_and_normalize(
            int(existing["room_id"]), payload, existing=existing
        )
        updated = self.room_blocks.update(block_id, normalized)
        assert updated is not None
        conflicts = self.preview_published_conflicts(updated)
        self.audit.log(
            actor=actor,
            action="room_block:update",
            resource_type="room_blocks",
            resource_id=block_id,
            details={
                "room_id": updated["room_id"],
                "is_active": updated["is_active"],
                "published_conflict_count": len(conflicts),
            },
        )
        return self._build_mutation_response(updated, conflicts)

    def delete_block(self, actor: Actor, block_id: int) -> dict[str, Any]:
        """Soft-delete a room block by setting is_active = False."""
        self.rbac.require_permission(actor, self.MANAGE_PERMISSION)
        existing = self.room_blocks.get_by_id(block_id)
        if existing is None:
            raise KeyError(f"Room block #{block_id} not found.")
        updated = self.room_blocks.soft_delete(block_id)
        assert updated is not None
        self.audit.log(
            actor=actor,
            action="room_block:deactivate",
            resource_type="room_blocks",
            resource_id=block_id,
            details={"room_id": updated["room_id"], "reason_code": updated["reason_code"]},
        )
        return {
            "deleted": True,
            "block": {**updated, "day_of_week": updated.get("day_key")},
        }
