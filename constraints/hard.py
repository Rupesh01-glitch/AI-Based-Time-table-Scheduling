"""Built-in hard constraints ensuring conflict-free, policy-compliant timetables."""

from __future__ import annotations

from schemas import ConflictDetail, PlacementCandidate, SessionSpec

from .base import ConstraintContext, HardConstraint
from .registry import register_hard_constraint


@register_hard_constraint
class FacultyClashConstraint(HardConstraint):
    """Prevents double-booking an instructor across overlapping slots."""

    id = "faculty_clash"
    description = "A faculty member cannot teach two sessions at the same day and slot."

    def check(
        self,
        session: SessionSpec,
        candidate: PlacementCandidate,
        ctx: ConstraintContext,
    ) -> ConflictDetail | None:
        occupied = ctx.faculty_slots.get((session.faculty_id, candidate.day_key), {})
        for slot_idx in candidate.slot_indices:
            if slot_idx in occupied:
                other = occupied[slot_idx]
                return ConflictDetail(
                    constraint_id=self.id,
                    kind="hard",
                    message=(
                        f"Faculty #{session.faculty_id} is already assigned to "
                        f"{other.session_id} on {candidate.day_key} slot {slot_idx}."
                    ),
                    session_id=session.session_id,
                    day_key=candidate.day_key,
                    slot_indices=candidate.slot_indices,
                    room_id=candidate.room_id,
                )
        return None


@register_hard_constraint
class BatchClashConstraint(HardConstraint):
    """Prevents scheduling two simultaneous sessions for the same student batch."""

    id = "batch_clash"
    description = "A student batch cannot attend two sessions at the same day and slot."

    def check(
        self,
        session: SessionSpec,
        candidate: PlacementCandidate,
        ctx: ConstraintContext,
    ) -> ConflictDetail | None:
        occupied = ctx.batch_slots.get((session.batch_id, candidate.day_key), {})
        for slot_idx in candidate.slot_indices:
            if slot_idx in occupied:
                other = occupied[slot_idx]
                return ConflictDetail(
                    constraint_id=self.id,
                    kind="hard",
                    message=(
                        f"Batch #{session.batch_id} already has {other.session_id} "
                        f"on {candidate.day_key} slot {slot_idx}."
                    ),
                    session_id=session.session_id,
                    day_key=candidate.day_key,
                    slot_indices=candidate.slot_indices,
                    room_id=candidate.room_id,
                )
        return None


@register_hard_constraint
class RoomClashConstraint(HardConstraint):
    """Prevents placing two sessions in the same room simultaneously."""

    id = "room_clash"
    description = "A room cannot host two sessions at the same day and slot."

    def check(
        self,
        session: SessionSpec,
        candidate: PlacementCandidate,
        ctx: ConstraintContext,
    ) -> ConflictDetail | None:
        occupied = ctx.room_slots.get((candidate.room_id, candidate.day_key), {})
        for slot_idx in candidate.slot_indices:
            if slot_idx in occupied:
                other = occupied[slot_idx]
                return ConflictDetail(
                    constraint_id=self.id,
                    kind="hard",
                    message=(
                        f"Room #{candidate.room_id} is occupied by {other.session_id} "
                        f"on {candidate.day_key} slot {slot_idx}."
                    ),
                    session_id=session.session_id,
                    day_key=candidate.day_key,
                    slot_indices=candidate.slot_indices,
                    room_id=candidate.room_id,
                )
        return None


@register_hard_constraint
class RoomTypeMatchConstraint(HardConstraint):
    """Ensures room type matches the subject's allowed types from config/DB."""

    id = "room_type_match"
    description = "Assigned room type must match one of the subject's allowed room types."

    def check(
        self,
        session: SessionSpec,
        candidate: PlacementCandidate,
        ctx: ConstraintContext,
    ) -> ConflictDetail | None:
        room = ctx.room_by_id.get(candidate.room_id)
        if room is None:
            return ConflictDetail(
                constraint_id=self.id,
                kind="hard",
                message=f"Room #{candidate.room_id} does not exist.",
                session_id=session.session_id,
                room_id=candidate.room_id,
            )
        if not room.is_active:
            return ConflictDetail(
                constraint_id=self.id,
                kind="hard",
                message=f"Room {room.code} is marked inactive.",
                session_id=session.session_id,
                room_id=candidate.room_id,
            )
        # Empty allowed_room_types means any active room type is acceptable.
        if session.allowed_room_types and room.room_type not in session.allowed_room_types:
            return ConflictDetail(
                constraint_id=self.id,
                kind="hard",
                message=(
                    f"Room {room.code} has type '{room.room_type}', "
                    f"but {session.subject_code} requires one of {list(session.allowed_room_types)}."
                ),
                session_id=session.session_id,
                day_key=candidate.day_key,
                slot_indices=candidate.slot_indices,
                room_id=candidate.room_id,
            )
        return None


