"""Orchestration service generating and managing immutable schedule_run snapshots."""

from __future__ import annotations

from typing import Any

from config import AppConfig
from db import (
    BatchRepository,
    FacultyRepository,
    HolidayRepository,
    RoomBlockRepository,
    RoomRepository,
    ScheduleRunRepository,
    SubjectRepository,
    TimeGridRepository,
)
from schemas import (
    BatchSpec,
    DaySpec,
    FacultySpec,
    HolidaySpec,
    RoomBlockSpec,
    RoomSpec,
    ScheduleProblem,
    SessionSpec,
    SlotSpec,
    TimeGridSpec,
    compute_input_hash,
)
from scheduler import TimetableSolver

from .audit_service import AuditService
from .rbac_service import Actor, RBACService


class SchedulingService:
    """Translates DB records into ScheduleProblem DTOs and persists versioned runs."""

    def __init__(
        self,
        config: AppConfig,
        rbac: RBACService,
        audit: AuditService,
        solver: TimetableSolver,
        runs: ScheduleRunRepository,
        time_grids: TimeGridRepository,
        batches: BatchRepository,
        rooms: RoomRepository,
        faculty: FacultyRepository,
        subjects: SubjectRepository,
        holidays: HolidayRepository,
        room_blocks: RoomBlockRepository | None = None,
    ) -> None:
        self.config = config
        self.rbac = rbac
        self.audit = audit
        self.solver = solver
        self.runs = runs
        self.time_grids = time_grids
        self.batches = batches
        self.rooms = rooms
        self.faculty = faculty
        self.subjects = subjects
        self.holidays = holidays
        self.room_blocks = room_blocks

    def build_problem(
        self,
        time_grid_id: int | None = None,
        batch_ids: list[int] | None = None,
        config_override: AppConfig | None = None,
    ) -> tuple[ScheduleProblem, int]:
        """Build a normalized ScheduleProblem snapshot from DB tables and active config."""
        cfg = config_override or self.config
        grid_row = (
            self.time_grids.get_by_id(time_grid_id)
            if time_grid_id is not None
            else self.time_grids.get_default()
        )
        if grid_row is None:
            raise ValueError("No time grid template exists. Create or seed a time grid first.")

        grid_spec = TimeGridSpec(
            id=int(grid_row["id"]),
            code=grid_row["code"],
            name=grid_row["name"],
            days=tuple(DaySpec(**d) for d in grid_row["days"]),
            slots=tuple(SlotSpec(**s) for s in grid_row["slots"]),
        )

        selected_batches = self.batches.list_all()
        if batch_ids:
            allowed = {int(bid) for bid in batch_ids}
            selected_batches = [b for b in selected_batches if int(b["id"]) in allowed]
        batch_specs = {
            int(b["id"]): BatchSpec(
                id=int(b["id"]),
                code=b["code"],
                name=b["name"],
                program=b["program"],
                semester=str(b["semester"]),
                student_count=int(b["student_count"]),
                department_id=int(b["department_id"]),
            )
            for b in selected_batches
        }

        room_specs = {
            int(r["id"]): RoomSpec(
                id=int(r["id"]),
                code=r["code"],
                name=r["name"],
                building=r["building"],
                floor=str(r["floor"]),
                room_type=r["room_type"],
                capacity=int(r["capacity"]),
                features=tuple(r.get("features", ())),
                is_active=bool(r.get("is_active", True)),
            )
            for r in self.rooms.list_all()
        }

        faculty_specs = {
            int(f["id"]): FacultySpec(
                id=int(f["id"]),
                code=f["code"],
                name=f["name"],
                department_id=int(f["department_id"]),
                max_daily_slots=int(f["max_daily_slots"]),
                max_weekly_slots=int(f["max_weekly_slots"]),
                unavailable=tuple(f.get("availability", ())),
                preferences=tuple(f.get("preferences", ())),
            )
            for f in self.faculty.list_all()
        }

        all_subjects = self.subjects.list_all()
        sessions: list[SessionSpec] = []
        for subj in all_subjects:
            if int(subj["batch_id"]) not in batch_specs:
                continue
            weekly = int(subj["weekly_sessions"])
            for num in range(1, weekly + 1):
                sessions.append(
                    SessionSpec(
                        session_id=f"{subj['code']}_B{subj['batch_id']}_S{num}",
                        subject_id=int(subj["id"]),
                        subject_code=subj["code"],
                        subject_name=subj["name"],
                        batch_id=int(subj["batch_id"]),
                        faculty_id=int(subj["faculty_id"]),
                        session_number=num,
                        consecutive_slots=int(subj["consecutive_slots"]),
                        allowed_room_types=tuple(subj.get("allowed_room_types", ())),
                        preferred_room_codes=tuple(subj.get("preferred_room_codes", ())),
                        min_room_capacity=int(subj.get("min_room_capacity", 0)),
                        credit_weight=float(subj.get("credit_weight", 1.0)),
                        metadata=dict(subj.get("metadata", {})),
                    )
                )

        holiday_specs = tuple(
            HolidaySpec(
                name=h["name"],
                day_key=h.get("day_key"),
                holiday_date=h.get("holiday_date"),
                blocked_slots=tuple(h.get("blocked_slots", ())),
            )
            for h in self.holidays.list_for_grid(grid_spec.id)
        )

        room_block_specs: tuple[RoomBlockSpec, ...] = ()
        if self.room_blocks is not None:
            room_block_specs = tuple(
                RoomBlockSpec(
                    id=int(rb["id"]),
                    room_id=int(rb["room_id"]),
                    reason_code=str(rb["reason_code"]),
                    day_key=rb.get("day_key"),
                    date_start=rb.get("date_start"),
                    date_end=rb.get("date_end"),
                    period_start=(
                        int(rb["period_start"]) if rb.get("period_start") is not None else None
                    ),
                    period_end=(
                        int(rb["period_end"]) if rb.get("period_end") is not None else None
                    ),
                    all_day=bool(rb.get("all_day", False)),
                    notes=str(rb.get("notes", "")),
                    is_active=bool(rb.get("is_active", True)),
                )
                for rb in self.room_blocks.list_active()
            )

        problem = ScheduleProblem(
            time_grid=grid_spec,
            batches=batch_specs,
            rooms=room_specs,
            faculty=faculty_specs,
            sessions=tuple(sessions),
            holidays=holiday_specs,
            room_blocks=room_block_specs,
            config_version=cfg.config_version,
            constraint_config=cfg.constraints,
            feature_flags=cfg.feature_flags,
            solver_defaults=cfg.solver_defaults,
        )
        return problem, grid_spec.id

    def generate_run(
        self,
        actor: Actor,
        label: str | None = None,
        time_grid_id: int | None = None,
        batch_ids: list[int] | None = None,
        status: str = "draft",
    ) -> dict[str, Any]:
        """Solve the active scheduling problem and persist an immutable schedule_run."""
        self.rbac.require_permission(actor, "run:generate")
        if status not in self.config.run_statuses:
            raise ValueError(f"Unsupported run status '{status}'.")
        if status == "published":
            self.rbac.require_permission(actor, "run:publish")

        problem, resolved_grid_id = self.build_problem(
            time_grid_id=time_grid_id,
            batch_ids=batch_ids,
        )
        input_hash = compute_input_hash(problem)
        result = self.solver.solve(problem)

        run_label = label or f"Run ({problem.time_grid.code})"
        run_row = self.runs.create_with_assignments(
            run_data={
                "label": run_label,
                "time_grid_id": resolved_grid_id,
                "parent_run_id": None,
                "config_version": problem.config_version,
                "input_hash": input_hash,
                "status": status,
                "is_partial": result.is_partial,
                "objective_score": result.objective_score,
                "stats": result.stats,
                "diagnostics": [d.to_dict() for d in result.unassigned],
                "input_snapshot": problem.to_canonical_dict(),
                "created_by": actor.username,
            },
            assignments=[a.to_dict() for a in result.assignments],
        )
        self.audit.log(
            actor=actor,
            action="run:generate",
            resource_type="schedule_runs",
            resource_id=run_row["id"],
            details={
                "input_hash": input_hash[:12],
                "is_partial": result.is_partial,
                "placed": result.stats["placed_sessions"],
                "unassigned": result.stats["unassigned_sessions"],
            },
        )
        return self.get_run_detail(run_row["id"])  # type: ignore[return-value]

    def list_runs(self, status: str | None = None) -> list[dict[str, Any]]:
        rows = self.runs.list_runs(status=status)
        summaries: list[dict[str, Any]] = []
        for row in rows:
            # Strip large input snapshot from list view while preserving additive contract.
            summary = {k: v for k, v in row.items() if k != "input_snapshot"}
            summaries.append(summary)
        return summaries

    def get_run_detail(self, run_id: int) -> dict[str, Any] | None:
        run_row = self.runs.get_by_id(run_id)
        if run_row is None:
            return None
        snapshot = run_row["input_snapshot"]
        session_map = {s["session_id"]: s for s in snapshot["sessions"]}
        batch_map = snapshot["batches"]
        faculty_map = snapshot["faculty"]
        room_map = snapshot["rooms"]
        slot_map = {s["index"]: s for s in snapshot["time_grid"]["slots"]}

        raw_assignments = self.runs.get_assignments(run_id)
        enriched: list[dict[str, Any]] = []
        for asgn in raw_assignments:
            sess = session_map.get(asgn["session_id"], {})
            batch = batch_map.get(str(asgn["batch_id"]), {})
            fac = faculty_map.get(str(asgn["faculty_id"]), {})
            room = room_map.get(str(asgn["room_id"]), {})
            slot_indices = asgn["slot_indices"]
            first_slot = slot_map.get(slot_indices[0], {}) if slot_indices else {}
            last_slot = slot_map.get(slot_indices[-1], {}) if slot_indices else {}
            enriched.append(
                {
                    **asgn,
                    "subject_code": sess.get("subject_code", ""),
                    "subject_name": sess.get("subject_name", ""),
                    "consecutive_slots": sess.get("consecutive_slots", len(slot_indices)),
                    "batch_code": batch.get("code", ""),
                    "batch_name": batch.get("name", ""),
                    "faculty_code": fac.get("code", ""),
                    "faculty_name": fac.get("name", ""),
                    "room_code": room.get("code", ""),
                    "room_name": room.get("name", ""),
                    "room_type": room.get("room_type", ""),
                    "building": room.get("building", ""),
                    "start_time": first_slot.get("start_time", ""),
                    "end_time": last_slot.get("end_time", ""),
                    "slot_labels": [slot_map.get(i, {}).get("label", f"S{i}") for i in slot_indices],
                }
            )

        out = {k: v for k, v in run_row.items() if k != "input_snapshot"}
        out["time_grid"] = snapshot["time_grid"]
        out["batches"] = list(batch_map.values())
        out["faculty"] = list(faculty_map.values())
        out["rooms"] = list(room_map.values())
        out["assignments"] = enriched
        out["holidays"] = snapshot.get("holidays", [])
        out["room_blocks"] = snapshot.get("room_blocks", [])
        return out

    def transition_status(self, actor: Actor, run_id: int, target_status: str) -> dict[str, Any]:
        if target_status not in self.config.run_statuses:
            raise ValueError(
                f"Invalid status '{target_status}'. Allowed: {self.config.run_statuses}"
            )
        if target_status == "published":
            self.rbac.require_permission(actor, "run:publish")
        elif target_status == "archived":
            self.rbac.require_permission(actor, "run:archive")
        else:
            self.rbac.require_permission(actor, "run:generate")

        existing = self.runs.get_by_id(run_id)
        if existing is None:
            raise KeyError(f"Schedule run #{run_id} not found.")
        updated = self.runs.update_status(run_id, target_status)
        assert updated is not None
        self.audit.log(
            actor=actor,
            action=f"run:{target_status}",
            resource_type="schedule_runs",
            resource_id=run_id,
            details={"from": existing["status"], "to": target_status},
        )
        return self.get_run_detail(run_id)  # type: ignore[return-value]
