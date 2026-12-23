"""Tests for Admin-only Room Availability & Maintenance Windows plugin."""

from __future__ import annotations

import io
import json
import unittest

from api import create_wsgi_app
from constraints import ConstraintContext, RoomMaintenanceConstraint
from schemas import (
    BatchSpec,
    DaySpec,
    FacultySpec,
    PlacementCandidate,
    RoomBlockSpec,
    RoomSpec,
    ScheduleProblem,
    SessionSpec,
    SlotSpec,
    TimeGridSpec,
)
from scheduler import TimetableSolver
from services import Actor, AppContainer, PermissionDeniedError, RoomBlockConflictError
from services.entity_service import ValidationError


def wsgi_call(app, method: str, path: str, body: dict | None = None, role: str = "admin", query: str = ""):
    payload = json.dumps(body).encode("utf-8") if body is not None else b""
    captured: dict = {}

    def start_response(status_line, headers):
        captured["status"] = int(status_line.split(" ", 1)[0])
        captured["headers"] = {k.lower(): v for k, v in headers}

    environ = {
        "REQUEST_METHOD": method,
        "PATH_INFO": path,
        "QUERY_STRING": query,
        "CONTENT_LENGTH": str(len(payload)),
        "CONTENT_TYPE": "application/json",
        "HTTP_X_ACTOR_ROLE": role,
        "HTTP_X_ACTOR_NAME": f"{role}_tester",
        "wsgi.input": io.BytesIO(payload),
    }
    raw = b"".join(app(environ, start_response))
    return captured["status"], json.loads(raw.decode("utf-8"))