@register_hard_constraint
class RoomCapacityConstraint(HardConstraint):
    """Guarantees room capacity covers both batch enrollment and subject minimum."""

    id = "room_capacity"
    description = "Assigned room capacity must accommodate the batch size or subject minimum."

    def check(
        self,
        session: SessionSpec,
        candidate: PlacementCandidate,
        ctx: ConstraintContext,
    ) -> ConflictDetail | None:
        room = ctx.room_by_id.get(candidate.room_id)
        batch = ctx.batch_by_id.get(session.batch_id)
        if room is None or batch is None:
            return None
        required = max(batch.student_count, session.min_room_capacity)
        if room.capacity < required:
            return ConflictDetail(
                constraint_id=self.id,
                kind="hard",
                message=(
                    f"Room {room.code} capacity ({room.capacity}) is below required "
                    f"capacity ({required}) for batch {batch.code}."
                ),
                session_id=session.session_id,
                day_key=candidate.day_key,
                slot_indices=candidate.slot_indices,
                room_id=candidate.room_id,
            )
        return None


@register_hard_constraint
class ConsecutiveBlockConstraint(HardConstraint):
    """Ensures multi-slot sessions occupy contiguous teaching slots without crossing breaks."""

    id = "consecutive_block"
    description = "Multi-slot sessions must occupy contiguous non-break slots on the same day."

    def check(
        self,
        session: SessionSpec,
        candidate: PlacementCandidate,
        ctx: ConstraintContext,
    ) -> ConflictDetail | None:
        slots = tuple(sorted(candidate.slot_indices))
        if len(slots) != session.consecutive_slots:
            return ConflictDetail(
                constraint_id=self.id,
                kind="hard",
                message=(
                    f"Session {session.session_id} requires {session.consecutive_slots} slots "
                    f"but candidate supplies {len(slots)}."
                ),
                session_id=session.session_id,
                day_key=candidate.day_key,
                slot_indices=candidate.slot_indices,
                room_id=candidate.room_id,
            )
        for idx in slots:
            spec = ctx.problem.time_grid.slot_by_index(idx)
            if spec is None or spec.is_break:
                return ConflictDetail(
                    constraint_id=self.id,
                    kind="hard",
                    message=(
                        f"Slot {idx} on {candidate.day_key} is unavailable or a break slot "
                        f"in grid '{ctx.problem.time_grid.code}'."
                    ),
                    session_id=session.session_id,
                    day_key=candidate.day_key,
                    slot_indices=candidate.slot_indices,
                    room_id=candidate.room_id,
                )
        for prev, curr in zip(slots, slots[1:]):
            # Contiguous indices guarantee sessions never bridge across a break slot.
            if curr != prev + 1:
                return ConflictDetail(
                    constraint_id=self.id,
                    kind="hard",
                    message=(
                        f"Session {session.session_id} slots {list(slots)} are not contiguous "
                        f"teaching periods on {candidate.day_key}."
                    ),
                    session_id=session.session_id,
                    day_key=candidate.day_key,
                    slot_indices=candidate.slot_indices,
                    room_id=candidate.room_id,
                )
        return None


@register_hard_constraint
class FacultyAvailabilityConstraint(HardConstraint):
    """Blocks placements during declared faculty unavailable days or periods."""

    id = "faculty_availability"
    description = "Sessions must respect declared faculty unavailable days/slots."

    def check(
        self,
        session: SessionSpec,
        candidate: PlacementCandidate,
        ctx: ConstraintContext,
    ) -> ConflictDetail | None:
        faculty = ctx.faculty_by_id.get(session.faculty_id)
        if faculty is None:
            return None
        for entry in faculty.unavailable:
            if entry.get("day_key") != candidate.day_key:
                continue
            blocked = entry.get("slot_indices") or []
            # Empty blocked list means the entire day is unavailable.
            if not blocked or any(idx in blocked for idx in candidate.slot_indices):
                return ConflictDetail(
                    constraint_id=self.id,
                    kind="hard",
                    message=(
                        f"Faculty {faculty.name} is unavailable on {candidate.day_key} "
                        f"for slots {list(candidate.slot_indices)}."
                    ),
                    session_id=session.session_id,
                    day_key=candidate.day_key,
                    slot_indices=candidate.slot_indices,
                    room_id=candidate.room_id,
                )
        return None


