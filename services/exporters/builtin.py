"""Built-in CSV, JSON, iCal (.ics), and Printable HTML/PDF export plugins."""

from __future__ import annotations

import csv
import html
import io
import json
from datetime import datetime, timezone
from typing import Any

from .base import ExportPayload, TimetableExporter
from .registry import register_exporter


@register_exporter
class CsvExporter(TimetableExporter):
    format_id = "csv"
    label = "CSV Spreadsheet"
    mime_type = "text/csv; charset=utf-8"
    file_extension = "csv"

    def export(self, run_detail: dict[str, Any]) -> ExportPayload:
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "session_id",
                "day_key",
                "slots",
                "start_time",
                "end_time",
                "subject_code",
                "subject_name",
                "batch_code",
                "faculty_name",
                "room_code",
                "room_type",
                "building",
                "is_manual_override",
            ]
        )
        for row in run_detail.get("assignments", []):
            writer.writerow(
                [
                    row["session_id"],
                    row["day_key"],
                    "-".join(row.get("slot_labels", [])),
                    row.get("start_time", ""),
                    row.get("end_time", ""),
                    row.get("subject_code", ""),
                    row.get("subject_name", ""),
                    row.get("batch_code", ""),
                    row.get("faculty_name", ""),
                    row.get("room_code", ""),
                    row.get("room_type", ""),
                    row.get("building", ""),
                    row.get("is_manual_override", False),
                ]
            )
        return ExportPayload(
            format_id=self.format_id,
            filename=f"timetable-run-{run_detail['id']}.csv",
            mime_type=self.mime_type,
            content=buf.getvalue().encode("utf-8"),
        )


@register_exporter
class JsonExporter(TimetableExporter):
    format_id = "json"
    label = "JSON Snapshot"
    mime_type = "application/json; charset=utf-8"
    file_extension = "json"

    def export(self, run_detail: dict[str, Any]) -> ExportPayload:
        data = json.dumps(run_detail, indent=2)
        return ExportPayload(
            format_id=self.format_id,
            filename=f"timetable-run-{run_detail['id']}.json",
            mime_type=self.mime_type,
            content=data.encode("utf-8"),
        )


@register_exporter
class ICalExporter(TimetableExporter):
    format_id = "ical"
    label = "iCal (.ics)"
    mime_type = "text/calendar; charset=utf-8"
    file_extension = "ics"
    feature_flag = "enable_ical_export"

    def export(self, run_detail: dict[str, Any]) -> ExportPayload:
        dtstamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        day_order = {d["key"]: d["order"] for d in run_detail["time_grid"]["days"]}
        rfc_days = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]

        lines = [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//Modular Timetable Scheduler//EN",
            f"X-WR-CALNAME:{run_detail['label']}",
        ]
        # Reference anchor week starting Monday 2026-01-05 for recurring weekly events.
        for item in run_detail.get("assignments", []):
            order = day_order.get(item["day_key"], 0)
            day_num = 5 + (order % 7)
            start_hm = (item.get("start_time") or "09:00").replace(":", "") + "00"
            end_hm = (item.get("end_time") or "10:00").replace(":", "") + "00"
            byday = rfc_days[order % 7]
            summary = f"{item.get('subject_code', '')} - {item.get('subject_name', '')} ({item.get('batch_code', '')})"
            location = f"{item.get('room_code', '')} ({item.get('building', '')})"
            lines.extend(
                [
                    "BEGIN:VEVENT",
                    f"UID:{item['session_id']}-run{run_detail['id']}@timetable.local",
                    f"DTSTAMP:{dtstamp}",
                    f"DTSTART:202601{day_num:02d}T{start_hm}",
                    f"DTEND:202601{day_num:02d}T{end_hm}",
                    f"RRULE:FREQ=WEEKLY;BYDAY={byday}",
                    f"SUMMARY:{summary}",
                    f"LOCATION:{location}",
                    f"DESCRIPTION:Faculty: {item.get('faculty_name', '')}",
                    "END:VEVENT",
                ]
            )
        lines.append("END:VCALENDAR")
        return ExportPayload(
            format_id=self.format_id,
            filename=f"timetable-run-{run_detail['id']}.ics",
            mime_type=self.mime_type,
            content="\r\n".join(lines).encode("utf-8"),
        )


