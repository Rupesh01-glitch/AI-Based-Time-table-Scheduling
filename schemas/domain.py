"""Normalized, immutable data contracts consumed by constraints, solver, and services."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class DaySpec:
    """Single schedulable day definition loaded from a time-grid template."""

    key: str
    label: str
    order: int


@dataclass(frozen=True)
class SlotSpec:
    """Single period/break slot inside a day loaded from a time-grid template."""

    index: int
    label: str
    start_time: str
    end_time: str
    duration_minutes: int
    is_break: bool = False
    kind: str = "teaching"


@dataclass(frozen=True)
class TimeGridSpec:
    """Complete config- or DB-defined weekly grid template."""

    id: int
    code: str
    name: str
    days: tuple[DaySpec, ...]
    slots: tuple[SlotSpec, ...]

    def teaching_slots(self) -> tuple[SlotSpec, ...]:
        """Return slots that are eligible to host scheduled sessions."""
        return tuple(sorted((s for s in self.slots if not s.is_break), key=lambda s: s.index))

    def slot_by_index(self, index: int) -> SlotSpec | None:
        for slot in self.slots:
            if slot.index == index:
                return slot
        return None

    def day_by_key(self, day_key: str) -> DaySpec | None:
        for day in self.days:
            if day.key == day_key:
                return day
        return None

    def ordered_days(self) -> tuple[DaySpec, ...]:
        return tuple(sorted(self.days, key=lambda d: d.order))


@dataclass(frozen=True)
class HolidaySpec:
    """Holiday or partial-day blackout entry."""

    name: str
    day_key: str | None = None
    holiday_date: str | None = None
    blocked_slots: tuple[int, ...] = ()


@dataclass(frozen=True)
class RoomBlockSpec:
    """Active room unavailability or maintenance window consumed by constraints."""

    id: int
    room_id: int
    reason_code: str
    day_key: str | None = None
    date_start: str | None = None
    date_end: str | None = None
    period_start: int | None = None
    period_end: int | None = None
    all_day: bool = False
    notes: str = ""
    is_active: bool = True


@dataclass(frozen=True)
class BatchSpec:
    """Student cohort / program section attending classes."""

    id: int
    code: str
    name: str
    program: str
    semester: str
    student_count: int
    department_id: int


@dataclass(frozen=True)
class RoomSpec:
    """Physical or virtual room resource."""

    id: int
    code: str
    name: str
    building: str
    floor: str
    room_type: str
    capacity: int
    features: tuple[str, ...] = ()
    is_active: bool = True


@dataclass(frozen=True)
class FacultySpec:
    """Instructor specification including load limits and availability maps."""

    id: int
    code: str
    name: str
    department_id: int
    max_daily_slots: int
    max_weekly_slots: int
    # List of {"day_key": "mon", "slot_indices": [0, 1]} (empty slot_indices => whole day).
    unavailable: tuple[dict[str, Any], ...] = ()
    # List of {"day_key": "mon", "slot_indices": [0, 1], "score": 2.0}.
    preferences: tuple[dict[str, Any], ...] = ()


@dataclass(frozen=True)
class SessionSpec:
    """Atomic schedulable unit derived from a subject's weekly session count."""

    session_id: str
    subject_id: int
    subject_code: str
    subject_name: str
    batch_id: int
    faculty_id: int
    session_number: int
    consecutive_slots: int
    allowed_room_types: tuple[str, ...]
    preferred_room_codes: tuple[str, ...] = ()
    min_room_capacity: int = 0
    credit_weight: float = 1.0
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class PlacementCandidate:
    """Candidate placement for a session on a specific day, contiguous slots, and room."""

    day_key: str
    slot_indices: tuple[int, ...]
    room_id: int


@dataclass(frozen=True)
class Assignment:
    """Committed session placement produced by the solver or a manual override."""

    session_id: str
    subject_id: int
    batch_id: int
    faculty_id: int
    room_id: int
    day_key: str
    slot_indices: tuple[int, ...]
    soft_score: float = 0.0
    is_manual_override: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "subject_id": self.subject_id,
            "batch_id": self.batch_id,
            "faculty_id": self.faculty_id,
            "room_id": self.room_id,
            "day_key": self.day_key,
            "slot_indices": list(self.slot_indices),
            "soft_score": self.soft_score,
            "is_manual_override": self.is_manual_override,
            "metadata": dict(self.metadata),
        }


@dataclass(frozen=True)
class ConflictDetail:
    """Structured explanation emitted when a constraint blocks or penalizes a placement."""

    constraint_id: str
    kind: str  # "hard" or "soft"
    message: str
    session_id: str | None = None
    day_key: str | None = None
    slot_indices: tuple[int, ...] = ()
    room_id: int | None = None
    score_delta: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "constraint_id": self.constraint_id,
            "kind": self.kind,
            "message": self.message,
            "session_id": self.session_id,
            "day_key": self.day_key,
            "slot_indices": list(self.slot_indices),
            "room_id": self.room_id,
            "score_delta": self.score_delta,
        }


@dataclass(frozen=True)
class DiagnosticEntry:
    """Explains why a session could not be placed (or required partial solve fallback)."""

    session_id: str
    subject_code: str
    subject_name: str
    batch_id: int
    faculty_id: int
    reason_summary: str
    blocking_constraints: dict[str, int]
    sample_conflicts: tuple[ConflictDetail, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "subject_code": self.subject_code,
            "subject_name": self.subject_name,
            "batch_id": self.batch_id,
            "faculty_id": self.faculty_id,
            "reason_summary": self.reason_summary,
            "blocking_constraints": dict(self.blocking_constraints),
            "sample_conflicts": [c.to_dict() for c in self.sample_conflicts],
        }


