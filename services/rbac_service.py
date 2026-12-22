"""Config- and DB-driven Role-Based Access Control (zero hardcoded role checks)."""

from __future__ import annotations

from dataclasses import dataclass

from config import AppConfig
from db import RoleRepository


class PermissionDeniedError(PermissionError):
    """Raised when an actor lacks a required permission."""


@dataclass(frozen=True)
class Actor:
    """Authenticated or selected caller identity attached to each request."""

    username: str
    role_code: str
    display_name: str = ""


class RBACService:
    """Resolves permissions strictly from the roles table seeded by config."""

    def __init__(self, role_repo: RoleRepository, config: AppConfig) -> None:
        self.role_repo = role_repo
        self.config = config

    def sync_roles_from_config(self, config: AppConfig | None = None) -> list[dict]:
        """Seed or update role-permission mappings from validated configuration."""
        active_cfg = config or self.config
        synced = []
        for role_code, role_def in active_cfg.rbac["roles"].items():
            synced.append(
                self.role_repo.upsert(
                    code=role_code,
                    label=role_def["label"],
                    description=role_def.get("description", ""),
                    permissions=list(role_def["permissions"]),
                )
            )
        return synced

    def list_roles(self) -> list[dict]:
        return self.role_repo.list_all()

    def get_permissions(self, role_code: str) -> set[str]:
        row = self.role_repo.get_by_field("code", role_code)
        if row is not None:
            return set(row["permissions"])
        cfg_role = self.config.rbac["roles"].get(role_code)
        return set(cfg_role["permissions"]) if cfg_role else set()

    def has_permission(self, actor: Actor, permission: str) -> bool:
        return permission in self.get_permissions(actor.role_code)

    def require_permission(self, actor: Actor, permission: str) -> None:
        if not self.has_permission(actor, permission):
            raise PermissionDeniedError(
                f"Role '{actor.role_code}' does not have required permission '{permission}'."
            )

    def default_actor(self) -> Actor:
        default_role = self.config.rbac["default_role"]
        return Actor(username="viewer", role_code=default_role, display_name="Guest Viewer")
