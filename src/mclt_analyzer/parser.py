from __future__ import annotations

from collections import defaultdict, deque
from datetime import datetime
from pathlib import Path
import re
from typing import Deque, Dict, List, Optional, Tuple

from .address import normalize_meter_addr
from .models import AnalysisResult, Event, EventType, TaskDefinition
from .protocol import clean_hex, parse_1376_frame, parse_hdc_frame
from .reader import LogLine, read_lines


AFN_FN_RE = re.compile(r"p_rx->afn:(?P<afn>[0-9a-fA-F]+),fn:(?P<fn>\d+)")
TASK_CFG_ACK_RE = re.compile(
    r"task_id:(?P<task>\d+), result:(?P<result>\d+), ssn:(?P<ssn>\d+), "
    r"swi_flag:(?P<swi>\d+), period:(?P<period>\d+)"
)
CONFIG_SENT_RE = re.compile(
    r"MCLT_TASK_CFG success\.\s*(?P<meter>[0-9a-fA-F]{12}) task_id:(?P<task>\d+)"
)
BATCH_RE = re.compile(r"rx task_id (?P<task>\d+) meter_cnt (?P<count>\d+)")
DATA_ADDR_RE = re.compile(
    r"recv :data_index->src_addr (?P<meter>[0-9a-fA-F]{12}) fz_time "
    r"(?P<yy>\d{2}):(?P<mo>\d{2}):(?P<dd>\d{2}):(?P<hh>\d{2}):(?P<mi>\d{2}):(?P<ss>\d{2})"
)
DATA_TASK_RE = re.compile(r"data_index->task_id (?P<task>\d+) bufflen (?P<len>\d+)")
READ_SENT_RE = re.compile(
    r"(?P<meter>[0-9a-fA-F]{12}) task_id:(?P<task>\d+) pro_struct MCLT_TASK_DATA_READ success"
)
READ_FREEZE_RE = re.compile(
    r"recv fz_time:(?P<ss>\d{2}):(?P<mi>\d{2}):(?P<hh>\d{2}):(?P<dd>\d{2}):(?P<mo>\d{2}):(?P<yy>\d{2})"
)
READ_TASK_RE = re.compile(r"pdu->task_id (?P<task>\d+) datalen (?P<len>\d+)")
SEQ_MATCH_RE = re.compile(r"fseq:(?P<f>[0-9a-fA-F]+),sseq:(?P<s>[0-9a-fA-F]+) match")
HEX12_RE = re.compile(r"^[0-9a-fA-F]{12}$")
HEX_LINE_RE = re.compile(r"^[0-9a-fA-F]{16,}$")


