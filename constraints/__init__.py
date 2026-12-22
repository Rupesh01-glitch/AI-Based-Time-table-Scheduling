"""Pluggable hard and soft constraints registered through ConstraintRegistry."""

from .base import ConstraintContext, HardConstraint, SoftConstraint
from .hard import (
    BatchClashConstraint,
    ConsecutiveBlockConstraint,
    FacultyAvailabilityConstraint,
    FacultyClashConstraint,
    HolidayCalendarConstraint,
    MaxDailyFacultyLoadConstraint,
    RoomCapacityConstraint,
    RoomClashConstraint,
    RoomTypeMatchConstraint,
    TravelBufferConstraint,
)
from .registry import (
    ActiveConstraint,
    ConstraintRegistry,
    register_hard_constraint,
    register_soft_constraint,
    registry,
)
from .soft import (
    BatchCompactnessConstraint,
    FacultySlotPreferenceConstraint,
    PreferredRoomMatchConstraint,
    SubjectDaySpreadConstraint,
)

__all__ = [
    "ActiveConstraint",
    "BatchClashConstraint",
    "BatchCompactnessConstraint",
    "ConsecutiveBlockConstraint",
    "ConstraintContext",
    "ConstraintRegistry",
    "FacultyAvailabilityConstraint",
    "FacultyClashConstraint",
    "FacultySlotPreferenceConstraint",
    "HardConstraint",
    "HolidayCalendarConstraint",
    "MaxDailyFacultyLoadConstraint",
    "PreferredRoomMatchConstraint",
    "RoomCapacityConstraint",
    "RoomClashConstraint",
    "RoomTypeMatchConstraint",
    "SoftConstraint",
    "SubjectDaySpreadConstraint",
    "TravelBufferConstraint",
    "register_hard_constraint",
    "register_soft_constraint",
    "registry",
]
