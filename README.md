# AI-Based Time-table Scheduling

A clean, modular, config-driven Automated Timetable Scheduling Web Application built with Python, SQLAlchemy (SQLite/MySQL-compatible), JSON Schema validation, a pluggable constraint registry, and a lightweight vanilla ES-module frontend.

## Key Capabilities

- **Zero hardcoded scheduling assumptions:** Days of the week, period counts, slot durations, breaks, room types, holiday calendars, credit rules, solver defaults, feature flags, and RBAC permission mappings live in `config/default_config.yaml` (validated by `config/config.schema.json`) and DB tables.
- **Pluggable constraint & exporter registries:** Add new hard/soft constraints (`constraints/`) or export formats (`services/exporters/`) by registering a plugin—no edits required to the solver loop or HTTP routes.
- **MRV + soft-scored backtracking solver:** Handles contiguous multi-slot blocks (e.g., labs), travel buffers across buildings, faculty load limits, availability, holidays, and soft preferences—emitting structured diagnostics explaining exactly which constraints blocked any unplaced sessions.
- **Immutable `schedule_run` snapshots:** Every generation stores `config_version`, SHA-256 `input_hash`, `status` (`draft`, `published`, `archived`), full input snapshot, and supports run-to-run diffs.
- **Real-time drag/swap conflict editor:** Dry-run validates every move or swap against the run snapshot before saving conflict-free edits as a new immutable draft revision.
- **Config-driven RBAC & audit logging:** Admin, Faculty, and Student/Viewer permissions are loaded from role mappings rather than hardcoded `if/else` checks.

## Project Structure

```text
├── config/          # default_config.yaml, config.schema.json, loader & validator
├── schemas/         # Typed DTOs (ScheduleProblem, Assignment, ConflictDetail, etc.)
├── db/              # SQLAlchemy Core schema, versioned migrations, pure repositories
├── constraints/     # Pluggable hard & soft constraints + ConstraintRegistry
├── scheduler/       # Constraint-agnostic MRV solver + diagnostics builder
├── services/        # RBAC, entities, audit, runs, overrides, diffs, importer, exporters
├── api/             # Thin WSGI router & REST API handlers
├── ui/              # Zero-build vanilla ES-module SPA consuming /api/meta
├── scripts/seed.py  # Idempotent sample data & initial published run seeder
├── tests/           # Unit, fixture-solver, migration, service, and WSGI API tests
├── main.py          # Threaded WSGI server entrypoint
└── ARCHITECTURE.md  # Data flow, plugin guides, and migration/rollback instructions
```

## Quick Start

```bash
pip install -r requirements.txt
python main.py --seed --port 8000
```

Then open `http://127.0.0.1:8000`. Use the top-right **Role** switcher to verify Admin, Faculty, and Student/Viewer permissions dynamically.

## Running Tests

```bash
python -m unittest discover -s tests -v
```

See [ARCHITECTURE.md](ARCHITECTURE.md) for extending constraints, adding exporters, and running database migrations/rollbacks.