class CcoLogParser:
    """Stateful parser for firmware text plus adjacent hex dumps."""

    def __init__(self) -> None:
        self.events: List[Event] = []
        self.tasks: List[TaskDefinition] = []
        self.warnings: List[str] = []
        self._event_id = 0
        self._last_hex: Optional[Tuple[LogLine, str]] = None
        self._frame_hex_chunks: List[str] = []
        self._last_hdc_frame: Optional[Tuple[LogLine, str]] = None
        self._pending_bind_task: Optional[int] = None
        self._pending_bind_remaining = 0
        self._pending_bind_meter: Optional[Tuple[str, LogLine]] = None
        self._pending_rx_addr: Optional[Tuple[str, LogLine]] = None
        self._expect_rx_addr = False
        self._pending_data: Optional[Tuple[str, datetime, LogLine]] = None
        self._pending_read_freeze: Optional[Tuple[datetime, LogLine]] = None
        self._last_read_meter: Optional[Tuple[str, int, LogLine, Event]] = None
        self._pending_report: Deque[int] = deque()
        self._last_report_event: Optional[Event] = None
        self._task_generation: Dict[int, int] = defaultdict(int)
        self._first_ts: Optional[datetime] = None
        self._last_ts: Optional[datetime] = None
        self._raw_lines: List[str] = []

    def parse(self, path: Path) -> AnalysisResult:
        path = path.resolve()
        for line in read_lines(path):
            self._raw_lines.append(line.raw)
            self._observe_time(line)
            self._parse_line(line)
        self._finalize()
        from .correlator import correlate

        meters, corr_warnings = correlate(self.events)
        from .analytics import build_configuration, build_parse_issues, build_periods
        configuration = build_configuration(self.events, meters)
        periods = build_periods(self.events, meters, configuration)
        issues = build_parse_issues(self.events, self._raw_lines)
        self.warnings.extend(corr_warnings)
        return AnalysisResult(
            source_path=str(path),
            source_size=path.stat().st_size,
            parsed_at=datetime.now(),
            first_timestamp=self._first_ts,
            last_timestamp=self._last_ts,
            events=self.events,
            tasks=self.tasks,
            meters=meters,
            warnings=list(dict.fromkeys(self.warnings)),
            issues=issues,
            configuration=configuration,
            periods=periods,
        )

    def _observe_time(self, line: LogLine) -> None:
        if not line.timestamp:
            return
        self._first_ts = self._first_ts or line.timestamp
        self._last_ts = line.timestamp

    def _add(self, line: LogLine, event_type: EventType, message: str, **kwargs) -> Event:
        self._event_id += 1
        event = Event(
            id=self._event_id,
            timestamp=line.timestamp or datetime.min,
            event_type=event_type,
            message=message,
            line_start=kwargs.pop("line_start", line.number),
            line_end=kwargs.pop("line_end", line.number),
            raw=kwargs.pop("raw", [line.raw]),
            **kwargs,
        )
        self.events.append(event)
        return event

    def _parse_line(self, line: LogLine) -> None:
        body = line.body.strip()
        if (HEX_LINE_RE.match(body) or HEX12_RE.match(body)) and len(body) % 2 == 0:
            self._last_hex = (line, body)
            if HEX12_RE.match(body):
                meter = normalize_meter_addr(body)
                if self._pending_bind_task is not None:
                    self._pending_bind_meter = (meter, line)  # type: ignore[arg-type]
                elif self._expect_rx_addr:
                    self._pending_rx_addr = (normalize_meter_addr(body, reverse=True), line)  # type: ignore[arg-type]
                    self._expect_rx_addr = False
            else:
                if body.lower().startswith(("11e2", "11e3", "11e4")):
                    self._last_hdc_frame = (line, body)
                if body.lower().startswith("68"):
                    self._frame_hex_chunks = [body]
                else:
                    self._frame_hex_chunks.append(body)
                if (self._last_report_event and self._last_report_event.task_id is None
                        and line.number - self._last_report_event.line_start <= 3):
                    self._decode_report_prefix(self._last_report_event, body)
            return

        afn_fn = AFN_FN_RE.search(body)
        if afn_fn:
            self._parse_local_command(line, int(afn_fn.group("afn"), 16), int(afn_fn.group("fn")))
            self._frame_hex_chunks.clear()
            return

        batch = BATCH_RE.search(body)
        if batch:
            task = int(batch.group("task"))
            count = int(batch.group("count"))
            self._pending_bind_task = task
            self._pending_bind_remaining = count
            self._add(line, EventType.METER_BATCH_RECEIVED, f"接收任务{task}关联档案，共{count}块表", task_id=task, details={"meter_count": count})
            return

        if "addr cfg meter ok" in body and self._pending_bind_task is not None:
            if self._pending_bind_meter:
                meter, meter_line = self._pending_bind_meter
                self._add(line, EventType.METER_BOUND, f"表{meter}加入任务{self._pending_bind_task}", task_id=self._pending_bind_task, meter_addr=meter, line_start=meter_line.number, raw=[meter_line.raw, line.raw])
                self._pending_bind_meter = None
                self._pending_bind_remaining -= 1
                if self._pending_bind_remaining <= 0:
                    self._pending_bind_task = None
            else:
                self.warnings.append(f"第{line.number}行档案成功日志缺少相邻表地址")
            return

        sent = CONFIG_SENT_RE.search(body)
        if sent:
            meter = normalize_meter_addr(sent.group("meter"))
            task = int(sent.group("task"))
            self._add(line, EventType.CONFIG_SENT, f"向表{meter}下发任务{task}配置", task_id=task, meter_addr=meter)
            return

        if "pAps_rx->src:" in body:
            # The next standalone 12-hex line is the network-order source address.
            self._expect_rx_addr = True
            return

        ack = TASK_CFG_ACK_RE.search(body)
        if ack:
            task = int(ack.group("task"))
            result = int(ack.group("result"))
            meter = self._pending_rx_addr[0] if self._pending_rx_addr else None
            start = self._pending_rx_addr[1].number if self._pending_rx_addr else line.number
            raw = [line.raw]
            details = {}
            if meter is None and self._last_hdc_frame and line.number - self._last_hdc_frame[0].number <= 8:
                decoded = parse_hdc_frame(self._last_hdc_frame[1])
                fields = decoded.fields if decoded else {}
                # Internal index follows the CCO business-log order; protocol display
                # follows the reversed six-byte address required by the HDC document.
                meter = fields.get("wire_addr")
                if meter:
                    start = self._last_hdc_frame[0].number
                    raw = [self._last_hdc_frame[0].raw, line.raw]
                    details["address_source"] = "hdc_raw_frame"
                    details["decoded_frame"] = fields
            self._add(line, EventType.CONFIG_ACK, f"表{meter or '未知'}回复任务{task}配置{'成功' if result == 0 else '失败'}", task_id=task, meter_addr=meter, result=result, ssn=int(ack.group("ssn")), period=int(ack.group("period")), line_start=start, raw=raw, details=details)
            self._pending_rx_addr = None
            return

        data = DATA_ADDR_RE.search(body)
        if data:
            meter = normalize_meter_addr(data.group("meter"))
            freeze = self._freeze_from_match(data)
            self._pending_data = (meter, freeze, line)  # type: ignore[arg-type]
            return

        data_task = DATA_TASK_RE.search(body)
        if data_task and self._pending_data:
            meter, freeze, first = self._pending_data
            task = int(data_task.group("task"))
            self._add(line, EventType.DATA_PROACTIVE, f"收到表{meter}主动上报的任务{task}分钟数据", task_id=task, meter_addr=meter, freeze_time=freeze, data_len=int(data_task.group("len")), source="proactive", line_start=first.number, raw=[first.raw, line.raw])
            self._pending_data = None
            return

        read_sent = READ_SENT_RE.search(body)
        if read_sent:
            meter = normalize_meter_addr(read_sent.group("meter"))
            task = int(read_sent.group("task"))
            sent_event = self._add(line, EventType.READ_SENT, f"向表{meter}补抄任务{task}分钟数据", task_id=task, meter_addr=meter, source="retry_read")
            self._last_read_meter = (meter, task, line, sent_event)  # type: ignore[arg-type]
            return

        read_freeze = READ_FREEZE_RE.search(body)
        if read_freeze:
            self._pending_read_freeze = (self._freeze_from_match(read_freeze), line)
            return

        read_task = READ_TASK_RE.search(body)
        if read_task and self._last_read_meter:
            meter, sent_task, sent_line, sent_event = self._last_read_meter
            task = int(read_task.group("task"))
            freeze = self._pending_read_freeze[0] if self._pending_read_freeze else None
            sent_event.freeze_time = freeze
            start = self._pending_read_freeze[1].number if self._pending_read_freeze else sent_line.number
            self._add(line, EventType.READ_RESPONSE, f"收到表{meter}补抄回复，任务{task}", task_id=task, meter_addr=meter, freeze_time=freeze, data_len=int(read_task.group("len")), source="retry_read", line_start=start)
            if task != sent_task:
                self.warnings.append(f"第{line.number}行补抄回复任务{task}与下发任务{sent_task}不一致")
            self._pending_read_freeze = None
            return

        if "rpt_mclt_struct" in body:
            self._last_report_event = self._add(line, EventType.REPORT_SENT, "CCO构造分钟数据并上报集中器", confidence="medium")
            return

        if self._last_report_event and "uarttxlen:" in body:
            return

        seq_match = SEQ_MATCH_RE.search(body)
        if seq_match:
            seq = int(seq_match.group("s"), 16)
            # A report transaction is serialized; pair with latest unacknowledged report.
            report = next((e for e in reversed(self.events) if e.event_type == EventType.REPORT_SENT and not e.details.get("acked")), None)
            if report:
                report.details["acked"] = True
                self._add(line, EventType.REPORT_ACK, f"集中器确认分钟数据上报，序号0x{seq:02X}", task_id=report.task_id, meter_addr=report.meter_addr, freeze_time=report.freeze_time, frame_seq=seq, details={"report_event_id": report.id})
            return

        if "rpt_mclt_idle" in body:
            self._add(line, EventType.IDLE_REPORT, "分钟采集周期空闲上报")

    def _parse_local_command(self, line: LogLine, afn: int, fn: int) -> None:
        if afn == 0x11 and fn == 231:
            fields = self._decode_task_config("".join(self._frame_hex_chunks))
            task_id = fields.get("task_id")
            if task_id is None:
                self.warnings.append(f"第{line.number}行F231无法解析相邻原始帧")
                return
            self._task_generation[task_id] += 1
            task = TaskDefinition(
                generation=self._task_generation[task_id], task_id=task_id,
                received_at=line.timestamp or datetime.min, enabled=bool(fields["swi"]),
                protocol=fields["protocol"], period=fields["period"],
                single_phase_items=fields.get("single_phase_items", []),
                three_phase_items=fields.get("three_phase_items", []), result=0,
            )
            self.tasks.append(task)
            self._add(line, EventType.TASK_RECEIVED, f"接收任务{task_id}配置：协议{fields['protocol']}，周期{fields['period']}分钟", task_id=task_id, protocol=fields["protocol"], period=fields["period"], details=fields)
        elif afn == 0x11 and fn == 232:
            # Detailed batch event is emitted by the following semantic log line.
            pass

    @staticmethod
    def _decode_task_config(text: str) -> Dict[str, object]:
        raw = clean_hex(text)
        if not raw or len(raw) < 38:
            return {}
        payload = raw[26:-4]
        try:
            data = bytes.fromhex(payload)
            task_id, swi, protocol, period = data[:4]
            pos = 4
            result: Dict[str, object] = {"task_id": task_id, "swi": swi, "protocol": protocol, "period": period}
            groups = ((0, "single_phase_items"), (1, "three_phase_items"), (2, "other_items"))
            for expected_type, name in groups:
                if pos >= len(data):
                    break
                meter_type = data[pos]
                if meter_type != expected_type:
                    break
                pos += 1
                count = data[pos]
                pos += 1
                items = []
                if count:
                    total_len = int.from_bytes(data[pos:pos + 2], "little")
                    pos += 2
                    for _ in range(count):
                        di = data[pos:pos + 4].hex().upper()
                        value_len = data[pos + 4]
                        pos += 5
                        items.append({"di": di, "value_len": value_len})
                    result[name] = items
                    result[name.replace("items", "expected_len")] = total_len
                else:
                    result[name] = []
            return result
        except (IndexError, ValueError):
            return {}

    @staticmethod
    def _decode_report_prefix(event: Event, text: str) -> None:
        raw = clean_hex(text)
        if not raw or not raw.startswith("68") or len(raw) < 54:
            return
        try:
            payload = bytes.fromhex(raw[26:])
            event.task_id = payload[0]
            event.meter_addr = payload[1:7].hex().upper()
            event.protocol = payload[7]
            fz = payload[8:14]
            values = [_bcd(x) for x in fz]
            event.freeze_time = datetime(2000 + values[5], values[4], values[3], values[2], values[1], values[0])
            event.frame_seq = int(raw[18:20], 16)
            event.message = f"向集中器上报表{event.meter_addr}的任务{event.task_id}分钟数据"
            event.confidence = "high"
        except (IndexError, ValueError):
            return

    @staticmethod
    def _decode_hdc_cfg_ack_addr(text: str) -> Optional[str]:
        decoded = parse_hdc_frame(text)
        return decoded.fields.get("wire_addr") if decoded else None

    @staticmethod
    def _freeze_from_match(match: re.Match[str]) -> datetime:
        return datetime(2000 + int(match.group("yy")), int(match.group("mo")), int(match.group("dd")), int(match.group("hh")), int(match.group("mi")), int(match.group("ss")))

    def _finalize(self) -> None:
        if self._pending_data:
            self.warnings.append(f"第{self._pending_data[2].number}行主动上报地址未找到后续任务字段")


def parse_log(path: Path) -> AnalysisResult:
    return CcoLogParser().parse(path)


def _bcd(value: int) -> int:
    return (value >> 4) * 10 + (value & 0x0F)