class TestRoomMaintenanceWindows(unittest.TestCase):
    def setUp(self) -> None:
        self.container = AppContainer(database_url="sqlite:///:memory:")
        self.app = create_wsgi_app(self.container)
        self.admin = Actor("admin_u", "admin", "Admin")
        self.faculty = Actor("fac_u", "faculty", "Faculty")
        self.student = Actor("stu_u", "student", "Student")

        self.dept = self.container.entities.create_entity(
            self.admin, "departments", {"code": "CS", "name": "Computer Science"}
        )
        self.grid = self.container.time_grids.get_default()
        self.batch = self.container.entities.create_entity(
            self.admin,
            "batches",
            {
                "department_id": self.dept["id"],
                "code": "CS-1",
                "name": "CS Batch 1",
                "program": "BTech",
                "semester": "1",
                "student_count": 30,
                "time_grid_id": self.grid["id"],
            },
        )
        self.room = self.container.entities.create_entity(
            self.admin,
            "rooms",
            {
                "code": "LAB-1",
                "name": "Main Computer Lab",
                "building": "Tech",
                "floor": "1",
                "room_type": "computer_lab",
                "capacity": 40,
            },
        )
        self.prof = self.container.entities.create_entity(
            self.admin,
            "faculty",
            {
                "code": "F1",
                "name": "Dr. Lin",
                "department_id": self.dept["id"],
                "max_daily_slots": 4,
                "max_weekly_slots": 12,
            },
        )
        self.subject = self.container.entities.create_entity(
            self.admin,
            "subjects",
            {
                "code": "CS101L",
                "name": "Systems Lab",
                "department_id": self.dept["id"],
                "batch_id": self.batch["id"],
                "faculty_id": self.prof["id"],
                "credits": 2,
                "weekly_sessions": 1,
                "consecutive_slots": 1,
                "allowed_room_types": ["computer_lab"],
            },
        )

    def tearDown(self) -> None:
        self.container.close()

    def test_constraint_blocks_matching_room_day_and_period(self) -> None:
        grid = TimeGridSpec(
            id=1,
            code="g",
            name="G",
            days=(DaySpec("mon", "Monday", 0), DaySpec("tue", "Tuesday", 1)),
            slots=(
                SlotSpec(0, "P1", "09:00", "10:00", 60, False, "teaching"),
                SlotSpec(1, "P2", "10:00", "11:00", 60, False, "teaching"),
            ),
        )
        problem = ScheduleProblem(
            time_grid=grid,
            batches={1: BatchSpec(1, "B1", "B1", "BT", "1", 20, 1)},
            rooms={1: RoomSpec(1, "R1", "R1", "A", "1", "computer_lab", 30)},
            faculty={1: FacultySpec(1, "F1", "Prof", 1, 4, 8)},
            sessions=(SessionSpec("S1", 1, "CS1", "Lab", 1, 1, 1, 1, ("computer_lab",)),),
            room_blocks=(
                RoomBlockSpec(
                    id=99,
                    room_id=1,
                    reason_code="MAINTENANCE",
                    day_key="mon",
                    period_start=0,
                    period_end=0,
                    notes="Projector repair",
                ),
            ),
            feature_flags={"enable_room_blocks": True},
        )
        constraint = RoomMaintenanceConstraint()
        ctx = ConstraintContext(problem, [])
        session = problem.sessions[0]

        self.assertIsNotNone(constraint.check(session, PlacementCandidate("mon", (0,), 1), ctx))
        self.assertIsNone(constraint.check(session, PlacementCandidate("mon", (1,), 1), ctx))
        self.assertIsNone(constraint.check(session, PlacementCandidate("tue", (0,), 1), ctx))

    def test_blocked_room_slot_never_assigned_and_deactivating_restores_availability(self) -> None:
        # Block all days except Friday slot 7 in the only available lab room.
        created_blocks = []
        for day in ("mon", "tue", "wed", "thu"):
            res = self.container.room_blocks.create_block(
                self.admin,
                self.room["id"],
                {"day_key": day, "all_day": True, "reason_code": "MAINTENANCE", "notes": "Wiring"},
            )
            created_blocks.append(res["block"]["id"])
        res_fri = self.container.room_blocks.create_block(
            self.admin,
            self.room["id"],
            {"day_key": "fri", "period_start": 0, "period_end": 6, "reason_code": "EXAM"},
        )
        created_blocks.append(res_fri["block"]["id"])

        run1 = self.container.scheduling.generate_run(self.admin, label="During Blocks", status="published")
        self.assertEqual(len(run1["assignments"]), 1)
        placed = run1["assignments"][0]
        self.assertEqual(placed["day_key"], "fri")
        self.assertEqual(placed["slot_indices"], [7])

        # Adding a conflicting block on Friday slot 7 warns about the published run without mutating it.
        conflict_res = self.container.room_blocks.create_block(
            self.admin,
            self.room["id"],
            {"day_key": "fri", "period_start": 7, "period_end": 7, "reason_code": "EVENT"},
        )
        self.assertTrue(conflict_res["has_conflicts"])
        self.assertEqual(len(conflict_res["published_conflicts"]), 1)
        self.assertEqual(conflict_res["published_conflicts"][0]["session_id"], placed["session_id"])

        # Existing published snapshot remains immutable.
        reloaded_run1 = self.container.scheduling.get_run_detail(run1["id"])
        self.assertEqual(reloaded_run1["assignments"][0]["slot_indices"], [7])

        # Over-constrained run cannot assign the session while every slot is blocked.
        run2 = self.container.scheduling.generate_run(self.admin, label="Fully Blocked")
        self.assertTrue(run2["is_partial"])
        self.assertEqual(len(run2["assignments"]), 0)
        self.assertIn("room_maintenance", run2["unassigned"][0]["blocking_constraints"] if "unassigned" in run2 else run2["diagnostics"][0]["blocking_constraints"])

        # Soft-delete the Friday slot 7 block -> room becomes available again on the next run.
        deleted = self.container.room_blocks.delete_block(self.admin, conflict_res["block"]["id"])
        self.assertTrue(deleted["deleted"])
        self.assertFalse(deleted["block"]["is_active"])

        run3 = self.container.scheduling.generate_run(self.admin, label="After Deactivation")
        self.assertFalse(run3["is_partial"])
        self.assertEqual(run3["assignments"][0]["day_key"], "fri")
        self.assertEqual(run3["assignments"][0]["slot_indices"], [7])

    def test_overlapping_and_invalid_period_ranges_rejected(self) -> None:
        self.container.room_blocks.create_block(
            self.admin,
            self.room["id"],
            {"day_key": "mon", "period_start": 1, "period_end": 3, "reason_code": "MAINTENANCE"},
        )

        # Overlapping range
        with self.assertRaises(RoomBlockConflictError):
            self.container.room_blocks.create_block(
                self.admin,
                self.room["id"],
                {"day_key": "mon", "period_start": 2, "period_end": 4, "reason_code": "EXAM"},
            )

        # Inverted period range
        with self.assertRaises(ValidationError):
            self.container.room_blocks.create_block(
                self.admin,
                self.room["id"],
                {"day_key": "tue", "period_start": 4, "period_end": 1, "reason_code": "EXAM"},
            )

        # Unknown reason code (not in config)
        with self.assertRaises(ValidationError):
            self.container.room_blocks.create_block(
                self.admin,
                self.room["id"],
                {"day_key": "tue", "period_start": 0, "period_end": 1, "reason_code": "UNKNOWN"},
            )

        # Inverted date range
        with self.assertRaises(ValidationError):
            self.container.room_blocks.create_block(
                self.admin,
                self.room["id"],
                {"date_start": "2026-12-28", "date_end": "2026-12-20", "all_day": True, "reason_code": "EVENT"},
            )

        # Out-of-bounds period index
        with self.assertRaises(ValidationError):
            self.container.room_blocks.create_block(
                self.admin,
                self.room["id"],
                {"day_key": "wed", "period_start": 0, "period_end": 99, "reason_code": "EVENT"},
            )

    def test_api_rbac_enforces_admin_only_mutations(self) -> None:
        rid = self.room["id"]
        payload = {"day_of_week": "mon", "period_start": 0, "period_end": 1, "reason_code": "MAINTENANCE", "notes": "AC repair"}

        # Faculty and Student receive 403 on POST
        for role in ("faculty", "student"):
            st, _ = wsgi_call(self.app, "POST", f"/api/rooms/{rid}/blocks", body=payload, role=role)
            self.assertEqual(st, 403)

        # Admin succeeds on POST
        st, created = wsgi_call(self.app, "POST", f"/api/rooms/{rid}/blocks", body=payload, role="admin")
        self.assertEqual(st, 201)
        block_id = created["block"]["id"]

        # Overlapping POST returns 409
        st_dup, _ = wsgi_call(self.app, "POST", f"/api/rooms/{rid}/blocks", body=payload, role="admin")
        self.assertEqual(st_dup, 409)

        # GET succeeds for student/faculty/admin
        st_get, listed = wsgi_call(self.app, "GET", f"/api/rooms/{rid}/blocks", role="student")
        self.assertEqual(st_get, 200)
        self.assertEqual(len(listed["blocks"]), 1)

        # Non-admin receives 403 on PATCH and DELETE
        for role in ("faculty", "student"):
            st_p, _ = wsgi_call(self.app, "PATCH", f"/api/rooms/blocks/{block_id}", body={"notes": "hack"}, role=role)
            self.assertEqual(st_p, 403)
            st_d, _ = wsgi_call(self.app, "DELETE", f"/api/rooms/blocks/{block_id}", role=role)
            self.assertEqual(st_d, 403)

        # Admin PATCH updates block cleanly
        st_upd, updated = wsgi_call(self.app, "PATCH", f"/api/rooms/blocks/{block_id}", body={"notes": "Updated note"}, role="admin")
        self.assertEqual(st_upd, 200)
        self.assertEqual(updated["block"]["notes"], "Updated note")

        # Admin DELETE soft-deletes block
        st_del, deleted = wsgi_call(self.app, "DELETE", f"/api/rooms/blocks/{block_id}", role="admin")
        self.assertEqual(st_del, 200)
        self.assertTrue(deleted["deleted"])
        self.assertFalse(deleted["block"]["is_active"])

        # Default GET omits soft-deleted block; include_inactive=true reveals it
        _, active_only = wsgi_call(self.app, "GET", f"/api/rooms/{rid}/blocks", role="admin")
        self.assertEqual(len(active_only["blocks"]), 0)
        _, with_inactive = wsgi_call(self.app, "GET", f"/api/rooms/{rid}/blocks", query="include_inactive=true", role="admin")
        self.assertEqual(len(with_inactive["blocks"]), 1)

    def test_solver_core_signature_unchanged(self) -> None:
        import inspect
        sig = inspect.signature(TimetableSolver.solve)
        self.assertEqual(list(sig.parameters.keys()), ["self", "problem"])

    def test_service_layer_rbac_blocks_non_admin(self) -> None:
        with self.assertRaises(PermissionDeniedError):
            self.container.room_blocks.create_block(
                self.faculty,
                self.room["id"],
                {"day_key": "mon", "all_day": True, "reason_code": "EVENT"},
            )


if __name__ == "__main__":
    unittest.main()
