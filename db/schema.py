"""Relational schema definitions using SQLAlchemy Core (no business rules)."""

from __future__ import annotations

from sqlalchemy import (
    Boolean,
    Column,
    Float,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    Text,
)

metadata = MetaData()

schema_migrations = Table(
    "schema_migrations",
    metadata,
    Column("version", Integer, primary_key=True),
    Column("name", String(128), nullable=False),
    Column("applied_at", String(40), nullable=False),
)

config_snapshots = Table(
    "config_snapshots",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("config_version", String(64), nullable=False),
    Column("payload_json", Text, nullable=False),
    Column("is_active", Boolean, nullable=False, default=True),
    Column("created_at", String(40), nullable=False),
)

time_grids = Table(
    "time_grids",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("code", String(64), nullable=False, unique=True),
    Column("name", String(128), nullable=False),
    Column("days_json", Text, nullable=False),
    Column("slots_json", Text, nullable=False),
    Column("is_default", Boolean, nullable=False, default=False),
    Column("created_at", String(40), nullable=False),
)

departments = Table(
    "departments",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("code", String(32), nullable=False, unique=True),
    Column("name", String(128), nullable=False),
    Column("metadata_json", Text, nullable=False, default="{}"),
    Column("created_at", String(40), nullable=False),
)

batches = Table(
    "batches",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("department_id", Integer, ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False),
    Column("code", String(64), nullable=False, unique=True),
    Column("name", String(128), nullable=False),
    Column("program", String(128), nullable=False),
    Column("semester", String(32), nullable=False),
    Column("student_count", Integer, nullable=False),
    Column("time_grid_id", Integer, ForeignKey("time_grids.id", ondelete="SET NULL"), nullable=True),
    Column("metadata_json", Text, nullable=False, default="{}"),
    Column("created_at", String(40), nullable=False),
)

rooms = Table(
    "rooms",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("code", String(64), nullable=False, unique=True),
    Column("name", String(128), nullable=False),
    Column("building", String(64), nullable=False),
    Column("floor", String(32), nullable=False, default="1"),
    Column("room_type", String(64), nullable=False),
    Column("capacity", Integer, nullable=False),
    Column("features_json", Text, nullable=False, default="[]"),
    Column("is_active", Boolean, nullable=False, default=True),
    Column("created_at", String(40), nullable=False),
)

faculty = Table(
    "faculty",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("code", String(64), nullable=False, unique=True),
    Column("name", String(128), nullable=False),
    Column("email", String(128), nullable=False, default=""),
    Column("department_id", Integer, ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False),
    Column("max_daily_slots", Integer, nullable=False, default=5),
    Column("max_weekly_slots", Integer, nullable=False, default=20),
    Column("availability_json", Text, nullable=False, default="[]"),
    Column("preferences_json", Text, nullable=False, default="[]"),
    Column("created_at", String(40), nullable=False),
)

subjects = Table(
    "subjects",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("code", String(64), nullable=False, unique=True),
    Column("name", String(128), nullable=False),
    Column("department_id", Integer, ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False),
    Column("batch_id", Integer, ForeignKey("batches.id", ondelete="CASCADE"), nullable=False),
    Column("faculty_id", Integer, ForeignKey("faculty.id", ondelete="RESTRICT"), nullable=False),
    Column("credits", Float, nullable=False, default=3.0),
    Column("credit_weight", Float, nullable=False, default=1.0),
    Column("weekly_sessions", Integer, nullable=False, default=3),
    Column("consecutive_slots", Integer, nullable=False, default=1),
    Column("allowed_room_types_json", Text, nullable=False),
    Column("preferred_room_codes_json", Text, nullable=False, default="[]"),
    Column("min_room_capacity", Integer, nullable=False, default=0),
    Column("metadata_json", Text, nullable=False, default="{}"),
    Column("created_at", String(40), nullable=False),
)

holidays = Table(
    "holidays",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("time_grid_id", Integer, ForeignKey("time_grids.id", ondelete="CASCADE"), nullable=True),
    Column("day_key", String(32), nullable=True),
    Column("holiday_date", String(32), nullable=True),
    Column("name", String(128), nullable=False),
    Column("blocked_slots_json", Text, nullable=False, default="[]"),
    Column("created_at", String(40), nullable=False),
)

