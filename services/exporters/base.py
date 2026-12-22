"""Base contract for pluggable timetable exporters."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ExportPayload:
    """Rendered export bytes plus HTTP metadata."""

    format_id: str
    filename: str
    mime_type: str
    content: bytes


class TimetableExporter(ABC):
    """Interface implemented by CSV, JSON, iCal, PDF/Print, or future export plugins."""

    format_id: str
    label: str
    mime_type: str
    file_extension: str
    feature_flag: str | None = None

    @abstractmethod
    def export(self, run_detail: dict[str, Any]) -> ExportPayload:
        """Render a schedule_run detail dictionary into downloadable output."""
