"""Registry for timetable export plugins gated cleanly by feature flags."""

from __future__ import annotations

from typing import Any, Type

from config import AppConfig

from .base import TimetableExporter


class ExporterRegistry:
    """Stores export format plugins so new formats require zero route changes."""

    def __init__(self) -> None:
        self._exporters: dict[str, TimetableExporter] = {}

    def register(self, exporter: TimetableExporter) -> TimetableExporter:
        if exporter.format_id in self._exporters:
            raise ValueError(f"Duplicate exporter format_id: '{exporter.format_id}'")
        self._exporters[exporter.format_id] = exporter
        return exporter

    def list_available(self, config: AppConfig) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for exp in self._exporters.values():
            if exp.feature_flag and not config.is_enabled(exp.feature_flag, True):
                continue
            out.append(
                {
                    "format_id": exp.format_id,
                    "label": exp.label,
                    "mime_type": exp.mime_type,
                    "file_extension": exp.file_extension,
                }
            )
        return out

    def get(self, format_id: str, config: AppConfig) -> TimetableExporter:
        exporter = self._exporters.get(format_id)
        if exporter is None:
            raise KeyError(f"Unknown export format '{format_id}'.")
        if exporter.feature_flag and not config.is_enabled(exporter.feature_flag, True):
            raise RuntimeError(f"Export format '{format_id}' is disabled by feature flag.")
        return exporter


exporter_registry = ExporterRegistry()


def register_exporter(cls: Type[TimetableExporter]) -> Type[TimetableExporter]:
    """Class decorator instantiating and registering an export plugin."""
    exporter_registry.register(cls())
    return cls
