from __future__ import annotations

import csv
import json
from pathlib import Path

from .models import AnalysisResult


def export_json(result: AnalysisResult, path: Path) -> None:
    payload = {
        "summary": result.summary(),
        "tasks": [task.to_dict() for task in result.tasks],
        "meters": [meter.to_dict() for meter in result.meters],
        "events": [event.to_dict(include_raw=True) for event in result.events],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def export_csv(result: AnalysisResult, path: Path) -> None:
    rows = [meter.to_dict() for meter in result.meters]
    fields = [key for key in rows[0] if key != "event_ids"] if rows else ["task_id", "meter_addr"]
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            row.pop("event_ids", None)
            writer.writerow(row)
