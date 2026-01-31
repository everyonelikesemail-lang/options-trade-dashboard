from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Any, Optional

DISCLAIMER_SUBSTR = "The data provided is for informational purposes only"

_OPTION_MONEY_RE = re.compile(r"^\s*\(?\$?[\d,]+(\.\d+)?\)?\s*$")

OPTION_DESC_RE = re.compile(
    r"^(?P<sym>[A-Z.]+)\s+(?P<exp>\d{1,2}/\d{1,2}/\d{4})\s+(?P<type>Call|Put)\s+\$(?P<strike>\d+(\.\d+)?)$"
)

@dataclass(frozen=True)
class ContractKey:
    underlying: str
    expiration: date
    option_type: str  # "CALL" or "PUT"
    strike: float

    def as_str(self) -> str:
        return f"{self.underlying} {self.expiration.isoformat()} {self.option_type} {self.strike:.2f}"


def safe_int(x: Any) -> Optional[int]:
    try:
        if x is None:
            return None
        if isinstance(x, int):
            return int(x)
        s = str(x).strip()
        if s == "":
            return None
        return int(float(s))
    except Exception:
        return None


def parse_money_to_float(x: Any) -> Optional[float]:
    """
    Parse Robinhood Amount values.
      ($590.04) -> -590.04
      $1,204.43 -> 1204.43
    """
    if x is None:
        return None
    s = str(x).strip().replace("\u00a0", " ")
    if s == "":
        return None
    if not _OPTION_MONEY_RE.match(s):
        return None

    neg = False
    if s.startswith("(") and s.endswith(")"):
        neg = True
        s = s[1:-1].strip()

    s = s.replace("$", "").replace(",", "").strip()
    try:
        v = float(s)
    except Exception:
        return None
    return -v if neg else v
