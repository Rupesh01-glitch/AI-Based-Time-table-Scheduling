"""Idempotent local database seed script for development and demos."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services import Actor, AppContainer


def seed_database(container: AppContainer) -> dict:
    """Populate sample departments, batches, rooms, faculty, subjects, holidays, and initial run."""
    admin = Actor(username="seed_admin", role_code="admin", display_name="Seed Administrator")

    if container.departments.list_all():
        return {"seeded": False, "message": "Database already contains departments."}

    cs_dept = container.entities.create_entity(admin, "departments", {"code": "CSE", "name": "Computer Science"})
    ece_dept = container.entities.create_entity(admin, "departments", {"code": "ECE", "name": "Electronics & Comm."})

    grid = container.time_grids.get_default()
    assert grid is not None

    b_cs3 = container.entities.create_entity(
        admin,
        "batches",
        {
            "department_id": cs_dept["id"],
            "code": "CSE-S3",
            "name": "CSE Semester 3",
            "program": "B.Tech CSE",
            "semester": "3",
            "student_count": 55,
            "time_grid_id": grid["id"],
        },
    )
    b_cs5 = container.entities.create_entity(
        admin,
        "batches",
        {
            "department_id": cs_dept["id"],
            "code": "CSE-S5",
            "name": "CSE Semester 5",
            "program": "B.Tech CSE",
            "semester": "5",
            "student_count": 48,
            "time_grid_id": grid["id"],
        },
    )
    b_ece3 = container.entities.create_entity(
        admin,
        "batches",
        {
            "department_id": ece_dept["id"],
            "code": "ECE-S3",
            "name": "ECE Semester 3",
            "program": "B.Tech ECE",
            "semester": "3",
            "student_count": 42,
            "time_grid_id": grid["id"],
        },
    )

    rooms_seed = [
        {"code": "A-101", "name": "Lecture Hall 101", "building": "Academic-A", "floor": "1", "room_type": "lecture_hall", "capacity": 70, "features": ["projector", "mic"]},
        {"code": "A-102", "name": "Lecture Hall 102", "building": "Academic-A", "floor": "1", "room_type": "lecture_hall", "capacity": 65, "features": ["projector"]},
        {"code": "A-201", "name": "Seminar Room 201", "building": "Academic-A", "floor": "2", "room_type": "seminar_room", "capacity": 50, "features": ["smartboard"]},
        {"code": "T-101", "name": "Computing Lab 1", "building": "Tech-B", "floor": "1", "room_type": "computer_lab", "capacity": 60, "features": ["workstations", "linux"]},
        {"code": "T-102", "name": "Computing Lab 2", "building": "Tech-B", "floor": "1", "room_type": "computer_lab", "capacity": 55, "features": ["workstations", "gpu"]},
        {"code": "T-201", "name": "Circuits Lab", "building": "Tech-B", "floor": "2", "room_type": "science_lab", "capacity": 48, "features": ["oscilloscopes", "benches"]},
    ]
    for r in rooms_seed:
        container.entities.create_entity(admin, "rooms", r)

    f_rao = container.entities.create_entity(
        admin,
        "faculty",
        {
            "code": "F-RAO",
            "name": "Dr. Ananya Rao",
            "email": "rao@example.edu",
            "department_id": cs_dept["id"],
            "max_daily_slots": 4,
            "max_weekly_slots": 16,
            "availability": [{"day_key": "fri", "slot_indices": [7]}],
            "preferences": [{"day_key": "mon", "slot_indices": [0, 1], "score": 2.0}],
        },
    )
    f_verma = container.entities.create_entity(
        admin,
        "faculty",
        {
            "code": "F-VERMA",
            "name": "Prof. Kabir Verma",
            "email": "verma@example.edu",
            "department_id": cs_dept["id"],
            "max_daily_slots": 4,
            "max_weekly_slots": 16,
            "availability": [],
            "preferences": [{"day_key": "tue", "slot_indices": [2, 3], "score": 1.5}],
        },
    )
    f_nair = container.entities.create_entity(
        admin,
        "faculty",
        {
            "code": "F-NAIR",
            "name": "Dr. Meera Nair",
            "email": "nair@example.edu",
            "department_id": cs_dept["id"],
            "max_daily_slots": 4,
            "max_weekly_slots": 16,
            "availability": [{"day_key": "wed", "slot_indices": [0]}],
            "preferences": [],
        },
    )
    f_singh = container.entities.create_entity(
        admin,
        "faculty",
        {
            "code": "F-SINGH",
            "name": "Prof. Vikram Singh",
            "email": "singh@example.edu",
            "department_id": ece_dept["id"],
            "max_daily_slots": 4,
            "max_weekly_slots": 14,
            "availability": [],
            "preferences": [{"day_key": "thu", "slot_indices": [0, 1], "score": 1.5}],
        },
    )

    subjects_seed = [
        {"code": "CS201", "name": "Data Structures", "department_id": cs_dept["id"], "batch_id": b_cs3["id"], "faculty_id": f_rao["id"], "credits": 4, "weekly_sessions": 3, "consecutive_slots": 1, "allowed_room_types": ["lecture_hall"], "preferred_room_codes": ["A-101"]},
        {"code": "CS202L", "name": "Data Structures Lab", "department_id": cs_dept["id"], "batch_id": b_cs3["id"], "faculty_id": f_rao["id"], "credits": 2, "weekly_sessions": 1, "consecutive_slots": 2, "allowed_room_types": ["computer_lab"], "preferred_room_codes": ["T-101"]},
        {"code": "CS203", "name": "Discrete Mathematics", "department_id": cs_dept["id"], "batch_id": b_cs3["id"], "faculty_id": f_nair["id"], "credits": 3, "weekly_sessions": 3, "consecutive_slots": 1, "allowed_room_types": ["lecture_hall"]},
        {"code": "CS301", "name": "Operating Systems", "department_id": cs_dept["id"], "batch_id": b_cs5["id"], "faculty_id": f_verma["id"], "credits": 4, "weekly_sessions": 3, "consecutive_slots": 1, "allowed_room_types": ["lecture_hall", "seminar_room"], "preferred_room_codes": ["A-102"]},
        {"code": "CS302L", "name": "OS & Systems Lab", "department_id": cs_dept["id"], "batch_id": b_cs5["id"], "faculty_id": f_verma["id"], "credits": 2, "weekly_sessions": 1, "consecutive_slots": 2, "allowed_room_types": ["computer_lab"], "preferred_room_codes": ["T-102"]},
        {"code": "CS303", "name": "AI & Scheduling", "department_id": cs_dept["id"], "batch_id": b_cs5["id"], "faculty_id": f_nair["id"], "credits": 3, "weekly_sessions": 2, "consecutive_slots": 1, "allowed_room_types": ["lecture_hall", "seminar_room"]},
        {"code": "EC201", "name": "Digital Electronics", "department_id": ece_dept["id"], "batch_id": b_ece3["id"], "faculty_id": f_singh["id"], "credits": 3, "weekly_sessions": 3, "consecutive_slots": 1, "allowed_room_types": ["lecture_hall", "seminar_room"]},
        {"code": "EC202L", "name": "Circuits Lab", "department_id": ece_dept["id"], "batch_id": b_ece3["id"], "faculty_id": f_singh["id"], "credits": 2, "weekly_sessions": 1, "consecutive_slots": 2, "allowed_room_types": ["science_lab"], "preferred_room_codes": ["T-201"]},
    ]
    for s in subjects_seed:
        container.entities.create_entity(admin, "subjects", s)

    container.entities.create_entity(
        admin,
        "holidays",
        {
            "time_grid_id": grid["id"],
            "day_key": "fri",
            "name": "Department Colloquium Slot",
            "blocked_slots": [7],
        },
    )

    run = container.scheduling.generate_run(
        actor=admin,
        label="Initial Seeded Timetable",
        time_grid_id=grid["id"],
        status="published",
    )
    return {
        "seeded": True,
        "initial_run_id": run["id"],
        "placed_sessions": run["stats"]["placed_sessions"],
        "unassigned_sessions": run["stats"]["unassigned_sessions"],
    }


def main() -> None:
    container = AppContainer()
    try:
        result = seed_database(container)
        print(result)
    finally:
        container.close()


if __name__ == "__main__":
    main()
