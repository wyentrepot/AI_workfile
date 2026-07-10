import re
from typing import Optional


HEX12 = re.compile(r"^[0-9a-fA-F]{12}$")


def normalize_meter_addr(value: str, reverse: bool = False) -> Optional[str]:
    """Normalize a six-byte address to the human-facing byte order."""
    clean = re.sub(r"[^0-9a-fA-F]", "", value)
    if not HEX12.match(clean):
        return None
    clean = clean.upper()
    if reverse:
        return "".join(reversed([clean[i : i + 2] for i in range(0, 12, 2)]))
    return clean


def reverse_meter_addr(value: str) -> Optional[str]:
    return normalize_meter_addr(value, reverse=True)
