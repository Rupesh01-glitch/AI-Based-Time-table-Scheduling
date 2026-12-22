"""Independent unit tests for every built-in hard and soft constraint."""

from __future__ import annotations

import unittest

from constraints import (
    BatchClashConstraint,
    BatchCompactnessConstraint,
    ConsecutiveBlockConstraint,
    ConstraintContext,
    ConstraintRegistry,
    FacultyAvailabilityConstraint,
    FacultyClashConstraint,
    FacultySlotPreferenceConstraint,
    HardConstraint,
    HolidayCalendarConstraint,
    MaxDailyFacultyLoadConstraint,
    PreferredRoomMatchConstraint,
    RoomCapacityConstraint,
    RoomClashConstraint,
    RoomTypeMatchConstraint,
    SubjectDaySpreadConstraint,
    TravelBufferConstraint,
)
from schemas import (
    Assignment,
    BatchSpec,
    ConflictDetail,
    DaySpec,
    FacultySpec,
    HolidaySpec,
    PlacementCandidate,
    RoomSpec,
    ScheduleProblem,
    SessionSpec,
    SlotSpec,
    TimeGridSpec,
)


def make_problem(
    holidays: tuple[HolidaySpec, ...] = (),
    faculty_unavailable: tuple[dict, ...] = (),
    faculty_prefs: tuple[dict, ...] = (),
    max_daily_slots: int = 4,
    feature_flags: dict | None = None,
) -> ScheduleProblem:
    grid = TimeGridSpec(
        id=1,
        code="test_grid",
        name="Test Grid",
        days=(
            DaySpec("mon", "Monday", 0),
            DaySpec("tue", "Tuesday", 1),
        ),
        slots=(
            SlotSpec(0, "P1", "09:00", "10:00", 60, False, "teaching"),
            SlotSpec(1, "P2", "10:00", "11:00", 60, False, "teaching"),
            SlotSpec(2, "Break", "11:00", "11:30", 30, True, "break"),
            SlotSpec(3, "P3", "11:30", "12:30", 60, False, "teaching"),
            SlotSpec(4, "P4", "12:30", "13:30", 60, False, "teaching"),
        ),
    )
    return ScheduleProblem(
        time_grid=grid,
        batches={
            1: BatchSpec(1, "B1", "Batch 1", "BTech", "S1", 40, 1),
            2: BatchSpec(2, "B2", "Batch 2", "BTech", "S1", 25, 1),
        },
        rooms={
            1: RoomSpec(1, "R101", "Room 101", "BlockA", "1", "lecture_hall", 50),
            2: RoomSpec(2, "L201", "Lab 201", "BlockB", "2", "computer_lab", 30),
        },
        faculty={
            1: FacultySpec(
                id=1,
                code="F1",
                name="Prof A",
                department_id=1,
                max_daily_slots=max_daily_slots,
                max_weekly_slots=12,
                unavailable=faculty_unavailable,
                preferences=faculty_prefs,
            ),
            2: FacultySpec(2, "F2", "Prof B", 1, 4, 12),
        },
        sessions=(),
        holidays=holidays,
        feature_flags=feature_flags or {"enable_soft_optimization": True, "enable_travel_buffer": True},
    )


def make_session(**overrides) -> SessionSpec:
    data = {
        "session_id": "CS101_1",
        "subject_id": 101,
        "subject_code": "CS101",
        "subject_name": "Algorithms",
        "batch_id": 1,
        "faculty_id": 1,
        "session_number": 1,
        "consecutive_slots": 1,
        "allowed_room_types": ("lecture_hall",),
        "preferred_room_codes": ("R101",),
        "min_room_capacity": 0,
    }
    data.update(overrides)
    return SessionSpec(**data)


