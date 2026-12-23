"""Dependency-injection container assembling config, DB, solver, and services."""

from __future__ import annotations

from config import AppConfig, load_config
from constraints import ConstraintRegistry, registry as default_constraint_registry
from db import (
    AuditRepository,
    BatchRepository,
    ConfigSnapshotRepository,
    Database,
    DepartmentRepository,
    FacultyRepository,
    HolidayRepository,
    RoleRepository,
    RoomBlockRepository,
    RoomRepository,
    ScheduleRunRepository,
    SubjectRepository,
    TimeGridRepository,
    UserRepository,
    run_migrations,
)
from scheduler import TimetableSolver

from .audit_service import AuditService
from .diff_service import DiffService
from .entity_service import EntityService
from .exporters import ExporterRegistry, exporter_registry as default_exporter_registry
from .importers import ImportService
from .override_service import OverrideService
from .rbac_service import RBACService
from .room_block_service import RoomBlockService
from .scheduling_service import SchedulingService


class AppContainer:
    """Wires all application layers together cleanly without global mutable state."""

    def __init__(
        self,
        config: AppConfig | None = None,
        database_url: str | None = None,
        constraint_registry: ConstraintRegistry | None = None,
        exporter_registry: ExporterRegistry | None = None,
    ) -> None:
        self.config: AppConfig = config or load_config()
        self.database = Database(database_url or self.config.database_url)
        run_migrations(self.database.engine)

        self.constraint_registry = constraint_registry or default_constraint_registry
        self.exporter_registry = exporter_registry or default_exporter_registry

        # Repositories
        self.config_snapshots = ConfigSnapshotRepository(self.database.engine)
        self.departments = DepartmentRepository(self.database.engine)
        self.batches = BatchRepository(self.database.engine)
        self.rooms = RoomRepository(self.database.engine)
        self.room_blocks_repo = RoomBlockRepository(self.database.engine)
        self.faculty = FacultyRepository(self.database.engine)
        self.subjects = SubjectRepository(self.database.engine)
        self.time_grids = TimeGridRepository(self.database.engine)
        self.holidays = HolidayRepository(self.database.engine)
        self.roles = RoleRepository(self.database.engine)
        self.users = UserRepository(self.database.engine)
        self.runs = ScheduleRunRepository(self.database.engine)
        self.audit_repo = AuditRepository(self.database.engine)

        # Load persisted config snapshot if present, otherwise persist current default.
        active_snapshot = self.config_snapshots.get_active()
        if active_snapshot is not None and config is None:
            self.config = AppConfig(raw=active_snapshot["payload"])
        elif active_snapshot is None:
            self.config_snapshots.set_active_snapshot(
                self.config.config_version,
                self.config.to_dict(),
            )

        self.rbac = RBACService(self.roles, self.config)
        self.rbac.sync_roles_from_config(self.config)

        # Ensure a default time grid exists purely from config when DB starts empty.
        if not self.time_grids.list_all():
            default_grid = self.config.raw["default_time_grid"]
            self.time_grids.create(
                {
                    "code": default_grid["code"],
                    "name": default_grid["name"],
                    "days": default_grid["days"],
                    "slots": default_grid["slots"],
                    "is_default": True,
                }
            )

        self.audit = AuditService(self.audit_repo)
        self.solver = TimetableSolver(self.constraint_registry)
        self.entities = EntityService(
            config=self.config,
            rbac=self.rbac,
            audit=self.audit,
            departments=self.departments,
            batches=self.batches,
            rooms=self.rooms,
            faculty=self.faculty,
            subjects=self.subjects,
            time_grids=self.time_grids,
            holidays=self.holidays,
        )
        self.scheduling = SchedulingService(
            config=self.config,
            rbac=self.rbac,
            audit=self.audit,
            solver=self.solver,
            runs=self.runs,
            time_grids=self.time_grids,
            batches=self.batches,
            rooms=self.rooms,
            faculty=self.faculty,
            subjects=self.subjects,
            holidays=self.holidays,
            room_blocks=self.room_blocks_repo,
        )
        self.room_blocks = RoomBlockService(
            config=self.config,
            rbac=self.rbac,
            audit=self.audit,
            room_blocks=self.room_blocks_repo,
            rooms=self.rooms,
            time_grids=self.time_grids,
            runs=self.runs,
        )
        self.overrides = OverrideService(
            config=self.config,
            rbac=self.rbac,
            audit=self.audit,
            solver=self.solver,
            runs=self.runs,
            scheduling=self.scheduling,
        )
        self.diffs = DiffService(config=self.config, rbac=self.rbac, runs=self.runs)
        self.importers = ImportService(rbac=self.rbac, entities=self.entities)

    def update_config(self, actor, overrides: dict) -> AppConfig:
        """Validate, persist, and propagate a new configuration snapshot."""
        self.rbac.require_permission(actor, "config:write")
        new_cfg = self.config.with_overrides(overrides)
        self.config_snapshots.set_active_snapshot(new_cfg.config_version, new_cfg.to_dict())
        self.config = new_cfg
        self.rbac.config = new_cfg
        self.entities.config = new_cfg
        self.scheduling.config = new_cfg
        self.room_blocks.config = new_cfg
        self.overrides.config = new_cfg
        self.diffs.config = new_cfg
        self.rbac.sync_roles_from_config(new_cfg)
        self.audit.log(
            actor=actor,
            action="config:update",
            resource_type="config_snapshots",
            resource_id=new_cfg.config_version,
            details={"sections": sorted(overrides.keys())},
        )
        return new_cfg

    def close(self) -> None:
        self.database.dispose()
