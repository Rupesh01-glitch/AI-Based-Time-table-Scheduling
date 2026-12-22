"""Append-only audit logging service for entity edits, runs, overrides, and status changes."""

from __future__ import annotations

from typing import Any

from db import AuditRepository

from .rbac_service import Actor


class AuditService:
    """Records immutable audit events for traceable operational history."""

    def __init__(self, audit_repo: AuditRepository) -> None:
        self.audit_repo = audit_repo

    def log(
        self,
        actor: Actor,
        action: str,
        resource_type: str,
        resource_id: str | int,
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return self.audit_repo.create(
            {
                "actor": actor.username,
                "role_code": actor.role_code,
                "action": action,
                "resource_type": resource_type,
                "resource_id": str(resource_id),
                "details": details or {},
            }
        )

    def list_recent(self, limit: int = 100) -> list[dict[str, Any]]:
        return self.audit_repo.list_recent(limit=limit)