roles = Table(
    "roles",
    metadata,
    Column("code", String(64), primary_key=True),
    Column("label", String(128), nullable=False),
    Column("description", String(256), nullable=False, default=""),
    Column("permissions_json", Text, nullable=False),
    Column("updated_at", String(40), nullable=False),
)

users = Table(
    "users",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("username", String(64), nullable=False, unique=True),
    Column("display_name", String(128), nullable=False),
    Column("email", String(128), nullable=False, default=""),
    Column("password_hash", String(256), nullable=False, default=""),
    Column("role_code", String(64), ForeignKey("roles.code", ondelete="RESTRICT"), nullable=False),
    Column("faculty_id", Integer, ForeignKey("faculty.id", ondelete="SET NULL"), nullable=True),
    Column("batch_id", Integer, ForeignKey("batches.id", ondelete="SET NULL"), nullable=True),
    Column("created_at", String(40), nullable=False),
)

schedule_runs = Table(
    "schedule_runs",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("label", String(160), nullable=False),
    Column("time_grid_id", Integer, ForeignKey("time_grids.id", ondelete="RESTRICT"), nullable=False),
    Column("parent_run_id", Integer, ForeignKey("schedule_runs.id", ondelete="SET NULL"), nullable=True),
    Column("config_version", String(64), nullable=False),
    Column("input_hash", String(64), nullable=False),
    Column("status", String(32), nullable=False),
    Column("is_partial", Boolean, nullable=False, default=False),
    Column("objective_score", Float, nullable=False, default=0.0),
    Column("stats_json", Text, nullable=False, default="{}"),
    Column("diagnostics_json", Text, nullable=False, default="[]"),
    Column("input_snapshot_json", Text, nullable=False),
    Column("created_by", String(64), nullable=False, default="system"),
    Column("created_at", String(40), nullable=False),
    Column("updated_at", String(40), nullable=False),
)

schedule_assignments = Table(
    "schedule_assignments",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("run_id", Integer, ForeignKey("schedule_runs.id", ondelete="CASCADE"), nullable=False),
    Column("session_id", String(128), nullable=False),
    Column("subject_id", Integer, ForeignKey("subjects.id", ondelete="RESTRICT"), nullable=False),
    Column("batch_id", Integer, ForeignKey("batches.id", ondelete="RESTRICT"), nullable=False),
    Column("faculty_id", Integer, ForeignKey("faculty.id", ondelete="RESTRICT"), nullable=False),
    Column("room_id", Integer, ForeignKey("rooms.id", ondelete="RESTRICT"), nullable=False),
    Column("day_key", String(32), nullable=False),
    Column("slot_indices_json", Text, nullable=False),
    Column("is_manual_override", Boolean, nullable=False, default=False),
    Column("soft_score", Float, nullable=False, default=0.0),
    Column("metadata_json", Text, nullable=False, default="{}"),
)

audit_logs = Table(
    "audit_logs",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("actor", String(64), nullable=False),
    Column("role_code", String(64), nullable=False),
    Column("action", String(64), nullable=False),
    Column("resource_type", String(64), nullable=False),
    Column("resource_id", String(64), nullable=False),
    Column("details_json", Text, nullable=False, default="{}"),
    Column("created_at", String(40), nullable=False),
)

room_blocks = Table(
    "room_blocks",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("room_id", Integer, ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False),
    Column("day_key", String(32), nullable=True),
    Column("date_start", String(16), nullable=True),
    Column("date_end", String(16), nullable=True),
    Column("period_start", Integer, nullable=True),
    Column("period_end", Integer, nullable=True),
    Column("all_day", Boolean, nullable=False, default=False),
    Column("reason_code", String(64), nullable=False),
    Column("notes", Text, nullable=False, default=""),
    Column("is_active", Boolean, nullable=False, default=True),
    Column("created_by", String(64), nullable=False, default="system"),
    Column("created_at", String(40), nullable=False),
    Column("updated_at", String(40), nullable=False),
)

CORE_TABLES = [
    config_snapshots,
    time_grids,
    departments,
    batches,
    rooms,
    faculty,
    subjects,
    holidays,
    roles,
    users,
    schedule_runs,
    schedule_assignments,
    audit_logs,
]
