"""Pluggable hard constraint blocking classes inside room availability/maintenance windows."""

from __future__ import annotations

from schemas import ConflictDetail, PlacementCandidate, RoomBlockSpec, SessionSpec

from .base import ConstraintContext, HardConstraint
from .registry import register_hard_constraint


def block_matches_placement(
    block: RoomBlockSpec,
    room_id: int,
    day_key: str,
    slot_indices: tuple[int, ...] | list[int],
) -> bool:
    """Return True when an active room block overlaps the given (room, day, slots)."""
    if not block.is_active or block.room_id != room_id:
        return False
    # If a specific day_key is scoped on the block, only that day is blocked.
    if block.day_key and block.day_key != day_key:
        return False
    if block.all_day or (block.period_start is None and block.period_end is None):
        return True
    start = int(block.period_start) if block.period_start is not None else int(block.period_end)
    end = int(block.period_end) if block.period_end is not None else int(block.period_start)
    return any(start <= int(idx) <= end for idx in slot_indices)


@register_hard_constraint
class RoomMaintenanceConstraint(HardConstraint):
    """Prevents assigning sessions to a room during an active availability or maintenance block."""

    id = "room_maintenance"
    description = (
        "Prevents assigning sessions to a room during an active availability or maintenance block."
    )
    default_params = {"feature_flag": "enable_room_blocks"}

    def check(
        self,
        session: SessionSpec,
        candidate: PlacementCandidate,
        ctx: ConstraintContext,
    ) -> ConflictDetail | None:
        for block in ctx.problem.room_blocks:
            if not block_matches_placement(
                block,
                room_id=candidate.room_id,
                day_key=candidate.day_key,
                slot_indices=candidate.slot_indices,
            ):
                continue
            room = ctx.room_by_id.get(candidate.room_id)
            room_label = room.code if room else f"#{candidate.room_id}"
            window_desc = (
                "all day"
                if block.all_day or (block.period_start is None and block.period_end is None)
                else f"slots {block.period_start}-{block.period_end}"
            )
            date_desc = ""
            if block.date_start or block.date_end:
                date_desc = f" ({block.date_start or '..'} to {block.date_end or '..'})"
            note_desc = f": {block.notes}" if block.notes else ""
            return ConflictDetail(
                constraint_id=self.id,
                kind="hard",
                message=(
                    f"Room {room_label} is blocked [{block.reason_code}] on "
                    f"{candidate.day_key} {window_desc}{date_desc}{note_desc}."
                ),
                session_id=session.session_id,
                day_key=candidate.day_key,
                slot_indices=candidate.slot_indices,
                room_id=candidate.room_id,
            )
        return None
