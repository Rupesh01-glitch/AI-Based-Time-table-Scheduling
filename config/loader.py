"""Configuration loading, JSON Schema validation, and helper accessors."""

from __future__ import annotations

import copy
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_CONFIG_PATH = BASE_DIR / "default_config.yaml"
DEFAULT_SCHEMA_PATH = BASE_DIR / "config.schema.json"


class ConfigValidationError(ValueError):
    """Raised when configuration content fails JSON Schema validation."""


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge override mappings onto a copy of base."""
    result = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def validate_config_data(
    data: dict[str, Any],
    schema_path: Path = DEFAULT_SCHEMA_PATH,
) -> dict[str, Any]:
    """Validate raw configuration mapping against the JSON Schema."""
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(data), key=lambda err: list(err.absolute_path))
    if errors:
        messages = []
        for err in errors:
            location = ".".join(str(part) for part in err.absolute_path) or "<root>"
            messages.append(f"{location}: {err.message}")
        raise ConfigValidationError("Invalid configuration:\n- " + "\n- ".join(messages))
    return data


@dataclass
class AppConfig:
    """Validated runtime configuration wrapper with convenience accessors."""

    raw: dict[str, Any]

    @property
    def config_version(self) -> str:
        return str(self.raw["config_version"])

    @property
    def database_url(self) -> str:
        return os.environ.get("TIMETABLE_DATABASE_URL", str(self.raw["app"]["database_url"]))

    @property
    def default_grid_code(self) -> str:
        return str(self.raw["app"]["default_grid_code"])

    @property
    def run_statuses(self) -> list[str]:
        return list(self.raw["app"].get("run_statuses", ["draft", "published", "archived"]))

    @property
    def solver_defaults(self) -> dict[str, Any]:
        return dict(self.raw["app"]["solver_defaults"])

    @property
    def feature_flags(self) -> dict[str, bool]:
        return dict(self.raw["feature_flags"])

    @property
    def room_types(self) -> list[dict[str, Any]]:
        return list(self.raw["room_types"])

    @property
    def room_block_reasons(self) -> list[dict[str, Any]]:
        return list(self.raw.get("room_block_reasons", []))

    def room_block_reason_keys(self) -> set[str]:
        """Return the set of configured room block reason keys."""
        return {item["key"] for item in self.raw.get("room_block_reasons", [])}

    @property
    def credit_rules(self) -> list[dict[str, Any]]:
        return list(self.raw["credit_rules"])

    @property
    def constraints(self) -> dict[str, dict[str, Any]]:
        return copy.deepcopy(self.raw["constraints"])

    @property
    def rbac(self) -> dict[str, Any]:
        return copy.deepcopy(self.raw["rbac"])

    @property
    def ui(self) -> dict[str, Any]:
        return copy.deepcopy(self.raw["ui"])

    def is_enabled(self, flag_name: str, default: bool = False) -> bool:
        """Check whether a named feature flag is turned on."""
        return bool(self.raw["feature_flags"].get(flag_name, default))

    def room_type_keys(self) -> set[str]:
        """Return the set of configured room type keys."""
        return {item["key"] for item in self.raw["room_types"]}

    def constraint_settings(self, constraint_id: str) -> dict[str, Any]:
        """Return settings for a single constraint ID, or safe defaults."""
        return copy.deepcopy(self.raw["constraints"].get(constraint_id, {}))

    def credit_rule_for(self, credits: float) -> dict[str, Any] | None:
        """Lookup configured default session rule for a credit value."""
        for rule in self.raw["credit_rules"]:
            if float(rule["credits"]) == float(credits):
                return dict(rule)
        return None

    def with_overrides(self, overrides: dict[str, Any]) -> "AppConfig":
        """Return a new validated AppConfig with deep-merged overrides applied."""
        merged = _deep_merge(self.raw, overrides)
        validate_config_data(merged)
        return AppConfig(raw=merged)

    def to_dict(self) -> dict[str, Any]:
        """Return a deep copy of the underlying validated configuration dict."""
        return copy.deepcopy(self.raw)


def load_config(
    config_path: str | Path | None = None,
    overrides: dict[str, Any] | None = None,
    schema_path: Path = DEFAULT_SCHEMA_PATH,
) -> AppConfig:
    """Load and validate configuration from YAML/JSON with optional overrides."""
    path = Path(config_path) if config_path else Path(
        os.environ.get("TIMETABLE_CONFIG_PATH", str(DEFAULT_CONFIG_PATH))
    )
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        raw = json.loads(text)
    else:
        raw = yaml.safe_load(text) or {}
    if not isinstance(raw, dict):
        raise ConfigValidationError(f"Configuration file {path} must define a mapping at root.")
    if overrides:
        raw = _deep_merge(raw, overrides)
    validate_config_data(raw, schema_path=schema_path)
    return AppConfig(raw=raw)
