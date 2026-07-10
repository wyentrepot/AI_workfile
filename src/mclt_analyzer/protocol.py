from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class FrameInfo:
    raw_hex: str
    family: str
    afn: Optional[int] = None
    fn: Optional[int] = None
    sequence: Optional[int] = None
    fields: Dict[str, Any] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)


def clean_hex(text: str) -> Optional[str]:
    value = "".join(text.split()).lower()
    if len(value) < 4 or len(value) % 2 or any(c not in "0123456789abcdef" for c in value):
        return None
    return value


def parse_hdc_frame(text: str) -> Optional[FrameInfo]:
    raw = clean_hex(text)
    if not raw or not raw.startswith("11e"):
        return None
    data = bytes.fromhex(raw)
    app_id = int.from_bytes(data[1:3], "little")
    if app_id not in (0xE2, 0xE3, 0xE4):
        return None
    info = FrameInfo(raw, "hdc", fields={"port": int(raw[0:2], 16), "app_id": app_id})
    if app_id == 0xE2 and len(data) >= 19:
        head = int.from_bytes(data[4:6], "little")
        version = head & 0x3F
        header_len = (head >> 6) & 0x3F
        direction = (head >> 12) & 0x01
        ssn = int.from_bytes(data[6:10], "little")
        wire_addr = data[10:16].hex().upper()
        display_addr = data[10:16][::-1].hex().upper()
        flags = data[17]
        info.fields.update({
            "security": (data[2] >> 4) & 0x0F,
            "control": data[3],
            "version": version,
            "header_len": header_len,
            "direction": direction,
            "ssn": ssn,
            "wire_addr": wire_addr,
            "display_addr": display_addr,
            "task_id": data[16],
            "enabled": flags & 0x01,
            "result": (flags >> 1) & 0x01,
            "period": data[18],
        })
    return info


def parse_1376_frame(text: str) -> Optional[FrameInfo]:
    raw = clean_hex(text)
    if not raw or not raw.startswith("68") or not raw.endswith("16"):
        return None
    # Full Q/GDW decoding is intentionally conservative. AFN/FN are normally
    # supplied by adjacent firmware log lines; sequence is stable at byte 9.
    sequence = int(raw[18:20], 16) if len(raw) >= 20 else None
    return FrameInfo(raw, "1376.2", sequence=sequence)
