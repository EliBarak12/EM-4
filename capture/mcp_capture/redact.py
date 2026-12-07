"""Edge redaction: applied BEFORE anything leaves the process. Returns (value, n_redactions)."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
CARD = re.compile(r"\b(?:\d[ -]?){13,19}\b")
PHONE = re.compile(r"(?<!\w)\+?\d[\d\s().-]{7,}\d(?!\w)")
BEARER = re.compile(r"(?i)\b(bearer|sk|pk|ghp|gho|xox[abp])[-_ ][A-Za-z0-9_\-\.]{8,}")


def _h(s: str, salt: str) -> str:
    return hashlib.sha256((salt + s).encode()).hexdigest()[:10]


def redact(value: Any, keys: tuple[str, ...], salt: str, _n: list[int] | None = None) -> tuple[Any, int]:
    n = _n if _n is not None else [0]
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if any(s in str(k).lower() for s in keys):
                out[k] = "[REDACTED]"
                n[0] += 1
            else:
                out[k] = redact(v, keys, salt, n)[0]
        return out, n[0]
    if isinstance(value, list):
        return [redact(v, keys, salt, n)[0] for v in value], n[0]
    if isinstance(value, str):
        s = value
        for rx, tag in ((BEARER, "SECRET"), (EMAIL, "EMAIL"), (CARD, "CARD"), (PHONE, "PHONE")):
            def sub(m, tag=tag):
                n[0] += 1
                return f"[{tag}:{_h(m.group(0), salt)}]"  # stable pseudonym: same email -> same token
            s = rx.sub(sub, s)
        return s, n[0]
    return value, n[0]


def truncate(value: Any, max_chars: int) -> tuple[Any, bool]:
    """Keep JSON shape when small; replace with a truncated string preview when too large."""
    s = json.dumps(value, ensure_ascii=False, default=str)
    if len(s) <= max_chars:
        return value, False
    return {"_truncated": True, "_chars": len(s), "preview": s[:max_chars]}, True
