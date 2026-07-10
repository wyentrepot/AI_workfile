from __future__ import annotations

from collections import defaultdict
from typing import DefaultDict, Dict, List, Optional, Tuple

from .models import Event, EventType, MeterStatus


def correlate(events: List[Event]) -> Tuple[List[MeterStatus], List[str]]:
    meters: Dict[Tuple[int, str], MeterStatus] = {}
    warnings: List[str] = []
    reports_waiting: DefaultDict[int, List[MeterStatus]] = defaultdict(list)
    report_events: Dict[int, Event] = {}

    def get(event: Event) -> Optional[MeterStatus]:
        if event.task_id is None or not event.meter_addr:
            return None
        key = (event.task_id, event.meter_addr)
        if key not in meters:
            meters[key] = MeterStatus(event.task_id, event.meter_addr)
        meters[key].event_ids.append(event.id)
        return meters[key]

    latest_data: Optional[MeterStatus] = None
    unmatched_config_acks = 0
    for event in events:
        meter = get(event)
        if event.event_type == EventType.METER_BOUND and meter:
            meter.bound_at = event.timestamp
        elif event.event_type == EventType.CONFIG_SENT and meter:
            meter.config_sent_at = event.timestamp
        elif event.event_type == EventType.CONFIG_ACK and meter:
            meter.config_ack_at = event.timestamp
            meter.config_result = event.result
            meter.config_ssn = event.ssn
        elif event.event_type == EventType.CONFIG_ACK:
            unmatched_config_acks += 1
        elif event.event_type in (EventType.DATA_PROACTIVE, EventType.READ_RESPONSE) and meter:
            meter.data_received_at = event.timestamp
            meter.latest_freeze_time = event.freeze_time
            meter.collection_source = event.source
            meter.data_len = event.data_len
            latest_data = meter
        elif event.event_type == EventType.REPORT_SENT:
            target = get(event)
            if target is None:
                target = latest_data
                if target:
                    event.task_id = target.task_id
                    event.meter_addr = target.meter_addr
                    event.freeze_time = target.latest_freeze_time
                    event.confidence = "medium"
            if target:
                target.report_sent_at = event.timestamp
                target.event_ids.append(event.id)
                reports_waiting[event.id].append(target)
                report_events[event.id] = event
        elif event.event_type == EventType.REPORT_ACK:
            report_id = event.details.get("report_event_id")
            if report_id and reports_waiting[report_id]:
                target = reports_waiting[report_id][0]
                target.report_ack_at = event.timestamp
                target.report_seq = event.frame_seq
                target.event_ids.append(event.id)
                event.task_id = target.task_id
                event.meter_addr = target.meter_addr
                report_event = report_events.get(report_id)
                event.freeze_time = report_event.freeze_time if report_event else target.latest_freeze_time

    for meter in meters.values():
        if meter.config_ack_at and not meter.config_sent_at:
            warnings.append(f"表{meter.meter_addr}/任务{meter.task_id}有配置回复但未识别到配置下发")
        if meter.data_received_at and not meter.config_ack_at:
            warnings.append(f"表{meter.meter_addr}/任务{meter.task_id}有分钟数据但本日志未识别到配置成功")
    if unmatched_config_acks:
        warnings.append(f"有{unmatched_config_acks}条配置回复缺少可关联的相邻STA地址，已保留为孤立事件")
    return sorted(meters.values(), key=lambda m: (m.task_id, m.meter_addr)), warnings
