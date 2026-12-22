"""Domain entity CRUD service enforcing config validation and audit logging."""

from __future__ import annotations

from typing import Any

from config import AppConfig
from db import (
    BatchRepository,
    DepartmentRepository,
    FacultyRepository,
    HolidayRepository,
    RoomRepository,
    SubjectRepository,
    TimeGridRepository,
)

from .audit_service import AuditService
from .rbac_service import Actor, RBACService


class ValidationError(ValueError):
    """Raised when an entity payload violates domain/config rules."""


class EntityService:
    """Unified CRUD interface across departments, batches, rooms, faculty, subjects, grids, and holidays."""

    def __init__(
        self,
        config: AppConfig,
        rbac: RBACService,
        audit: AuditService,
        departments: DepartmentRepository,
        batches: BatchRepository,
        rooms: RoomRepository,
        faculty: FacultyRepository,
        subjects: SubjectRepository,
        time_grids: TimeGridRepository,
        holidays: HolidayRepository,
    ) -> None:
        self.config = config
        self.rbac = rbac
        self.audit = audit
        self.repos = {
            "departments": departments,
            "batches": batches,
            "rooms": rooms,
            "faculty": faculty,
            "subjects": subjects,
            "time_grids": time_grids,
            "holidays": holidays,
        }

    def _repo(self, entity_type: str):
        if entity_type not in self.repos:
            raise ValidationError(f"Unsupported entity type '{entity_type}'.")
        return self.repos[entity_type]

    def list_entities(self, entity_type: str) -> list[dict[str, Any]]:
        return self._repo(entity_type).list_all()

    def get_entity(self, entity_type: str, entity_id: int) -> dict[str, Any] | None:
        return self._repo(entity_type).get_by_id(entity_id)

    def _apply_defaults_and_validate(self, entity_type: str, payload: dict[str, Any], is_create: bool) -> dict[str, Any]:
        data = dict(payload)
        valid_room_types = self.config.room_type_keys()

        if entity_type == "rooms" and "room_type" in data:
            if data["room_type"] not in valid_room_types:
                raise ValidationError(
                    f"Room type '{data['room_type']}' is not defined in config room_types: "
                    f"{sorted(valid_room_types)}"
                )
            if int(data.get("capacity", 1)) < 1:
                raise ValidationError("Room capacity must be at least 1.")

        if entity_type == "subjects":
            if is_create and "credits" in data:
                rule = self.config.credit_rule_for(float(data["credits"]))
                if rule:
                    data.setdefault("weekly_sessions", rule["default_weekly_sessions"])
                    data.setdefault("consecutive_slots", rule["default_consecutive_slots"])
                    data.setdefault("credit_weight", rule["weight"])
            if is_create:
                data.setdefault("allowed_room_types", [next(iter(sorted(valid_room_types)))])
                data.setdefault("preferred_room_codes", [])
                data.setdefault("min_room_capacity", 0)
            if "allowed_room_types" in data:
                invalid = [rt for rt in data["allowed_room_types"] if rt not in valid_room_types]
                if invalid:
                    raise ValidationError(
                        f"Subject references unknown room type(s): {invalid}. "
                        f"Allowed: {sorted(valid_room_types)}"
                    )
            if "weekly_sessions" in data and int(data["weekly_sessions"]) < 1:
                raise ValidationError("weekly_sessions must be >= 1.")
            if "consecutive_slots" in data and int(data["consecutive_slots"]) < 1:
                raise ValidationError("consecutive_slots must be >= 1.")

        if entity_type == "faculty" and is_create:
            fallback_daily = int(
                self.config.solver_defaults.get("default_max_daily_faculty_slots", 5)
            )
            data.setdefault("max_daily_slots", fallback_daily)
            data.setdefault("max_weekly_slots", fallback_daily * 4)
            data.setdefault("availability", [])
            data.setdefault("preferences", [])

        if entity_type == "time_grids":
            if is_create and (not data.get("days") or not data.get("slots")):
                raise ValidationError("Time grid requires non-empty 'days' and 'slots'.")

        if entity_type == "holidays" and is_create:
            data.setdefault("blocked_slots", [])

        return data

    def create_entity(self, actor: Actor, entity_type: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.rbac.require_permission(actor, "entity:write")
        cleaned = self._apply_defaults_and_validate(entity_type, payload, is_create=True)
        record = self._repo(entity_type).create(cleaned)
        self.audit.log(
            actor=actor,
            action="create",
            resource_type=entity_type,
            resource_id=record["id"],
            details={"code": record.get("code"), "name": record.get("name")},
        )
        return record

    def update_entity(
        self,
        actor: Actor,
        entity_type: str,
        entity_id: int,
        payload: dict[str, Any],
    ) -> dict[str, Any] | None:
        self.rbac.require_permission(actor, "entity:write")
        cleaned = self._apply_defaults_and_validate(entity_type, payload, is_create=False)
        record = self._repo(entity_type).update(entity_id, cleaned)
        if record is not None:
            self.audit.log(
                actor=actor,
                action="update",
                resource_type=entity_type,
                resource_id=entity_id,
                details={"fields": sorted(cleaned.keys())},
            )
        return record

    def delete_entity(self, actor: Actor, entity_type: str, entity_id: int) -> bool:
        self.rbac.require_permission(actor, "entity:write")
        deleted = self._repo(entity_type).delete(entity_id)
        if deleted:
            self.audit.log(
                actor=actor,
                action="delete",
                resource_type=entity_type,
                resource_id=entity_id,
            )
        return deleted
