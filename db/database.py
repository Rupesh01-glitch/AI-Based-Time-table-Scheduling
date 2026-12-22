"""SQLAlchemy engine and connection factory supporting SQLite and MySQL."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.pool import StaticPool


def _ensure_sqlite_parent_dir(database_url: str) -> None:
    if database_url.startswith("sqlite:///") and not database_url.startswith("sqlite:///:memory:"):
        raw_path = database_url.replace("sqlite:///", "", 1)
        Path(raw_path).resolve().parent.mkdir(parents=True, exist_ok=True)


class Database:
    """Thin wrapper managing the SQLAlchemy Engine and SQLite foreign-key pragmas."""

    def __init__(self, database_url: str = "sqlite:///data/timetable.db") -> None:
        self.database_url = database_url
        _ensure_sqlite_parent_dir(database_url)

        kwargs: dict = {"future": True}
        if database_url == "sqlite:///:memory:":
            kwargs["connect_args"] = {"check_same_thread": False}
            kwargs["poolclass"] = StaticPool
        elif database_url.startswith("sqlite:///"):
            kwargs["connect_args"] = {"check_same_thread": False}

        self.engine: Engine = create_engine(database_url, **kwargs)
        if database_url.startswith("sqlite"):
            @event.listens_for(self.engine, "connect")
            def _enable_sqlite_fk(dbapi_connection, _connection_record) -> None:
                cursor = dbapi_connection.cursor()
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.close()

    def dispose(self) -> None:
        """Close pooled connections cleanly."""
        self.engine.dispose()
