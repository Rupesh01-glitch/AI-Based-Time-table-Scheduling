"""Typed domain contracts and normalized DTOs shared across layers."""

from .domain import (
    Assignment,
    BatchSpec,
    ConflictDetail,
    DaySpec,
    DiagnosticEntry,
    FacultySpec,
    HolidaySpec,
    PlacementCandidate,
    RoomBlockSpec,
    RoomSpec,
    ScheduleProblem,
    SessionSpec,
    SlotSpec,
    SolverResult,
    TimeGridSpec,
    compute_input_hash,
)

__all__ = [
    "Assignment",
    "BatchSpec",
    "ConflictDetail",
    "DaySpec",
    "DiagnosticEntry",
    "FacultySpec",
    "HolidaySpec",
    "PlacementCandidate",
    "RoomBlockSpec",
    "RoomSpec",
    "ScheduleProblem",
    "SessionSpec",
    "SlotSpec",
    "SolverResult",
    "TimeGridSpec",
    "compute_input_hash",
]
