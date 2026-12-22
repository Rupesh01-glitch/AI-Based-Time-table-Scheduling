# Architecture Guide

This application uses a strict, config-driven layered architecture designed so new scheduling rules, time grids, room types, RBAC permissions, views, and export formats can be added without modifying the core solver loop or risking cross-module regressions.

## 1. Layer Boundaries & Data Flow

```text
config/ (YAML + JSON Schema validation)
   │
   ▼
db/ (SQLAlchemy Core schema, versioned migrations, pure CRUD repositories)
   │
   ▼
services/ (RBAC, entities, audit, scheduling orchestration, overrides, diffs, exporters)
   │    ├──▶ constraints/ (pluggable hard & soft rule registry)
   │    └──▶ scheduler/   (MRV + soft-scored backtracking solver + diagnostics)
   ▼
api/ (thin WSGI router & REST handlers; enforces RBAC via permission mappings)
   │
   ▼
ui/ (lightweight ES-module SPA consuming /api/meta and run snapshots)
```

### Runtime Flow for Timetable Generation
1. `SchedulingService.build_problem()` reads entities, active `time_grids`, `holidays`, and the active validated `AppConfig` snapshot.
2. It emits an immutable `ScheduleProblem` DTO (`schemas/domain.py`) and computes a deterministic SHA-256 `input_hash`.
3. `TimetableSolver.solve(problem)` queries `ConstraintRegistry` for enabled hard and soft constraints (honoring `config.constraints` and `config.feature_flags`).
4. The solver emits `SolverResult(assignments, unassigned, is_partial, objective_score, stats)`. Unassigned sessions include exact `blocking_constraints` counts and sample `ConflictDetail` messages.
5. The result is persisted as an immutable `schedule_runs` snapshot (`status="draft"`) along with `input_snapshot_json` so diffs, manual override validation, and audits remain decoupled from future entity edits.

### Manual Override / Drag-Swap Flow
- `POST /api/runs/{id}/validate-move` dry-runs the proposed move/swap against the run's stored `input_snapshot` using the exact same `TimetableSolver.validate_assignments()` rule engine.
- `POST /api/runs/{id}/override` saves conflict-free edits as a **new immutable `draft` run** with `parent_run_id` pointing to the source run, preserving full history for diffing.

## 2. How to Add a New Constraint Safely

You never need to edit `scheduler/engine.py`.

1. Create or edit a module under `constraints/` (e.g., `constraints/custom_lab_pairing.py`).
2. Subclass `HardConstraint` or `SoftConstraint` and decorate with `@register_hard_constraint` or `@register_soft_constraint`:
   ```python
   from constraints.base import ConstraintContext, HardConstraint
   from constraints.registry import register_hard_constraint
   from schemas import ConflictDetail, PlacementCandidate, SessionSpec

   @register_hard_constraint
   class NoEarlyLabConstraint(HardConstraint):
       id = "no_early_lab"
       description = "Prevents specific session metadata tags from slot 0."
       default_params = {"feature_flag": "enable_no_early_lab", "blocked_slot": 0}

       def check(self, session: SessionSpec, candidate: PlacementCandidate, ctx: ConstraintContext):
           if session.metadata.get("avoid_first_slot") and ctx.params["blocked_slot"] in candidate.slot_indices:
               return ConflictDetail(self.id, "hard", f"{session.subject_code} cannot occupy first slot.")
           return None
   ```
3. Import the module inside `constraints/__init__.py` so it registers at startup.
4. Optionally add its default toggle, weight, and feature flag in `config/default_config.yaml`.
5. Add an independent unit test in `tests/test_constraints.py`.

## 3. How to Add a New Export Format

1. Create a subclass of `TimetableExporter` in `services/exporters/`.
2. Decorate it with `@register_exporter` and set `format_id`, `label`, `mime_type`, `file_extension`, and optional `feature_flag`.
3. Import the module in `services/exporters/__init__.py`. The API route `/api/runs/{id}/export/{format_id}` and the UI export buttons automatically discover it via `/api/meta`.

## 4. Database Migrations & Rollback

Migrations are tracked in `schema_migrations` (`db/migrations.py`).

- **Apply pending migrations:**
  ```python
  from db import Database, run_migrations
  database = Database("sqlite:///data/timetable.db")
  run_migrations(database.engine)
  ```
- **Rollback to a prior version (e.g., version 0):**
  ```python
  from db import Database, rollback_migrations
  database = Database("sqlite:///data/timetable.db")
  rollback_migrations(database.engine, target_version=0)
  ```
- **Adding a new migration:** Append a new `Migration(version=N, name="...", up=..., down=...)` to `MIGRATIONS` in `db/migrations.py` with both reversible `up` and `down` handlers. Verify both directions in `tests/test_migrations.py`.

## 5. Config & API Contract Stability

- All configuration edits are validated against `config/config.schema.json` before persisting to `config_snapshots`.
- Keep API payloads additive (add new optional fields rather than renaming or removing existing keys).
- Gate experimental modules behind `feature_flags` in `config/default_config.yaml`.
