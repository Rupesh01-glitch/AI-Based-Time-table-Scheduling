"""Base interfaces and read-only evaluation context for pluggable constraints."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from schemas import (
    Assignment,
    BatchSpec,
    ConflictDetail,
    FacultySpec,
    PlacementCandidate,
    RoomSpec,
    ScheduleProblem,
    SessionSpec,
)


class ConstraintContext:
    """Indexed, read-only snapshot of placed assignments passed to constraints."""

    def __init__(
        self,
        problem: ScheduleProblem,
        assignments: tuple[Assignment, ...] | list[Assignment],
        params: dict[str, Any] | None = None,
        weight: float = 1.0,
    ) -> None:
        self.problem = problem
        self.assignments = tuple(assignments)
        self.params = dict(params or {})
        self.weight = float(weight)

        self.room_by_id: dict[int, RoomSpec] = problem.rooms
        self.batch_by_id: dict[int, BatchSpec] = problem.batches
        self.faculty_by_id: dict[int, FacultySpec] = problem.faculty

        # Lightweight indexes so conflict checks stay fast as schedule grows.
        self.faculty_slots: dict[tuple[int, str], dict[int, Assignment]] = {}
        self.batch_slots: dict[tuple[int, str], dict[int, Assignment]] = {}
        self.room_slots: dict[tuple[int, str], dict[int, Assignment]] = {}
        self.subject_days: dict[tuple[int, int], set[str]] = {}

        for asgn in self.assignments:
            self.subject_days.setdefault((asgn.batch_id, asgn.subject_id), set()).add(asgn.day_key)
            f_map = self.faculty_slots.setdefault((asgn.faculty_id, asgn.day_key), {})
            b_map = self.batch_slots.setdefault((asgn.batch_id, asgn.day_key), {})
            r_map = self.room_slots.setdefault((asgn.room_id, asgn.day_key), {})
            for slot_idx in asgn.slot_indices:
                f_map[slot_idx] = asgn
                b_map[slot_idx] = asgn
                r_map[slot_idx] = asgn


@dataclass
class ConstraintMetadata:
    """Declarative metadata describing a registered constraint plugin."""

    id: str
    kind: str  # "hard" or "soft"
    description: str
    default_enabled: bool = True
    default_weight: float = 1.0
    default_params: dict[str, Any] = field(default_factory=dict)


class HardConstraint(ABC):
    """Interface for feasibility constraints that must never be violated."""

    id: str
    description: str = ""
    default_enabled: bool = True
    default_params: dict[str, Any] = {}

    @abstractmethod
    def check(
        self,
        session: SessionSpec,
        candidate: PlacementCandidate,
        ctx: ConstraintContext,
    ) -> ConflictDetail | None:
        """Return ConflictDetail if violated, otherwise None."""


class SoftConstraint(ABC):
    """Interface for optimization preferences scored across feasible candidates."""

    id: str
    description: str = ""
    default_enabled: bool = True
    default_weight: float = 1.0
    default_params: dict[str, Any] = {}

    @abstractmethod
    def score(
        self,
        session: SessionSpec,
        candidate: PlacementCandidate,
        ctx: ConstraintContext,
    ) -> tuple[float, ConflictDetail | None]:
        """Return (weighted_score_delta, optional_explanation)."""
