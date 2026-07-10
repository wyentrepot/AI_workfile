from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import re
from typing import Iterator, Optional


TIMESTAMP_RE = re.compile(
    r"^\ufeff?\[(?P<date>\d{8})-(?P<time>\d{2}:\d{2}:\d{2}):(?P<msec>\d{3})\](?P<body>.*)$"
)


@dataclass(frozen=True)
class LogLine:
    number: int
    timestamp: Optional[datetime]
    body: str
    raw: str


def read_lines(path: Path) -> Iterator[LogLine]:
    with path.open("r", encoding="utf-8-sig", errors="replace") as stream:
        last_timestamp: Optional[datetime] = None
        for number, raw in enumerate(stream, 1):
            raw = raw.rstrip("\r\n")
            match = TIMESTAMP_RE.match(raw)
            if match:
                timestamp = datetime.strptime(
                    match.group("date") + match.group("time") + match.group("msec"),
                    "%Y%m%d%H:%M:%S%f",
                )
                last_timestamp = timestamp
                body = match.group("body")
            else:
                timestamp = last_timestamp
                body = raw
            yield LogLine(number, timestamp, body, raw)
