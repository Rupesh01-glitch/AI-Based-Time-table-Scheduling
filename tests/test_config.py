"""Tests for config loading, schema validation, and override helpers."""

from __future__ import annotations

import unittest

from config import ConfigValidationError, load_config


class TestConfigValidation(unittest.TestCase):
    def test_default_config_loads_and_validates(self) -> None:
        cfg = load_config()
        self.assertEqual(cfg.config_version, "1.0.0")
        self.assertTrue(len(cfg.room_types) >= 1)
        self.assertTrue(len(cfg.raw["default_time_grid"]["days"]) >= 1)
        self.assertIn("admin", cfg.rbac["roles"])
        self.assertTrue(cfg.is_enabled("enable_soft_optimization"))

    def test_invalid_override_raises_validation_error(self) -> None:
        cfg = load_config()
        with self.assertRaises(ConfigValidationError):
            cfg.with_overrides({"app": {"solver_defaults": {"max_nodes": 1}}})

    def test_unknown_top_level_key_rejected(self) -> None:
        cfg = load_config()
        with self.assertRaises(ConfigValidationError):
            cfg.with_overrides({"unexpected_section": {"foo": "bar"}})

    def test_credit_rule_lookup_matches_config(self) -> None:
        cfg = load_config()
        rule = cfg.credit_rule_for(3)
        self.assertIsNotNone(rule)
        self.assertEqual(rule["default_weekly_sessions"], 3)
        self.assertIsNone(cfg.credit_rule_for(99))

    def test_feature_flag_override_produces_new_config(self) -> None:
        cfg = load_config()
        updated = cfg.with_overrides({"feature_flags": {"enable_travel_buffer": False}})
        self.assertTrue(cfg.is_enabled("enable_travel_buffer"))
        self.assertFalse(updated.is_enabled("enable_travel_buffer"))


if __name__ == "__main__":
    unittest.main()