@register_hard_constraint
class HolidayCalendarConstraint(HardConstraint):
    """Prevents scheduling on configured holiday blackouts."""

    id = "holiday_calendar"
    description = "Sessions cannot be placed on blocked holiday days or slots."

    def check(
        self,
        session: SessionSpec,
        candidate: PlacementCandidate,
        ctx: ConstraintContext,
    ) -> ConflictDetail | None:
        for holiday in ctx.problem.holidays:
            if holiday.day_key and holiday.day_key != candidate.day_key:
                continue
            if not holiday.day_key and not holiday.blocked_slots:
                continue
            if not holiday.blocked_slots or any(
                idx in holiday.blocked_slots for idx in candidate.slot_indices
            ):
                return ConflictDetail(
                    constraint_id=self.id,
                    kind="hard",
                    message=(
                        f"Blocked by holiday '{holiday.name}' on {candidate.day_key} "
                        f"slots {list(candidate.slot_indices)}."
                    ),
                    session_id=session.session_id,
                    day_key=candidate.day_key,
                    slot_indices=candidate.slot_indices,
                    room_id=candidate.room_id,
                )
        return None


@register_hard_constraint
class MaxDailyFacultyLoadConstraint(HardConstraint):
    """Caps daily teaching load per instructor to prevent burnout and scheduling overload."""

    id = "max_daily_faculty_load"
    description = "Prevents exceeding a faculty member's daily teaching slot limit."
    default_params = {"fallback_max_daily_slots": 5}

    def check(
        self,
        session: SessionSpec,
        candidate: PlacementCandidate,
        ctx: ConstraintContext,
    ) -> ConflictDetail | None:
        faculty = ctx.faculty_by_id.get(session.faculty_id)
        fallback = int(ctx.params.get("fallback_max_daily_slots", 5))
        max_daily = faculty.max_daily_slots if faculty and faculty.max_daily_slots > 0 else fallback
        current_count = len(ctx.faculty_slots.get((session.faculty_id, candidate.day_key), {}))
        projected = current_count + len(candidate.slot_indices)
        if projected > max_daily:
            name = faculty.name if faculty else f"#{session.faculty_id}"
            return ConflictDetail(
                constraint_id=self.id,
                kind="hard",
                message=(
                    f"Faculty {name} would have {projected} slots on {candidate.day_key}, "
                    f"exceeding daily limit ({max_daily})."
                ),
                session_id=session.session_id,
                day_key=candidate.day_key,
                slot_indices=candidate.slot_indices,
                room_id=candidate.room_id,
            )
        return None


@register_hard_constraint
class TravelBufferConstraint(HardConstraint):
    """Leaves a buffer period when an instructor moves between distinct buildings."""

    id = "travel_buffer"
    description = "Requires a break/free slot when a faculty moves between different buildings."
    default_params = {
        "require_gap_across_buildings": True,
        "feature_flag": "enable_travel_buffer",
    }

    def check(
        self,
        session: SessionSpec,
        candidate: PlacementCandidate,
        ctx: ConstraintContext,
    ) -> ConflictDetail | None:
        if not ctx.params.get("require_gap_across_buildings", True):
            return None
        target_room = ctx.room_by_id.get(candidate.room_id)
        if target_room is None:
            return None
        occupied = ctx.faculty_slots.get((session.faculty_id, candidate.day_key), {})
        if not occupied:
            return None

        for slot_idx in candidate.slot_indices:
            for neighbor_idx in (slot_idx - 1, slot_idx + 1):
                neighbor_asgn = occupied.get(neighbor_idx)
                if neighbor_asgn is None:
                    continue
                neighbor_room = ctx.room_by_id.get(neighbor_asgn.room_id)
                if neighbor_room and neighbor_room.building != target_room.building:
                    return ConflictDetail(
                        constraint_id=self.id,
                        kind="hard",
                        message=(
                            f"Faculty #{session.faculty_id} needs a travel buffer between "
                            f"building '{neighbor_room.building}' (slot {neighbor_idx}) and "
                            f"building '{target_room.building}' (slot {slot_idx})."
                        ),
                        session_id=session.session_id,
                        day_key=candidate.day_key,
                        slot_indices=candidate.slot_indices,
                        room_id=candidate.room_id,
                    )
        return None
