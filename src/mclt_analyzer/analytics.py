from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Any, DefaultDict, Dict, Iterable, List, Optional, Tuple

from .models import Event, EventType, MeterStatus


def build_configuration(events: List[Event], meters: List[MeterStatus]) -> List[Dict[str, Any]]:
    sent: DefaultDict[Tuple[int, str], List[Event]] = defaultdict(list)
    ack: DefaultDict[Tuple[int, str], List[Event]] = defaultdict(list)
    for event in events:
        if event.task_id is None or not event.meter_addr:
            continue
        key = (event.task_id, event.meter_addr)
        if event.event_type == EventType.CONFIG_SENT:
            sent[key].append(event)
        elif event.event_type == EventType.CONFIG_ACK:
            ack[key].append(event)

    output: List[Dict[str, Any]] = []
    for meter in meters:
        key = (meter.task_id, meter.meter_addr)
        sends, acks = sent[key], ack[key]
        successes = [e for e in acks if e.result == 0]
        failures = [e for e in acks if e.result not in (None, 0)]
        if successes:
            state = "success"
            reason = "STA已回复配置成功"
            if len(sends) > 1:
                reason = f"共下发{len(sends)}次，最终收到STA配置成功回复"
        elif failures:
            state = "explicit_failed"
            reason = f"STA明确回复失败{len(failures)}次，结果码：{','.join(str(e.result) for e in failures)}"
        elif sends:
            state = "no_reply"
            reason = f"CCO已下发配置{len(sends)}次，但日志中没有可关联的STA回复"
        else:
            state = "not_sent"
            reason = "表已加入任务档案，但日志中没有发现CCO向STA下发配置"
        attempts = []
        for event in sorted(sends + acks, key=lambda e: e.timestamp):
            attempts.append({
                "timestamp": event.timestamp.isoformat(timespec="milliseconds"),
                "kind": "sent" if event.event_type == EventType.CONFIG_SENT else "ack",
                "result": event.result,
                "ssn": event.ssn,
                "line": event.line_start,
                "message": event.message,
                "raw": event.raw,
            })
        output.append({
            "task_id": meter.task_id, "meter_addr": meter.meter_addr,
            "state": state, "reason": reason, "sent_count": len(sends),
            "ack_count": len(acks), "success_count": len(successes),
            "first_sent_at": _time(sends[0].timestamp) if sends else None,
            "last_sent_at": _time(sends[-1].timestamp) if sends else None,
            "success_at": _time(successes[-1].timestamp) if successes else None,
            "attempts": attempts,
        })
    return output


