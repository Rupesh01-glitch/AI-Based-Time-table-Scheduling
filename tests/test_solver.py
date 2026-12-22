"""Fixture-based solver tests: feasible, over-constrained, and soft tie-break cases."""

from __future__ import annotations

import unittest

from schemas import (
    BatchSpec,
    DaySpec,
    FacultySpec,
    HolidaySpec,
    RoomSpec,
    ScheduleProblem,
    SessionSpec,
    SlotSpec,
    TimeGridSpec,
)
from scheduler import TimetableSolver


def base_grid() -> TimeGridSpec:
    return TimeGridSpec(
        id=1,
        code="mini_grid",
        name="Mini 3-Day Grid",
        days=(
            DaySpec("mon", "Monday", 0),
            DaySpec("tue", "Tuesday", 1),
            DaySpec("wed", "Wednesday", 2),
        ),
        slots=(
            SlotSpec(0, "P1", "09:00", "10:00", 60, False, "teaching"),
            SlotSpec(1, "P2", "10:00", "11:00", 60, False, "teaching"),
            SlotSpec(2, "Break", "11:00", "11:30", 30, True, "break"),
            SlotSpec(3, "P3", "11:30", "12:30", 60, False, "teaching"),
        ),
    )


class TestTimetableSolver(unittest.TestCase):
    def setUp(self) -> None:
        self.solver = TimetableSolver()

    def test_feasible_fixture_places_all_sessions_conflict_free(self) -> None:
        problem = ScheduleProblem(
            time_grid=base_grid(),
            batches={
                1: BatchSpec(1, "CS1", "CS Sem 1", "BTech CS", "1", 40, 1),
                2: BatchSpec(2, "CS2", "CS Sem 2", "BTech CS", "2", 30, 1),
            },
            rooms={
                1: RoomSpec(1, "LH1", "Lecture 1", "Main", "1", "lecture_hall", 60),
                2: RoomSpec(2, "CL1", "Comp Lab 1", "Tech", "2", "computer_lab", 40),
            },
            faculty={
                1: FacultySpec(1, "F1", "Dr. Rao", 1, 4, 10),
                2: FacultySpec(2, "F2", "Dr. Sen", 1, 4, 10),
            },
            sessions=(
                SessionSpec("S1", 1, "CS101", "DSA", 1, 1, 1, 1, ("lecture_hall",)),
                SessionSpec("S2", 1, "CS101", "DSA", 1, 1, 2, 1, ("lecture_hall",)),
                SessionSpec("S3", 2, "CS102L", "DSA Lab", 1, 1, 1, 2, ("computer_lab",)),
                SessionSpec("S4", 3, "CS201", "OS", 2, 2, 1, 1, ("lecture_hall",)),
            ),
            holidays=(HolidaySpec("Mid-week maintenance", day_key="wed", blocked_slots=(3,)),),
            feature_flags={"enable_soft_optimization": True, "enable_travel_buffer": True, "allow_partial_runs": True},
        )
        result = self.solver.solve(problem)
        self.assertFalse(result.is_partial)
        self.assertEqual(len(result.assignments), 4)
        self.assertEqual(len(result.unassigned), 0)
        self.assertEqual(self.solver.validate_assignments(problem, list(result.assignments)), [])

        # Lab occupies 2 contiguous slots (0, 1) rather than crossing break slot 2.
        lab_asgn = next(a for a in result.assignments if a.session_id == "S3")
        self.assertEqual(lab_asgn.slot_indices, (0, 1))
        self.assertEqual(lab_asgn.room_id, 2)

    def test_over_constrained_fixture_returns_partial_and_explanations(self) -> None:
        problem = ScheduleProblem(
            time_grid=base_grid(),
            batches={1: BatchSpec(1, "CS1", "CS Sem 1", "BTech CS", "1", 50, 1)},
            rooms={
                1: RoomSpec(1, "SMALL_LAB", "Tiny Lab", "Tech", "1", "computer_lab", 20),
                2: RoomSpec(2, "LH1", "Lecture 1", "Main", "1", "lecture_hall", 60),
            },
            faculty={1: FacultySpec(1, "F1", "Dr. Rao", 1, 4, 10)},
            sessions=(
                SessionSpec("THEORY_1", 1, "CS101", "Theory", 1, 1, 1, 1, ("lecture_hall",)),
                # Requires computer_lab with batch size 50, but only lab has capacity 20.
                SessionSpec("LAB_FAIL", 2, "CS102L", "Big Lab", 1, 1, 1, 1, ("computer_lab",)),
            ),
            feature_flags={"enable_soft_optimization": True, "allow_partial_runs": True},
        )
        result = self.solver.solve(problem)
        self.assertTrue(result.is_partial)
        self.assertEqual(len(result.assignments), 1)
        self.assertEqual(len(result.unassigned), 1)

        diag = result.unassigned[0]
        self.assertEqual(diag.session_id, "LAB_FAIL")
        # Explanation should pinpoint room_type_match and/or room_capacity blocking placement.
        self.assertTrue(
            "room_type_match" in diag.blocking_constraints
            or "room_capacity" in diag.blocking_constraints
        )
        self.assertTrue(len(diag.sample_conflicts) >= 1)

    def test_soft_constraint_tie_break_honors_faculty_preference_and_room(self) -> None:
        problem = ScheduleProblem(
            time_grid=base_grid(),
            batches={1: BatchSpec(1, "CS1", "CS Sem 1", "BTech CS", "1", 30, 1)},
            rooms={
                1: RoomSpec(1, "R1", "Room 1", "Main", "1", "lecture_hall", 40),
                2: RoomSpec(2, "R2", "Room 2", "Main", "1", "lecture_hall", 40),
            },
            faculty={
                1: FacultySpec(
                    id=1,
                    code="F1",
                    name="Dr. Pref",
                    department_id=1,
                    max_daily_slots=4,
                    max_weekly_slots=10,
                    preferences=({"day_key": "tue", "slot_indices": [3], "score": 5.0},),
                ),
            },
            sessions=(
                SessionSpec(
                    "S1",
                    1,
                    "CS101",
                    "Algorithms",
                    1,
                    1,
                    1,
                    1,
                    ("lecture_hall",),
                    preferred_room_codes=("R2",),
                ),
            ),
            feature_flags={"enable_soft_optimization": True},
        )
        result = self.solver.solve(problem)
        self.assertEqual(len(result.assignments), 1)
        asgn = result.assignments[0]
        self.assertEqual(asgn.day_key, "tue")
        self.assertEqual(asgn.slot_indices, (3,))
        self.assertEqual(asgn.room_id, 2)


if __name__ == "__main__":
    unittest.main()
