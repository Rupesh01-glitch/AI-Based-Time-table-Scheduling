"""Tests for versioned database migrations and rollback safety."""

from __future__ import annotations

import unittest

from sqlalchemy import inspect

from db import Database, get_current_version, rollback_migrations, run_migrations


class TestMigrations(unittest.TestCase):
    def test_migrate_up_down_and_reapply(self) -> None:
        database = Database("sqlite:///:memory:")
        try:
            self.assertEqual(get_current_version(database.engine), 0)

            applied = run_migrations(database.engine)
            self.assertEqual(applied, [1, 2])
            self.assertEqual(get_current_version(database.engine), 2)

            tables = set(inspect(database.engine).get_table_names())
            self.assertIn("schedule_runs", tables)
            self.assertIn("schedule_assignments", tables)
            self.assertIn("time_grids", tables)
            self.assertIn("roles", tables)
            self.assertIn("room_blocks", tables)

            # Re-running is idempotent
            self.assertEqual(run_migrations(database.engine), [])

            # Rollback v2 -> v1 drops only room_blocks while preserving v1 tables
            rolled_v1 = rollback_migrations(database.engine, target_version=1)
            self.assertEqual(rolled_v1, [2])
            self.assertEqual(get_current_version(database.engine), 1)
            tables_v1 = set(inspect(database.engine).get_table_names())
            self.assertNotIn("room_blocks", tables_v1)
            self.assertIn("schedule_runs", tables_v1)

            # Rollback v1 -> v0 drops core tables cleanly
            rolled = rollback_migrations(database.engine, target_version=0)
            self.assertEqual(rolled, [1])
            self.assertEqual(get_current_version(database.engine), 0)
            tables_after = set(inspect(database.engine).get_table_names())
            self.assertNotIn("schedule_runs", tables_after)

            # Re-apply works after rollback
            self.assertEqual(run_migrations(database.engine), [1, 2])
            self.assertEqual(get_current_version(database.engine), 2)
        finally:
            database.dispose()


if __name__ == "__main__":
    unittest.main()