@dataclass(frozen=True)
class ScheduleProblem:
    """Complete normalized scheduling input passed to constraints and solver."""

    time_grid: TimeGridSpec
    batches: dict[int, BatchSpec]
    rooms: dict[int, RoomSpec]
    faculty: dict[int, FacultySpec]
    sessions: tuple[SessionSpec, ...]
    holidays: tuple[HolidaySpec, ...] = ()
    room_blocks: tuple[RoomBlockSpec, ...] = ()
    config_version: str = "1.0.0"
    constraint_config: dict[str, dict[str, Any]] = field(default_factory=dict)
    feature_flags: dict[str, bool] = field(default_factory=dict)
    solver_defaults: dict[str, Any] = field(default_factory=dict)

    def to_canonical_dict(self) -> dict[str, Any]:
        """Serialize problem deterministically for hashing and immutable run snapshots."""
        return {
            "config_version": self.config_version,
            "time_grid": asdict(self.time_grid),
            "batches": {str(k): asdict(v) for k, v in sorted(self.batches.items())},
            "rooms": {str(k): asdict(v) for k, v in sorted(self.rooms.items())},
            "faculty": {str(k): asdict(v) for k, v in sorted(self.faculty.items())},
            "sessions": [asdict(s) for s in sorted(self.sessions, key=lambda x: x.session_id)],
            "holidays": [asdict(h) for h in self.holidays],
            "room_blocks": [
                asdict(rb) for rb in sorted(self.room_blocks, key=lambda x: (x.room_id, x.id))
            ],
            "constraint_config": self.constraint_config,
            "feature_flags": self.feature_flags,
            "solver_defaults": self.solver_defaults,
        }

    @classmethod
    def from_canonical_dict(cls, data: dict[str, Any]) -> "ScheduleProblem":
        """Reconstruct a ScheduleProblem from a stored canonical snapshot dict."""
        tg_raw = data["time_grid"]
        time_grid = TimeGridSpec(
            id=int(tg_raw["id"]),
            code=str(tg_raw["code"]),
            name=str(tg_raw["name"]),
            days=tuple(DaySpec(**d) for d in tg_raw["days"]),
            slots=tuple(SlotSpec(**s) for s in tg_raw["slots"]),
        )
        batches = {int(k): BatchSpec(**v) for k, v in data["batches"].items()}
        rooms = {
            int(k): RoomSpec(
                id=int(v["id"]),
                code=v["code"],
                name=v["name"],
                building=v["building"],
                floor=v["floor"],
                room_type=v["room_type"],
                capacity=int(v["capacity"]),
                features=tuple(v.get("features", ())),
                is_active=bool(v.get("is_active", True)),
            )
            for k, v in data["rooms"].items()
        }
        faculty = {
            int(k): FacultySpec(
                id=int(v["id"]),
                code=v["code"],
                name=v["name"],
                department_id=int(v["department_id"]),
                max_daily_slots=int(v["max_daily_slots"]),
                max_weekly_slots=int(v["max_weekly_slots"]),
                unavailable=tuple(v.get("unavailable", ())),
                preferences=tuple(v.get("preferences", ())),
            )
            for k, v in data["faculty"].items()
        }
        sessions = tuple(
            SessionSpec(
                session_id=s["session_id"],
                subject_id=int(s["subject_id"]),
                subject_code=s["subject_code"],
                subject_name=s["subject_name"],
                batch_id=int(s["batch_id"]),
                faculty_id=int(s["faculty_id"]),
                session_number=int(s["session_number"]),
                consecutive_slots=int(s["consecutive_slots"]),
                allowed_room_types=tuple(s.get("allowed_room_types", ())),
                preferred_room_codes=tuple(s.get("preferred_room_codes", ())),
                min_room_capacity=int(s.get("min_room_capacity", 0)),
                credit_weight=float(s.get("credit_weight", 1.0)),
                metadata=dict(s.get("metadata", {})),
            )
            for s in data["sessions"]
        )
        holidays = tuple(
            HolidaySpec(
                name=h["name"],
                day_key=h.get("day_key"),
                holiday_date=h.get("holiday_date"),
                blocked_slots=tuple(h.get("blocked_slots", ())),
            )
            for h in data.get("holidays", [])
        )
        room_blocks = tuple(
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
            for rb in data.get("room_blocks", [])
        )
        return cls(
            time_grid=time_grid,
            batches=batches,
            rooms=rooms,
            faculty=faculty,
            sessions=sessions,
            holidays=holidays,
            room_blocks=room_blocks,
            config_version=str(data.get("config_version", "1.0.0")),
            constraint_config=dict(data.get("constraint_config", {})),
            feature_flags=dict(data.get("feature_flags", {})),
            solver_defaults=dict(data.get("solver_defaults", {})),
        )


@dataclass(frozen=True)
class SolverResult:
    """Output emitted by the solver engine."""

    assignments: tuple[Assignment, ...]
    unassigned: tuple[DiagnosticEntry, ...]
    is_partial: bool
    objective_score: float
    stats: dict[str, Any]


def compute_input_hash(problem: ScheduleProblem) -> str:
    """Compute a stable SHA-256 fingerprint over the normalized scheduling input."""
    canonical = json.dumps(problem.to_canonical_dict(), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