def build_periods(events: List[Event], meters: List[MeterStatus], configuration: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    config_by_meter = {(x["task_id"], x["meter_addr"]): x for x in configuration}
    eligible: DefaultDict[int, set[str]] = defaultdict(set)
    for meter in meters:
        eligible[meter.task_id].add(meter.meter_addr)

    period_events: DefaultDict[Tuple[int, datetime], List[Event]] = defaultdict(list)
    for event in events:
        if event.task_id is not None and event.freeze_time is not None and event.meter_addr:
            period_events[(event.task_id, event.freeze_time)].append(event)

    output: List[Dict[str, Any]] = []
    for (task_id, freeze), grouped in sorted(period_events.items(), key=lambda x: x[0][1], reverse=True):
        by_meter: DefaultDict[str, List[Event]] = defaultdict(list)
        for event in grouped:
            by_meter[event.meter_addr].append(event)  # type: ignore[index]
        meter_rows: List[Dict[str, Any]] = []
        for addr in sorted(eligible[task_id]):
            evs = sorted(by_meter.get(addr, []), key=lambda e: e.timestamp)
            proactive = [e for e in evs if e.event_type == EventType.DATA_PROACTIVE]
            retry_response = [e for e in evs if e.event_type == EventType.READ_RESPONSE]
            retry_sent = [e for e in evs if e.event_type == EventType.READ_SENT]
            reports = [e for e in evs if e.event_type == EventType.REPORT_SENT]
            report_acks = [e for e in evs if e.event_type == EventType.REPORT_ACK]
            config = config_by_meter.get((task_id, addr), {})
            if proactive:
                state, reason = "proactive_success", "STA主动上报分钟数据"
            elif retry_response:
                state, reason = "retry_success", f"未识别到主动上报，CCO补抄后收到数据（补抄{max(1, len(retry_sent))}次）"
            elif config.get("state") != "success":
                state, reason = "not_configured", config.get("reason", "配置状态不完整")
            elif retry_sent:
                state, reason = "retry_no_reply", f"CCO已补抄{len(retry_sent)}次，但没有收到STA数据回复"
            else:
                state, reason = "no_data", "本周期未识别到STA主动上报，也未识别到CCO补抄回复"
            data_event = (proactive or retry_response or [None])[-1]
            meter_rows.append({
                "task_id": task_id, "meter_addr": addr, "state": state, "reason": reason,
                "configuration_state": config.get("state", "unknown"),
                "configuration_reason": config.get("reason", ""),
                "data_source": "proactive" if proactive else "retry_read" if retry_response else None,
                "data_received_at": _time(data_event.timestamp) if data_event else None,
                "data_len": data_event.data_len if data_event else None,
                "retry_count": len(retry_sent),
                "report_sent": bool(reports), "report_acknowledged": bool(report_acks),
                "report_sent_at": _time(reports[-1].timestamp) if reports else None,
                "report_ack_at": _time(report_acks[-1].timestamp) if report_acks else None,
                "details": [_event_detail(e) for e in evs],
            })
        counts = defaultdict(int)
        for row in meter_rows:
            counts[row["state"]] += 1
        received = counts["proactive_success"] + counts["retry_success"]
        report_sent_meters = sum(row["report_sent"] for row in meter_rows)
        report_ack_meters = sum(row["report_acknowledged"] for row in meter_rows)
        total = len(meter_rows)
        output.append({
            "task_id": task_id, "freeze_time": freeze.isoformat(timespec="seconds"),
            "eligible_count": total, "proactive_count": counts["proactive_success"],
            "retry_success_count": counts["retry_success"], "retry_no_reply_count": counts["retry_no_reply"],
            "not_configured_count": counts["not_configured"], "no_data_count": counts["no_data"],
            "received_count": received, "missing_count": total - received,
            "report_sent_count": report_sent_meters, "report_ack_count": report_ack_meters,
            "proactive_rate": round(counts["proactive_success"] / total * 100, 1) if total else 0,
            "collection_rate": round(received / total * 100, 1) if total else 0,
            "meters": meter_rows,
        })
    return output


def build_parse_issues(events: List[Event], raw_lines: List[str], context: int = 8) -> List[Dict[str, Any]]:
    issues: List[Dict[str, Any]] = []
    for event in events:
        if event.event_type != EventType.CONFIG_ACK:
            continue
        recovered = event.details.get("address_source") == "hdc_raw_frame"
        if event.meter_addr and not recovered:
            continue
        start = max(1, event.line_start - context)
        end = min(len(raw_lines), event.line_end + context)
        context_lines = [{"line": i, "text": raw_lines[i - 1], "key": event.line_start <= i <= event.line_end} for i in range(start, end + 1)]
        decoded = event.details.get("decoded_frame", {})
        issues.append({
            "id": len(issues) + 1, "issue_type": "config_ack_address_recovered" if recovered else "orphan_config_ack", "severity": "info" if recovered else "warning",
            "title": "配置ACK地址由原始0xE2帧恢复" if recovered else "配置成功ACK无法关联STA地址", "timestamp": event.timestamp.isoformat(timespec="milliseconds"),
            "task_id": event.task_id, "ssn": event.ssn, "result": event.result,
            "source_line": event.line_start,
            "meter_addr": event.meter_addr,
            "protocol_meter_addr": decoded.get("display_addr"),
            "decoded_frame": decoded,
            "reason": "地址直接解析自ACK原始0x00E2协议帧，不依赖附近的地址打印。" if recovered else "ACK日志包含任务号、结果和SSN，但其相邻接收日志中没有可唯一识别的STA源地址。",
            "impact": "地址已按协议字段恢复并计入逐表配置统计，同时保留原文供复核。" if recovered else "无法安全确定该成功ACK属于哪块表，因此不计入逐表配置成功数。",
            "raw_lines": event.raw, "context_lines": context_lines,
        })
    return issues


def _time(value: datetime) -> str:
    return value.isoformat(timespec="milliseconds")


def _event_detail(event: Event) -> Dict[str, Any]:
    return {"timestamp": _time(event.timestamp), "type": event.event_type.value,
            "message": event.message, "line": event.line_start, "raw": event.raw,
            "confidence": event.confidence, "data_len": event.data_len, "result": event.result}
