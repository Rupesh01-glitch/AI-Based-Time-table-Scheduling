"""Manual move/swap validation and immutable revision creation."""

from __future__ import annotations

from typing import Any

from config import AppConfig
from db import ScheduleRunRepository
from schemas import Assignment, ScheduleProblem
from scheduler import TimetableSolver

from .audit_service import AuditService
from .rbac_service import Actor, RBACService
from .scheduling_service import SchedulingService


class OverrideService:
    """Validates drag/swap edits against the run's snapshot and creates new draft revisions."""

    def __init__(
        self,
        config: AppConfig,
        rbac: RBACService,
        audit: AuditService,
        solver: TimetableSolver,
        runs: ScheduleRunRepository,
        scheduling: SchedulingService,
    ) -> None:
        self.config = config
        self.rbac = rbac
        self.audit = audit
        self.solver = solver
        self.runs = runs
        self.scheduling = scheduling

    def _apply_proposed_change(
        self,
        raw_assignments: list[dict[str, Any]],
        session_id: str,
        target_day_key: str,
        target_slot_indices: list[int],
        target_room_id: int | None = None,
        swap_with_session_id: str | None = None,
    ) -> tuple[list[Assignment], set[str]]:
        by_id = {a["session_id"]: dict(a) for a in raw_assignments}
        if session_id not in by_id:
            raise KeyError(f"Session '{session_id}' not found in run assignments.")

        source = by_id[session_id]
        old_day = source["day_key"]
        old_slots = list(source["slot_indices"])
        old_room = int(source["room_id"])

        touched = {session_id}
        source["day_key"] = target_day_key
        source["slot_indices"] = sorted(int(i) for i in target_slot_indices)
        source["room_id"] = int(target_room_id) if target_room_id is not None else old_room
        source["is_manual_override"] = True

        if swap_with_session_id:
            if swap_with_session_id not in by_id:
                raise KeyError(f"Swap target session '{swap_with_session_id}' not found in run.")
            target = by_id[swap_with_session_id]
            target["day_key"] = old_day
            target["slot_indices"] = old_slots
            target["room_id"] = old_room
            target["is_manual_override"] = True
            touched.add(swap_with_session_id)

        proposed = [
            Assignment(
                session_id=item["session_id"],
                subject_id=int(item["subject_id"]),
                batch_id=int(item["batch_id"]),
                faculty_id=int(item["faculty_id"]),
                room_id=int(item["room_id"]),
                day_key=item["day_key"],
                slot_indices=tuple(item["slot_indices"]),
                soft_score=float(item.get("soft_score", 0.0)),
                is_manual_override=bool(item.get("is_manual_override", False)),
                metadata=dict(item.get("metadata", {})),
            )
            for item in by_id.values()
        ]
        return proposed, touched

    def validate_move(
        self,
        actor: Actor,
        run_id: int,
        session_id: str,
        target_day_key: str,
        target_slot_indices: list[int],
        target_room_id: int | None = None,
        swap_with_session_id: str | None = None,
    ) -> dict[str, Any]:
        """Dry-run validate a move or swap before persisting anything."""
        self.rbac.require_permission(actor, "override:validate")
        run_row = self.runs.get_by_id(run_id)
        if run_row is None:
            raise KeyError(f"Schedule run #{run_id} not found.")

        problem = ScheduleProblem.from_canonical_dict(run_row["input_snapshot"])
        raw_assignments = self.runs.get_assignments(run_id)
        proposed, touched = self._apply_proposed_change(
            raw_assignments=raw_assignments,
            session_id=session_id,
            target_day_key=target_day_key,
            target_slot_indices=target_slot_indices,
            target_room_id=target_room_id,
            swap_with_session_id=swap_with_session_id,
        )
        conflicts = self.solver.validate_assignments(problem, proposed)
        relevant = [c.to_dict() for c in conflicts]
        return {
            "valid": len(relevant) == 0,
            "touched_sessions": sorted(touched),
            "conflicts": relevant,
            "proposed_assignments": [a.to_dict() for a in proposed if a.session_id in touched],
        }

    def save_override_revision(
        self,
        actor: Actor,
        run_id: int,
        session_id: str,
        target_day_key: str,
        target_slot_indices: list[int],
        target_room_id: int | None = None,
        swap_with_session_id: str | None = None,
        label: str | None = None,
    ) -> dict[str, Any]:
        """Save a conflict-free manual edit as a NEW immutable draft schedule_run snapshot."""
        if not self.config.is_enabled("enable_manual_swap", True):
            raise RuntimeError("Manual swap/override feature flag is currently disabled.")
        self.rbac.require_permission(actor, "override:save")

        run_row = self.runs.get_by_id(run_id)
        if run_row is None:
            raise KeyError(f"Schedule run #{run_id} not found.")

        problem = ScheduleProblem.from_canonical_dict(run_row["input_snapshot"])
        raw_assignments = self.runs.get_assignments(run_id)
        proposed, touched = self._apply_proposed_change(
            raw_assignments=raw_assignments,
            session_id=session_id,
            target_day_key=target_day_key,
            target_slot_indices=target_slot_indices,
            target_room_id=target_room_id,
            swap_with_session_id=swap_with_session_id,
        )
        conflicts = self.solver.validate_assignments(problem, proposed)
        if conflicts:
            return {
                "saved": False,
                "conflicts": [c.to_dict() for c in conflicts],
                "run": None,
            }

        stats = dict(run_row.get("stats", {}))
        stats["manual_override_count"] = sum(1 for a in proposed if a.is_manual_override)
        stats["parent_run_id"] = run_id

        new_label = label or f"{run_row['label']} (rev from #{run_id})"
        new_run = self.runs.create_with_assignments(
            run_data={
                "label": new_label,
                "time_grid_id": run_row["time_grid_id"],
                "parent_run_id": run_id,
                "config_version": run_row["config_version"],
                "input_hash": run_row["input_hash"],
                "status": "draft",
                "is_partial": run_row["is_partial"],
                "objective_score": round(sum(a.soft_score for a in proposed), 4),
                "stats": stats,
                "diagnostics": run_row["diagnostics"],
                "input_snapshot": run_row["input_snapshot"],
                "created_by": actor.username,
            },
            assignments=[a.to_dict() for a in proposed],
        )
        self.audit.log(
            actor=actor,
            action="override:save",
            resource_type="schedule_runs",
            resource_id=new_run["id"],
            details={
                "parent_run_id": run_id,
                "touched_sessions": sorted(touched),
                "swap_with": swap_with_session_id,
            },
        )
        return {
            "saved": True,
            "conflicts": [],
            "run": self.scheduling.get_run_detail(new_run["id"]),
        }
