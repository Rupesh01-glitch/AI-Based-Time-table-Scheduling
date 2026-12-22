"""CSV/JSON bulk import service with row-level validation reporting."""

from __future__ import annotations

import csv
import io
import json
from typing import Any

from .entity_service import EntityService
from .rbac_service import Actor, RBACService


class ImportService:
    """Imports structured entity rows from JSON or CSV without silent partial failures."""

    def __init__(self, rbac: RBACService, entities: EntityService) -> None:
        self.rbac = rbac
        self.entities = entities

    def import_records(
        self,
        actor: Actor,
        entity_type: str,
        records: list[dict[str, Any]],
    ) -> dict[str, Any]:
        self.rbac.require_permission(actor, "entity:write")
        created: list[dict[str, Any]] = []
        errors: list[dict[str, Any]] = []
        for idx, row in enumerate(records, start=1):
            try:
                created.append(self.entities.create_entity(actor, entity_type, row))
            except Exception as exc:  # noqa: BLE001 - report per-row errors explicitly
                errors.append({"row": idx, "error": str(exc), "data": row})
        return {
            "entity_type": entity_type,
            "imported_count": len(created),
            "error_count": len(errors),
            "created": created,
            "errors": errors,
        }

    def import_csv_text(self, actor: Actor, entity_type: str, csv_text: str) -> dict[str, Any]:
        reader = csv.DictReader(io.StringIO(csv_text))
        records: list[dict[str, Any]] = []
        for row in reader:
            parsed: dict[str, Any] = {}
            for key, value in row.items():
                if value is None or value == "":
                    continue
                if value.startswith("[") or value.startswith("{"):
                    parsed[key] = json.loads(value)
                elif key in {"capacity", "student_count", "department_id", "batch_id", "faculty_id", "weekly_sessions", "consecutive_slots", "max_daily_slots", "max_weekly_slots", "min_room_capacity"}:
                    parsed[key] = int(value)
                elif key in {"credits", "credit_weight"}:
                    parsed[key] = float(value)
                elif key in {"is_active", "is_default"}:
                    parsed[key] = value.lower() in {"true", "1", "yes"}
                else:
                    parsed[key] = value
            records.append(parsed)
        return self.import_records(actor, entity_type, records)