class TestHardConstraints(unittest.TestCase):
    def test_faculty_clash(self) -> None:
        problem = make_problem()
        existing = [Assignment("OLD_1", 99, 2, 1, 2, "mon", (0,))]
        ctx = ConstraintContext(problem, existing)
        rule = FacultyClashConstraint()
        self.assertIsNotNone(rule.check(make_session(), PlacementCandidate("mon", (0,), 1), ctx))
        self.assertIsNone(rule.check(make_session(), PlacementCandidate("mon", (1,), 1), ctx))

    def test_batch_clash(self) -> None:
        problem = make_problem()
        existing = [Assignment("OLD_1", 99, 1, 2, 2, "mon", (0,))]
        ctx = ConstraintContext(problem, existing)
        rule = BatchClashConstraint()
        self.assertIsNotNone(rule.check(make_session(), PlacementCandidate("mon", (0,), 1), ctx))
        self.assertIsNone(rule.check(make_session(), PlacementCandidate("tue", (0,), 1), ctx))

    def test_room_clash(self) -> None:
        problem = make_problem()
        existing = [Assignment("OLD_1", 99, 2, 2, 1, "mon", (0,))]
        ctx = ConstraintContext(problem, existing)
        rule = RoomClashConstraint()
        self.assertIsNotNone(rule.check(make_session(), PlacementCandidate("mon", (0,), 1), ctx))
        self.assertIsNone(rule.check(make_session(), PlacementCandidate("mon", (1,), 1), ctx))

    def test_room_type_match(self) -> None:
        problem = make_problem()
        ctx = ConstraintContext(problem, [])
        rule = RoomTypeMatchConstraint()
        session = make_session(allowed_room_types=("computer_lab",))
        self.assertIsNotNone(rule.check(session, PlacementCandidate("mon", (0,), 1), ctx))
        self.assertIsNone(rule.check(session, PlacementCandidate("mon", (0,), 2), ctx))

    def test_room_capacity(self) -> None:
        problem = make_problem()
        ctx = ConstraintContext(problem, [])
        rule = RoomCapacityConstraint()
        # Batch 1 has 40 students; Room 2 has capacity 30
        self.assertIsNotNone(rule.check(make_session(batch_id=1), PlacementCandidate("mon", (0,), 2), ctx))
        self.assertIsNone(rule.check(make_session(batch_id=2), PlacementCandidate("mon", (0,), 2), ctx))

    def test_consecutive_block(self) -> None:
        problem = make_problem()
        ctx = ConstraintContext(problem, [])
        rule = ConsecutiveBlockConstraint()
        session = make_session(consecutive_slots=2)
        self.assertIsNone(rule.check(session, PlacementCandidate("mon", (0, 1), 1), ctx))
        # Crossing break slot 2 is invalid
        self.assertIsNotNone(rule.check(session, PlacementCandidate("mon", (1, 3), 1), ctx))
        self.assertIsNotNone(rule.check(session, PlacementCandidate("mon", (1, 2), 1), ctx))

    def test_faculty_availability(self) -> None:
        problem = make_problem(faculty_unavailable=({"day_key": "mon", "slot_indices": [0]},))
        ctx = ConstraintContext(problem, [])
        rule = FacultyAvailabilityConstraint()
        self.assertIsNotNone(rule.check(make_session(), PlacementCandidate("mon", (0,), 1), ctx))
        self.assertIsNone(rule.check(make_session(), PlacementCandidate("mon", (1,), 1), ctx))

    def test_holiday_calendar(self) -> None:
        problem = make_problem(holidays=(HolidaySpec("Founders Day", day_key="tue"),))
        ctx = ConstraintContext(problem, [])
        rule = HolidayCalendarConstraint()
        self.assertIsNotNone(rule.check(make_session(), PlacementCandidate("tue", (0,), 1), ctx))
        self.assertIsNone(rule.check(make_session(), PlacementCandidate("mon", (0,), 1), ctx))

    def test_max_daily_faculty_load(self) -> None:
        problem = make_problem(max_daily_slots=2)
        existing = [
            Assignment("OLD_1", 99, 2, 1, 1, "mon", (0,)),
            Assignment("OLD_2", 98, 2, 1, 1, "mon", (1,)),
        ]
        ctx = ConstraintContext(problem, existing)
        rule = MaxDailyFacultyLoadConstraint()
        self.assertIsNotNone(rule.check(make_session(), PlacementCandidate("mon", (3,), 1), ctx))
        self.assertIsNone(rule.check(make_session(), PlacementCandidate("tue", (0,), 1), ctx))

    def test_travel_buffer_across_buildings(self) -> None:
        problem = make_problem()
        existing = [Assignment("OLD_1", 99, 2, 1, 2, "mon", (0,))]  # BlockB at slot 0
        ctx = ConstraintContext(problem, existing, params={"require_gap_across_buildings": True})
        rule = TravelBufferConstraint()
        # BlockA at adjacent slot 1 violates buffer
        self.assertIsNotNone(rule.check(make_session(), PlacementCandidate("mon", (1,), 1), ctx))
        # BlockA at slot 3 leaves gap
        self.assertIsNone(rule.check(make_session(), PlacementCandidate("mon", (3,), 1), ctx))


