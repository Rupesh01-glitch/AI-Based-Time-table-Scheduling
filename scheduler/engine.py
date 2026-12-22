"""MRV + soft-scored backtracking solver with partial-solve diagnostics."""

from __future__ import annotations

import time
from collections import Counter
from typing import Any

from constraints import ActiveConstraint, ConstraintContext, ConstraintRegistry, registry
from schemas import (
    Assignment,
    ConflictDetail,
    DiagnosticEntry,
    PlacementCandidate,
    ScheduleProblem,
    SessionSpec,
    SolverResult,
)


class TimetableSolver:
    """Constraint-agnostic scheduler delegating all domain rules to ConstraintRegistry."""

    def __init__(self, constraint_registry: ConstraintRegistry | None = None) -> None:
        self.registry = constraint_registry if constraint_registry is not None else registry

    def build_slot_windows(self, problem: ScheduleProblem, consecutive_slots: int) -> list[tuple[str, tuple[int, ...]]]:
        """Generate all valid contiguous teaching-slot windows purely from the time grid."""
        teaching = problem.time_grid.teaching_slots()
        windows: list[tuple[str, tuple[int, ...]]] = []
        size = max(1, consecutive_slots)
        for day in problem.time_grid.ordered_days():
            for start in range(len(teaching) - size + 1):
                chunk = teaching[start : start + size]
                indices = tuple(s.index for s in chunk)
                if all(curr == prev + 1 for prev, curr in zip(indices, indices[1:])):
                    windows.append((day.key, indices))
        return windows

    def build_candidates(
        self,
        problem: ScheduleProblem,
        session: SessionSpec,
    ) -> list[PlacementCandidate]:
        """Enumerate candidate (day, slot_window, room) tuples for a session."""
        windows = self.build_slot_windows(problem, session.consecutive_slots)
        rooms = sorted(problem.rooms.values(), key=lambda r: (r.capacity, r.code))
        return [
            PlacementCandidate(day_key=day_key, slot_indices=slot_indices, room_id=room.id)
            for day_key, slot_indices in windows
            for room in rooms
        ]

    def evaluate_candidate(
        self,
        problem: ScheduleProblem,
        existing: list[Assignment] | tuple[Assignment, ...],
        session: SessionSpec,
        candidate: PlacementCandidate,
        hard_rules: list[ActiveConstraint] | None = None,
        soft_rules: list[ActiveConstraint] | None = None,
    ) -> tuple[list[ConflictDetail], float, list[ConflictDetail]]:
        """Check all enabled hard and soft constraints against a single candidate."""
        active_hard = hard_rules if hard_rules is not None else self.registry.get_enabled_hard(problem)
        active_soft = soft_rules if soft_rules is not None else self.registry.get_enabled_soft(problem)

        hard_conflicts: list[ConflictDetail] = []
        for rule in active_hard:
            ctx = ConstraintContext(problem, existing, params=rule.params, weight=rule.weight)
            conflict = rule.instance.check(session, candidate, ctx)
            if conflict is not None:
                hard_conflicts.append(conflict)

        if hard_conflicts:
            return hard_conflicts, 0.0, []

        total_score = 0.0
        soft_notes: list[ConflictDetail] = []
        for rule in active_soft:
            ctx = ConstraintContext(problem, existing, params=rule.params, weight=rule.weight)
            delta, note = rule.instance.score(session, candidate, ctx)
            total_score += delta
            if note is not None:
                soft_notes.append(note)
        return [], total_score, soft_notes

    def validate_assignments(
        self,
        problem: ScheduleProblem,
        assignments: list[Assignment],
    ) -> list[ConflictDetail]:
        """Validate a full assignment set (used by manual override/swap workflows)."""
        session_map = {s.session_id: s for s in problem.sessions}
        hard_rules = self.registry.get_enabled_hard(problem)
        conflicts: list[ConflictDetail] = []
        placed: list[Assignment] = []
        for asgn in assignments:
            session = session_map.get(asgn.session_id)
            if session is None:
                conflicts.append(
                    ConflictDetail(
                        constraint_id="unknown_session",
                        kind="hard",
                        message=f"Assignment references unknown session '{asgn.session_id}'.",
                        session_id=asgn.session_id,
                    )
                )
                continue
            candidate = PlacementCandidate(
                day_key=asgn.day_key,
                slot_indices=asgn.slot_indices,
                room_id=asgn.room_id,
            )
            found, _, _ = self.evaluate_candidate(
                problem, placed, session, candidate, hard_rules=hard_rules, soft_rules=[]
            )
            conflicts.extend(found)
            placed.append(asgn)
        return conflicts

    def _explain_unassigned(
        self,
        problem: ScheduleProblem,
        session: SessionSpec,
        existing: list[Assignment],
        hard_rules: list[ActiveConstraint],
    ) -> DiagnosticEntry:
        max_samples = int(problem.solver_defaults.get("max_explanations_per_session", 8))
        counts: Counter[str] = Counter()
        samples: list[ConflictDetail] = []
        seen_messages: set[str] = set()

        candidates = self.build_candidates(problem, session)
        if not candidates:
            return DiagnosticEntry(
                session_id=session.session_id,
                subject_code=session.subject_code,
                subject_name=session.subject_name,
                batch_id=session.batch_id,
                faculty_id=session.faculty_id,
                reason_summary=(
                    f"No valid slot window of {session.consecutive_slots} contiguous slot(s) "
                    f"or active room exists in time grid '{problem.time_grid.code}'."
                ),
                blocking_constraints={"no_candidate_window": 1},
                sample_conflicts=(),
            )

        for candidate in candidates:
            ctx_cache: dict[int, ConstraintContext] = {}
            for idx, rule in enumerate(hard_rules):
                if idx not in ctx_cache:
                    ctx_cache[idx] = ConstraintContext(problem, existing, params=rule.params)
                conflict = rule.instance.check(session, candidate, ctx_cache[idx])
                if conflict is not None:
                    counts[conflict.constraint_id] += 1
                    if len(samples) < max_samples and conflict.message not in seen_messages:
                        samples.append(conflict)
                        seen_messages.add(conflict.message)
                    break

        top_reasons = ", ".join(f"{cid} ({cnt})" for cid, cnt in counts.most_common(3))
        summary = (
            f"All {len(candidates)} candidate placement(s) blocked; top constraints: {top_reasons}."
            if top_reasons
            else "Unable to place session within current search budget."
        )
        return DiagnosticEntry(
            session_id=session.session_id,
            subject_code=session.subject_code,
            subject_name=session.subject_name,
            batch_id=session.batch_id,
            faculty_id=session.faculty_id,
            reason_summary=summary,
            blocking_constraints=dict(counts.most_common()),
            sample_conflicts=tuple(samples),
        )

    def _feasible_scored_candidates(
        self,
        problem: ScheduleProblem,
        session: SessionSpec,
        placed: list[Assignment],
        candidate_pool: list[PlacementCandidate],
        hard_rules: list[ActiveConstraint],
        soft_rules: list[ActiveConstraint],
    ) -> list[tuple[PlacementCandidate, float]]:
        feasible: list[tuple[PlacementCandidate, float]] = []
        hard_ctxs = [ConstraintContext(problem, placed, params=r.params) for r in hard_rules]
        soft_ctxs = [
            ConstraintContext(problem, placed, params=r.params, weight=r.weight) for r in soft_rules
        ]
        for candidate in candidate_pool:
            blocked = False
            for rule, ctx in zip(hard_rules, hard_ctxs):
                if rule.instance.check(session, candidate, ctx) is not None:
                    blocked = True
                    break
            if blocked:
                continue
            score = 0.0
            for rule, ctx in zip(soft_rules, soft_ctxs):
                delta, _ = rule.instance.score(session, candidate, ctx)
                score += delta
            feasible.append((candidate, score))

        feasible.sort(key=lambda item: (-item[1], item[0].day_key, item[0].slot_indices, item[0].room_id))
        return feasible

    def solve(self, problem: ScheduleProblem) -> SolverResult:
        """Solve the scheduling problem and return assignments plus diagnostics."""
        start_time = time.monotonic()
        max_nodes = int(problem.solver_defaults.get("max_nodes", 25000))
        time_limit = float(problem.solver_defaults.get("time_limit_seconds", 15.0))
        allow_partial = bool(problem.feature_flags.get("allow_partial_runs", True))

        hard_rules = self.registry.get_enabled_hard(problem)
        soft_rules = self.registry.get_enabled_soft(problem)

        sessions = sorted(
            problem.sessions,
            key=lambda s: (-s.consecutive_slots, -s.credit_weight, s.session_id),
        )
        base_candidates: dict[str, list[PlacementCandidate]] = {
            s.session_id: self.build_candidates(problem, s) for s in sessions
        }

        nodes_explored = 0
        timed_out = False
        best_assignments: list[Assignment] = []
        best_score = float("-inf")
        best_remaining: list[SessionSpec] = list(sessions)

        def backtrack(remaining: list[SessionSpec], placed: list[Assignment], total_score: float) -> bool:
            nonlocal nodes_explored, timed_out, best_assignments, best_score, best_remaining

            if len(placed) > len(best_assignments) or (
                len(placed) == len(best_assignments) and total_score > best_score
            ):
                best_assignments = list(placed)
                best_score = total_score
                best_remaining = list(remaining)

            if not remaining:
                return True

            if nodes_explored >= max_nodes or (time.monotonic() - start_time) >= time_limit:
                timed_out = True
                return False

            # Minimum Remaining Values (MRV): choose the most constrained session first.
            best_session: SessionSpec | None = None
            best_options: list[tuple[PlacementCandidate, float]] | None = None
            for session in remaining:
                options = self._feasible_scored_candidates(
                    problem,
                    session,
                    placed,
                    base_candidates[session.session_id],
                    hard_rules,
                    soft_rules,
                )
                if not options:
                    return False
                if best_options is None or len(options) < len(best_options) or (
                    len(options) == len(best_options)
                    and (
                        -session.consecutive_slots,
                        -session.credit_weight,
                        session.session_id,
                    )
                    < (
                        -best_session.consecutive_slots,
                        -best_session.credit_weight,
                        best_session.session_id,
                    )
                ):
                    best_session = session
                    best_options = options

            assert best_session is not None and best_options is not None
            next_remaining = [s for s in remaining if s.session_id != best_session.session_id]

            for candidate, delta_score in best_options:
                nodes_explored += 1
                asgn = Assignment(
                    session_id=best_session.session_id,
                    subject_id=best_session.subject_id,
                    batch_id=best_session.batch_id,
                    faculty_id=best_session.faculty_id,
                    room_id=candidate.room_id,
                    day_key=candidate.day_key,
                    slot_indices=candidate.slot_indices,
                    soft_score=round(delta_score, 4),
                    is_manual_override=False,
                )
                placed.append(asgn)
                if backtrack(next_remaining, placed, total_score + delta_score):
                    return True
                placed.pop()
                if timed_out:
                    return False
            return False

        solved_completely = backtrack(sessions, [], 0.0) if sessions else True

        # If strict backtracking hit a dead end and partial runs are allowed, greedily maximize placements.
        if not solved_completely and allow_partial:
            greedy_placed: list[Assignment] = []
            greedy_remaining: list[SessionSpec] = []
            greedy_score = 0.0
            for session in sessions:
                options = self._feasible_scored_candidates(
                    problem,
                    session,
                    greedy_placed,
                    base_candidates[session.session_id],
                    hard_rules,
                    soft_rules,
                )
                if options:
                    candidate, delta = options[0]
                    greedy_placed.append(
                        Assignment(
                            session_id=session.session_id,
                            subject_id=session.subject_id,
                            batch_id=session.batch_id,
                            faculty_id=session.faculty_id,
                            room_id=candidate.room_id,
                            day_key=candidate.day_key,
                            slot_indices=candidate.slot_indices,
                            soft_score=round(delta, 4),
                            is_manual_override=False,
                        )
                    )
                    greedy_score += delta
                else:
                    greedy_remaining.append(session)
            if len(greedy_placed) > len(best_assignments) or (
                len(greedy_placed) == len(best_assignments) and greedy_score > best_score
            ):
                best_assignments = greedy_placed
                best_score = greedy_score
                best_remaining = greedy_remaining

        diagnostics: tuple[DiagnosticEntry, ...] = tuple(
            self._explain_unassigned(problem, session, best_assignments, hard_rules)
            for session in best_remaining
        )
        elapsed_ms = round((time.monotonic() - start_time) * 1000, 2)
        final_score = round(0.0 if best_score == float("-inf") else best_score, 4)

        stats: dict[str, Any] = {
            "total_sessions": len(sessions),
            "placed_sessions": len(best_assignments),
            "unassigned_sessions": len(diagnostics),
            "nodes_explored": nodes_explored,
            "elapsed_ms": elapsed_ms,
            "timed_out": timed_out,
            "enabled_hard_constraints": [r.instance.id for r in hard_rules],
            "enabled_soft_constraints": [r.instance.id for r in soft_rules],
        }
        return SolverResult(
            assignments=tuple(best_assignments),
            unassigned=diagnostics,
            is_partial=len(diagnostics) > 0,
            objective_score=final_score,
            stats=stats,
        )
