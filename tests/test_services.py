"""Service-layer tests covering RBAC, immutable runs, diffs, overrides, exports, and seeding."""

from __future__ import annotations

import unittest

from scripts.seed import seed_database
from services import Actor, AppContainer, PermissionDeniedError


class TestServices(unittest.TestCase):
    def setUp(self) -> None:
        self.container = AppContainer(database_url="sqlite:///:memory:")
        self.admin = Actor("admin_u", "admin", "Admin")
        self.faculty = Actor("fac_u", "faculty", "Faculty")
        self.student = Actor("stu_u", "student", "Student")
        self.seed_info = seed_database(self.container)

    def tearDown(self) -> None:
        self.container.close()

    def test_seed_generates_conflict_free_published_run(self) -> None:
        self.assertTrue(self.seed_info["seeded"])
        self.assertEqual(self.seed_info["unassigned_sessions"], 0)
        run = self.container.scheduling.get_run_detail(self.seed_info["initial_run_id"])
        self.assertIsNotNone(run)
        self.assertEqual(run["status"], "published")
        self.assertEqual(len(run["input_hash"]), 64)
        self.assertTrue(len(run["assignments"]) > 0)

    def test_rbac_blocks_unauthorized_mutations_via_config_permissions(self) -> None:
        with self.assertRaises(PermissionDeniedError):
            self.container.entities.create_entity(
                self.student, "departments", {"code": "ME", "name": "Mechanical"}
            )
        with self.assertRaises(PermissionDeniedError):
            self.container.scheduling.generate_run(self.faculty, label="Unauthorized")
        with self.assertRaises(PermissionDeniedError):
            self.container.scheduling.transition_status(
                self.faculty, self.seed_info["initial_run_id"], "archived"
            )

    def test_manual_override_validates_and_creates_immutable_revision(self) -> None:
        base_id = self.seed_info["initial_run_id"]
        base_run = self.container.scheduling.get_run_detail(base_id)
        assignments = base_run["assignments"]
        first = assignments[0]
        second = assignments[1]

        # Moving first onto second's exact slot & room causes a conflict.
        bad = self.container.overrides.validate_move(
            actor=self.faculty,
            run_id=base_id,
            session_id=first["session_id"],
            target_day_key=second["day_key"],
            target_slot_indices=second["slot_indices"],
            target_room_id=second["room_id"],
        )
        self.assertFalse(bad["valid"])
        self.assertTrue(len(bad["conflicts"]) >= 1)

        # Find two compatible single-slot theory assignments to swap cleanly.
        single_theory = [a for a in assignments if len(a["slot_indices"]) == 1]
        a1, a2 = single_theory[0], single_theory[1]
        # Swap a1 and a2 only if valid; otherwise search for a valid swap pair.
        saved = None
        for i in range(len(single_theory)):
            for j in range(i + 1, len(single_theory)):
                x, y = single_theory[i], single_theory[j]
                res = self.container.overrides.save_override_revision(
                    actor=self.admin,
                    run_id=base_id,
                    session_id=x["session_id"],
                    target_day_key=y["day_key"],
                    target_slot_indices=y["slot_indices"],
                    target_room_id=y["room_id"],
                    swap_with_session_id=y["session_id"],
                )
                if res["saved"]:
                    saved = res["run"]
                    break
            if saved is not None:
                break

        self.assertIsNotNone(saved)
        self.assertNotEqual(saved["id"], base_id)
        self.assertEqual(saved["parent_run_id"], base_id)
        self.assertEqual(saved["status"], "draft")

        # Diff detects exact moved sessions while leaving base run untouched.
        diff = self.container.diffs.diff_runs(self.admin, base_id, saved["id"])
        self.assertEqual(diff["summary"]["moved"], 2)
        self.assertFalse(diff["input_hash_changed"])

    def test_exporters_render_all_enabled_formats(self) -> None:
        run_detail = self.container.scheduling.get_run_detail(self.seed_info["initial_run_id"])
        available = self.container.exporter_registry.list_available(self.container.config)
        format_ids = {item["format_id"] for item in available}
        self.assertTrue({"csv", "json", "ical", "print_html"}.issubset(format_ids))

        csv_out = self.container.exporter_registry.get("csv", self.container.config).export(run_detail)
        self.assertIn(b"session_id,day_key", csv_out.content)

        ical_out = self.container.exporter_registry.get("ical", self.container.config).export(run_detail)
        self.assertIn(b"BEGIN:VCALENDAR", ical_out.content)

        html_out = self.container.exporter_registry.get("print_html", self.container.config).export(run_detail)
        self.assertIn(b"<table>", html_out.content)


if __name__ == "__main__":
    unittest.main()
