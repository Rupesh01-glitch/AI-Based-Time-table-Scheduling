"""Snapshot diff service comparing two immutable schedule_run versions."""

from __future__ import annotations

from typing import Any

from config import AppConfig
from db import ScheduleRunRepository

from .rbac_service import Actor, RBACService


class DiffService:
    """Computes added, removed, and moved sessions between two runs."""

    def __init__(self, config: AppConfig, rbac: RBACService, runs: ScheduleRunRepository) -> None:
        self.config = config
        self.rbac = rbac
        self.runs = runs

    def diff_runs(self, actor: Actor, base_run_id: int, target_run_id: int) -> dict[str, Any]:
        if not self.config.is_enabled("enable_run_diff", True):
            raise RuntimeError("Run diff feature flag is currently disabled.")
        self.rbac.require_permission(actor, "run:diff")

        base = self.runs.get_by_id(base_run_id)
        target = self.runs.get_by_id(target_run_id)
        if base is None:
            raise KeyError(f"Base run #{base_run_id} not found.")
        if target is None:
            raise KeyError(f"Target run #{target_run_id} not found.")

        base_map = {a["session_id"]: a for a in self.runs.get_assignments(base_run_id)}
        target_map = {a["session_id"]: a for a in self.runs.get_assignments(target_run_id)}

        added = []
        removed = []
        moved = []
        unchanged_count = 0

        all_ids = sorted(set(base_map.keys()) | set(target_map.keys()))
        for sid in all_ids:
            if sid not in base_map:
                added.append(target_map[sid])
            elif sid not in target_map:
                removed.append(base_map[sid])
            else:
                b = base_map[sid]
                t = target_map[sid]
                before_key = (b["day_key"], list(b["slot_indices"]), b["room_id"])
                after_key = (t["day_key"], list(t["slot_indices"]), t["room_id"])
                if before_key != after_key:
                    moved.append(
                        {
                            "session_id": sid,
                            "before": {
                                "day_key": b["day_key"],
                                "slot_indices": b["slot_indices"],
                                "room_id": b["room_id"],
                            },
                            "after": {
                                "day_key": t["day_key"],
                                "slot_indices": t["slot_indices"],
                                "room_id": t["room_id"],
                                "is_manual_override": t.get("is_manual_override", False),
                            },
                        }
                    )
                else:
                    unchanged_count += 1

        return {
            "base_run_id": base_run_id,
            "target_run_id": target_run_id,
            "input_hash_changed": base["input_hash"] != target["input_hash"],
            "config_version_changed": base["config_version"] != target["config_version"],
            "summary": {
                "added": len(added),
                "removed": len(removed),
                "moved": len(moved),
                "unchanged": unchanged_count,
            },
            "added": added,
            "removed": removed,
            "moved": moved,
        }