class TestSoftConstraintsAndRegistry(unittest.TestCase):
    def test_faculty_slot_preference(self) -> None:
        problem = make_problem(faculty_prefs=({"day_key": "mon", "slot_indices": [0], "score": 2.0},))
        ctx = ConstraintContext(problem, [], weight=3.0)
        rule = FacultySlotPreferenceConstraint()
        score, _ = rule.score(make_session(), PlacementCandidate("mon", (0,), 1), ctx)
        self.assertEqual(score, 6.0)
        zero, _ = rule.score(make_session(), PlacementCandidate("mon", (1,), 1), ctx)
        self.assertEqual(zero, 0.0)

    def test_subject_day_spread(self) -> None:
        problem = make_problem()
        existing = [Assignment("CS101_0", 101, 1, 1, 1, "mon", (0,))]
        ctx = ConstraintContext(problem, existing, weight=3.0)
        rule = SubjectDaySpreadConstraint()
        same_day, _ = rule.score(make_session(), PlacementCandidate("mon", (1,), 1), ctx)
        diff_day, _ = rule.score(make_session(), PlacementCandidate("tue", (0,), 1), ctx)
        self.assertLess(same_day, 0)
        self.assertGreater(diff_day, 0)

    def test_batch_compactness(self) -> None:
        problem = make_problem()
        existing = [Assignment("OLD", 99, 1, 2, 1, "mon", (0,))]
        ctx = ConstraintContext(problem, existing, weight=2.0)
        rule = BatchCompactnessConstraint()
        adj_score, _ = rule.score(make_session(), PlacementCandidate("mon", (1,), 1), ctx)
        gap_score, _ = rule.score(make_session(), PlacementCandidate("mon", (4,), 1), ctx)
        self.assertGreater(adj_score, gap_score)

    def test_preferred_room_match(self) -> None:
        problem = make_problem()
        ctx = ConstraintContext(problem, [], weight=1.5)
        rule = PreferredRoomMatchConstraint()
        pref, _ = rule.score(make_session(preferred_room_codes=("R101",)), PlacementCandidate("mon", (0,), 1), ctx)
        other, _ = rule.score(make_session(preferred_room_codes=("R101",)), PlacementCandidate("mon", (0,), 2), ctx)
        self.assertEqual(pref, 1.5)
        self.assertEqual(other, 0.0)

    def test_custom_constraint_plugin_registration_honors_feature_flag(self) -> None:
        custom_registry = ConstraintRegistry()

        class NoLastSlotConstraint(HardConstraint):
            id = "no_last_slot"
            default_params = {"feature_flag": "forbid_last_slot"}

            def check(self, session, candidate, ctx):
                if 4 in candidate.slot_indices:
                    return ConflictDetail(self.id, "hard", "Last slot forbidden")
                return None

        custom_registry.register_hard(NoLastSlotConstraint())
        off_problem = make_problem(feature_flags={"forbid_last_slot": False})
        on_problem = make_problem(feature_flags={"forbid_last_slot": True})
        self.assertEqual(len(custom_registry.get_enabled_hard(off_problem)), 0)
        self.assertEqual(len(custom_registry.get_enabled_hard(on_problem)), 1)


if __name__ == "__main__":
    unittest.main()