@register_exporter
class PrintableHtmlExporter(TimetableExporter):
    format_id = "print_html"
    label = "Printable / PDF View"
    mime_type = "text/html; charset=utf-8"
    file_extension = "html"
    feature_flag = "enable_pdf_print_export"

    def export(self, run_detail: dict[str, Any]) -> ExportPayload:
        days = sorted(run_detail["time_grid"]["days"], key=lambda d: d["order"])
        slots = sorted(run_detail["time_grid"]["slots"], key=lambda s: s["index"])
        grid_lookup: dict[tuple[str, int], list[dict[str, Any]]] = {}
        for item in run_detail.get("assignments", []):
            for idx in item["slot_indices"]:
                grid_lookup.setdefault((item["day_key"], idx), []).append(item)

        head_cells = "".join(f"<th>{html.escape(d['label'])}</th>" for d in days)
        body_rows: list[str] = []
        for slot in slots:
            if slot.get("is_break"):
                body_rows.append(
                    f"<tr class='break'><td class='slot'>{html.escape(slot['label'])}<br><small>"
                    f"{html.escape(slot['start_time'])}-{html.escape(slot['end_time'])}</small></td>"
                    f"<td colspan='{len(days)}'>Break</td></tr>"
                )
                continue
            tds = []
            for day in days:
                items = grid_lookup.get((day["key"], slot["index"]), [])
                cell_html = "".join(
                    f"<div class='card'><strong>{html.escape(it['subject_code'])}</strong> "
                    f"({html.escape(it['batch_code'])})<br>{html.escape(it['faculty_name'])}"
                    f" &middot; {html.escape(it['room_code'])}</div>"
                    for it in items
                )
                tds.append(f"<td>{cell_html}</td>")
            body_rows.append(
                f"<tr><td class='slot'>{html.escape(slot['label'])}<br><small>"
                f"{html.escape(slot['start_time'])}-{html.escape(slot['end_time'])}</small></td>"
                f"{''.join(tds)}</tr>"
            )

        page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{html.escape(run_detail['label'])}</title>
<style>
  body {{ font-family: system-ui, sans-serif; margin: 24px; color: #0f172a; }}
  h1 {{ margin-bottom: 4px; }}
  .meta {{ color: #475569; font-size: 13px; margin-bottom: 16px; }}
  table {{ width: 100%; border-collapse: collapse; table-layout: fixed; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 8px; vertical-align: top; font-size: 12px; }}
  th {{ background: #1e293b; color: #fff; }}
  td.slot {{ width: 100px; background: #f8fafc; font-weight: 600; }}
  tr.break td {{ background: #f1f5f9; text-align: center; color: #64748b; font-style: italic; }}
  .card {{ background: #eef2ff; border-left: 3px solid #4f46e5; padding: 4px 6px; margin-bottom: 4px; border-radius: 3px; }}
  @media print {{ body {{ margin: 8px; }} button {{ display: none; }} }}
</style>
</head>
<body>
  <button onclick="window.print()" style="float:right;padding:6px 12px;">Print / Save PDF</button>
  <h1>{html.escape(run_detail['label'])}</h1>
  <div class="meta">
    Run #{run_detail['id']} &middot; Status: {html.escape(run_detail['status'])} &middot;
    Config v{html.escape(run_detail['config_version'])} &middot;
    Hash: <code>{html.escape(run_detail['input_hash'][:12])}</code>
  </div>
  <table>
    <thead><tr><th>Period</th>{head_cells}</tr></thead>
    <tbody>{''.join(body_rows)}</tbody>
  </table>
</body>
</html>"""
        return ExportPayload(
            format_id=self.format_id,
            filename=f"timetable-run-{run_detail['id']}.html",
            mime_type=self.mime_type,
            content=page.encode("utf-8"),
        )
