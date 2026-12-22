"""Built-in soft constraints guiding placement quality and deterministic tie-breaks."""

from __future__ import annotations

from schemas import ConflictDetail, PlacementCandidate, SessionSpec

from .base import ConstraintContext, SoftConstraint
from .registry import register_soft_constraint


@register_soft_constraint
class FacultySlotPreferenceConstraint(SoftConstraint):
    """Rewards preferred day/slots and penalizes discouraged placements for faculty."""

    id = "faculty_slot_preference"
    description = "Rewards preferred day/slot placements and penalizes discouraged ones."
    default_weight = 4.0

    def score(
        self,
        session: SessionSpec,
        candidate: PlacementCandidate,
        ctx: ConstraintContext,
    ) -> tuple[float, ConflictDetail | None]:
        faculty = ctx.faculty_by_id.get(session.faculty_id)
        if faculty is None or not faculty.preferences:
            return 0.0, None
        raw = 0.0
        for pref in faculty.preferences:
            if pref.get("day_key") and pref["day_key"] != candidate.day_key:
                continue
            pref_slots = pref.get("slot_indices") or []
            if not pref_slots or any(idx in pref_slots for idx in candidate.slot_indices):
                raw += float(pref.get("score", 1.0))
        if raw == 0.0:
            return 0.0, None
        weighted = raw * ctx.weight
        note = ConflictDetail(
            constraint_id=self.id,
            kind="soft",
            message=f"Faculty preference delta {weighted:+.2f} on {candidate.day_key}.",
            session_id=session.session_id,
            day_key=candidate.day_key,
            slot_indices=candidate.slot_indices,
            room_id=candidate.room_id,
            score_delta=weighted,
        )
        return weighted, note


@register_soft_constraint
class SubjectDaySpreadConstraint(SoftConstraint):
    """Encourages spreading weekly sessions of the same subject across different days."""

    id = "subject_day_spread"
    description = "Encourages distributing repeated weekly sessions of a subject across distinct days."
    default_weight = 3.0

    def score(
        self,
        session: SessionSpec,
        candidate: PlacementCandidate,
        ctx: ConstraintContext,
    ) -> tuple[float, ConflictDetail | None]:
        existing_days = ctx.subject_days.get((session.batch_id, session.subject_id), set())
        if candidate.day_key in existing_days:
            delta = -ctx.weight
            return (
                delta,
                ConflictDetail(
                    constraint_id=self.id,
                    kind="soft",
                    message=(
                        f"{session.subject_code} already scheduled on {candidate.day_key}; "
                        f"penalty {delta:+.2f}."
                    ),
                    session_id=session.session_id,
                    day_key=candidate.day_key,
                    slot_indices=candidate.slot_indices,
                    room_id=candidate.room_id,
                    score_delta=delta,
                ),
            )
        delta = ctx.weight
        return delta, None


@register_soft_constraint
class BatchCompactnessConstraint(SoftConstraint):
    """Encourages contiguous student schedules to minimize idle gaps within a day."""

    id = "batch_compactness"
    description = "Encourages compact daily schedules with minimal idle gaps for batches."
    default_weight = 2.0

    def score(
        self,
        session: SessionSpec,
        candidate: PlacementCandidate,
        ctx: ConstraintContext,
    ) -> tuple[float, ConflictDetail | None]:
        occupied = ctx.batch_slots.get((session.batch_id, candidate.day_key), {})
        if not occupied:
            return 0.0, None
        first = min(candidate.slot_indices)
        last = max(candidate.slot_indices)
        # Reward immediately adjacent periods (before/after) on the same day.
        adjacent = (first - 1 in occupied) or (last + 1 in occupied)
        if adjacent:
            return ctx.weight, None
        min_dist = min(
            min(abs(idx - occ_idx) for occ_idx in occupied.keys())
            for idx in candidate.slot_indices
        )
        penalty = -ctx.weight * max(0, min_dist - 1) * 0.5
        if penalty == 0.0:
            return 0.0, None
        return (
            penalty,
            ConflictDetail(
                constraint_id=self.id,
                kind="soft",
                message=f"Creates a gap of {min_dist - 1} slot(s) for batch #{session.batch_id}.",
                session_id=session.session_id,
                day_key=candidate.day_key,
                slot_indices=candidate.slot_indices,
                room_id=candidate.room_id,
                score_delta=penalty,
            ),
        )


@register_soft_constraint
class PreferredRoomMatchConstraint(SoftConstraint):
    """Rewards assigning a subject to one of its declared preferred rooms."""

    id = "preferred_room_match"
    description = "Rewards placing a subject in one of its preferred rooms."
    default_weight = 1.5

    def score(
        self,
        session: SessionSpec,
        candidate: PlacementCandidate,
        ctx: ConstraintContext,
    ) -> tuple[float, ConflictDetail | None]:
        if not session.preferred_room_codes:
            return 0.0, None
        room = ctx.room_by_id.get(candidate.room_id)
        if room and room.code in session.preferred_room_codes:
            return (
                ctx.weight,
                ConflictDetail(
                    constraint_id=self.id,
                    kind="soft",
                    message=f"Placed {session.subject_code} in preferred room {room.code}.",
                    session_id=session.session_id,
                    day_key=candidate.day_key,
                    slot_indices=candidate.slot_indices,
                    room_id=candidate.room_id,
                    score_delta=ctx.weight,
                ),
            )
        return 0.0, None
