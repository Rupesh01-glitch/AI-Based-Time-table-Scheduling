"""Plugin registry allowing constraints to be added without editing the solver loop."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Type

from schemas import ScheduleProblem

from .base import HardConstraint, SoftConstraint


@dataclass(frozen=True)
class ActiveConstraint:
    """Constraint instance paired with its resolved runtime config."""

    instance: HardConstraint | SoftConstraint
    weight: float
    params: dict[str, Any]


class ConstraintRegistry:
    """Stores hard and soft constraint plugins keyed by unique constraint ID."""

    def __init__(self) -> None:
        self._hard: dict[str, HardConstraint] = {}
        self._soft: dict[str, SoftConstraint] = {}

    def register_hard(self, constraint: HardConstraint) -> HardConstraint:
        if constraint.id in self._hard or constraint.id in self._soft:
            raise ValueError(f"Duplicate constraint id: '{constraint.id}'")
        self._hard[constraint.id] = constraint
        return constraint

    def register_soft(self, constraint: SoftConstraint) -> SoftConstraint:
        if constraint.id in self._hard or constraint.id in self._soft:
            raise ValueError(f"Duplicate constraint id: '{constraint.id}'")
        self._soft[constraint.id] = constraint
        return constraint

    def list_hard(self) -> list[HardConstraint]:
        return list(self._hard.values())

    def list_soft(self) -> list[SoftConstraint]:
        return list(self._soft.values())

    def list_metadata(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for c in self._hard.values():
            items.append(
                {
                    "id": c.id,
                    "kind": "hard",
                    "description": c.description,
                    "default_enabled": c.default_enabled,
                    "default_weight": 0.0,
                    "default_params": dict(c.default_params),
                }
            )
        for c in self._soft.values():
            items.append(
                {
                    "id": c.id,
                    "kind": "soft",
                    "description": c.description,
                    "default_enabled": c.default_enabled,
                    "default_weight": c.default_weight,
                    "default_params": dict(c.default_params),
                }
            )
        return items

    def _resolve(
        self,
        constraint: HardConstraint | SoftConstraint,
        kind: str,
        problem: ScheduleProblem,
    ) -> ActiveConstraint | None:
        cfg = problem.constraint_config.get(constraint.id, {})
        enabled = bool(cfg.get("enabled", constraint.default_enabled))
        if not enabled:
            return None

        params = dict(constraint.default_params)
        params.update(cfg.get("params", {}))

        flag_name = params.get("feature_flag")
        if flag_name and not problem.feature_flags.get(str(flag_name), True):
            return None

        default_weight = getattr(constraint, "default_weight", 1.0) if kind == "soft" else 1.0
        weight = float(cfg.get("weight", default_weight))
        return ActiveConstraint(instance=constraint, weight=weight, params=params)

    def get_enabled_hard(self, problem: ScheduleProblem) -> list[ActiveConstraint]:
        result: list[ActiveConstraint] = []
        for constraint in self._hard.values():
            resolved = self._resolve(constraint, "hard", problem)
            if resolved is not None:
                result.append(resolved)
        return result

    def get_enabled_soft(self, problem: ScheduleProblem) -> list[ActiveConstraint]:
        if not problem.feature_flags.get("enable_soft_optimization", True):
            return []
        result: list[ActiveConstraint] = []
        for constraint in self._soft.values():
            resolved = self._resolve(constraint, "soft", problem)
            if resolved is not None:
                result.append(resolved)
        return result


registry = ConstraintRegistry()


def register_hard_constraint(cls: Type[HardConstraint]) -> Type[HardConstraint]:
    """Class decorator that instantiates and registers a hard constraint plugin."""
    registry.register_hard(cls())
    return cls


def register_soft_constraint(cls: Type[SoftConstraint]) -> Type[SoftConstraint]:
    """Class decorator that instantiates and registers a soft constraint plugin."""
    registry.register_soft(cls())
    return cls
