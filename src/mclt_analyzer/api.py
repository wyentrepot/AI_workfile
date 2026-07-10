from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from threading import RLock
from typing import Any, Dict, List, Optional

from .models import AnalysisResult
from .parser import parse_log


@dataclass
class AnalysisStore:
    result: Optional[AnalysisResult] = None

    def __post_init__(self) -> None:
        self._lock = RLock()

    def analyze(self, path: Path) -> Dict[str, Any]:
        result = parse_log(path)
        with self._lock:
            self.result = result
        return result.summary()

    def overview(self) -> Dict[str, Any]:
        with self._lock:
            if not self.result:
                return {"loaded": False}
            return {
                "loaded": True,
                "summary": self.result.summary(),
                "tasks": [task.to_dict() for task in self.result.tasks],
            }

    def meters(self, task_id: Optional[int] = None, query: str = "", state: str = "") -> List[Dict[str, Any]]:
        with self._lock:
            if not self.result:
                return []
            values = self.result.meters
            if task_id is not None:
                values = [m for m in values if m.task_id == task_id]
            if query:
                query = query.upper().replace(":", "").replace("-", "")
                values = [m for m in values if query in m.meter_addr]
            if state:
                values = [m for m in values if state in (m.config_state, m.collection_state, m.report_state, m.collection_source)]
            return [meter.to_dict() for meter in values]

    def events(self, task_id: Optional[int] = None, meter: str = "", limit: int = 1000) -> List[Dict[str, Any]]:
        with self._lock:
            if not self.result:
                return []
            values = self.result.events
            if task_id is not None:
                values = [e for e in values if e.task_id == task_id]
            if meter:
                meter = meter.upper().replace(":", "").replace("-", "")
                values = [e for e in values if e.meter_addr == meter]
            return [event.to_dict(include_raw=True) for event in values[-limit:]]

    def configuration(self, task_id: Optional[int] = None) -> Dict[str, Any]:
        with self._lock:
            if not self.result:
                return {"summary": {}, "meters": []}
            rows = self.result.configuration
            if task_id is not None:
                rows = [row for row in rows if row["task_id"] == task_id]
            states = {name: sum(row["state"] == name for row in rows) for name in ("success", "no_reply", "not_sent", "explicit_failed")}
            return {"summary": {"total": len(rows), **states}, "meters": rows}

    def periods(self, task_id: Optional[int] = None) -> List[Dict[str, Any]]:
        with self._lock:
            if not self.result:
                return []
            rows = self.result.periods
            if task_id is not None:
                rows = [row for row in rows if row["task_id"] == task_id]
            return [{key: value for key, value in row.items() if key != "meters"} for row in rows]

    def period(self, task_id: int, freeze_time: str) -> Dict[str, Any]:
        with self._lock:
            if not self.result:
                return {}
            return next((row for row in self.result.periods if row["task_id"] == task_id and row["freeze_time"] == freeze_time), {})

    def issues(self) -> List[Dict[str, Any]]:
        with self._lock:
            return self.result.issues if self.result else []
