from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional


class EventType(str, Enum):
    TASK_RECEIVED = "task_received"
    TASK_RESPONSE = "task_response"
    METER_BATCH_RECEIVED = "meter_batch_received"
    METER_BOUND = "meter_bound"
    CONFIG_SENT = "config_sent"
    CONFIG_ACK = "config_ack"
    DATA_PROACTIVE = "data_proactive"
    READ_SENT = "read_sent"
    READ_RESPONSE = "read_response"
    REPORT_SENT = "report_sent"
    REPORT_ACK = "report_ack"
    IDLE_REPORT = "idle_report"
    ERROR = "error"


@dataclass
class Event:
    id: int
    timestamp: datetime
    event_type: EventType
    message: str
    line_start: int
    line_end: int
    raw: List[str] = field(default_factory=list)
    task_id: Optional[int] = None
    meter_addr: Optional[str] = None
    freeze_time: Optional[datetime] = None
    protocol: Optional[int] = None
    period: Optional[int] = None
    result: Optional[int] = None
    ssn: Optional[int] = None
    frame_seq: Optional[int] = None
    data_len: Optional[int] = None
    source: Optional[str] = None
    confidence: str = "high"
    details: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self, include_raw: bool = False) -> Dict[str, Any]:
        value = asdict(self)
        value["timestamp"] = self.timestamp.isoformat(timespec="milliseconds")
        value["event_type"] = self.event_type.value
        value["freeze_time"] = (
            self.freeze_time.isoformat(timespec="seconds") if self.freeze_time else None
        )
        if not include_raw:
            value.pop("raw", None)
        return value


@dataclass
class TaskDefinition:
    generation: int
    task_id: int
    received_at: datetime
    enabled: bool
    protocol: int
    period: int
    single_phase_items: List[Dict[str, Any]] = field(default_factory=list)
    three_phase_items: List[Dict[str, Any]] = field(default_factory=list)
    result: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        value = asdict(self)
        value["received_at"] = self.received_at.isoformat(timespec="milliseconds")
        return value


@dataclass
class MeterStatus:
    task_id: int
    meter_addr: str
    bound_at: Optional[datetime] = None
    config_sent_at: Optional[datetime] = None
    config_ack_at: Optional[datetime] = None
    config_result: Optional[int] = None
    config_ssn: Optional[int] = None
    latest_freeze_time: Optional[datetime] = None
    data_received_at: Optional[datetime] = None
    collection_source: Optional[str] = None
    data_len: Optional[int] = None
    report_sent_at: Optional[datetime] = None
    report_ack_at: Optional[datetime] = None
    report_seq: Optional[int] = None
    event_ids: List[int] = field(default_factory=list)

    @property
    def config_state(self) -> str:
        if self.config_result == 0:
            return "success"
        if self.config_result is not None:
            return "failed"
        if self.config_sent_at:
            return "sent"
        if self.bound_at:
            return "bound"
        return "unknown"

    @property
    def collection_state(self) -> str:
        if self.data_received_at:
            return "received"
        return "waiting"

    @property
    def report_state(self) -> str:
        if self.report_ack_at:
            return "acknowledged"
        if self.report_sent_at:
            return "sent"
        return "waiting"

    def to_dict(self) -> Dict[str, Any]:
        value = asdict(self)
        for key in (
            "bound_at", "config_sent_at", "config_ack_at", "latest_freeze_time",
            "data_received_at", "report_sent_at", "report_ack_at",
        ):
            value[key] = value[key].isoformat(timespec="milliseconds") if value[key] else None
        value["config_state"] = self.config_state
        value["collection_state"] = self.collection_state
        value["report_state"] = self.report_state
        return value


@dataclass
class AnalysisResult:
    source_path: str
    source_size: int
    parsed_at: datetime
    first_timestamp: Optional[datetime]
    last_timestamp: Optional[datetime]
    events: List[Event]
    tasks: List[TaskDefinition]
    meters: List[MeterStatus]
    warnings: List[str]
    issues: List[Dict[str, Any]] = field(default_factory=list)
    configuration: List[Dict[str, Any]] = field(default_factory=list)
    periods: List[Dict[str, Any]] = field(default_factory=list)

    def summary(self) -> Dict[str, Any]:
        meters = self.meters
        return {
            "source_path": self.source_path,
            "source_size": self.source_size,
            "parsed_at": self.parsed_at.isoformat(timespec="seconds"),
            "first_timestamp": self.first_timestamp.isoformat(timespec="milliseconds") if self.first_timestamp else None,
            "last_timestamp": self.last_timestamp.isoformat(timespec="milliseconds") if self.last_timestamp else None,
            "event_count": len(self.events),
            "task_count": len(self.tasks),
            "meter_count": len(meters),
            "bound_count": sum(m.bound_at is not None for m in meters),
            "config_sent_count": sum(m.config_sent_at is not None for m in meters),
            "config_success_count": sum(m.config_result == 0 for m in meters),
            "config_failed_count": sum(m.config_result not in (None, 0) for m in meters),
            "data_received_count": sum(m.data_received_at is not None for m in meters),
            "proactive_count": sum(m.collection_source == "proactive" for m in meters),
            "retry_read_count": sum(m.collection_source == "retry_read" for m in meters),
            "report_sent_count": sum(m.report_sent_at is not None for m in meters),
            "report_ack_count": sum(m.report_ack_at is not None for m in meters),
            "warnings": self.warnings,
            "issue_count": len(self.issues),
        }
