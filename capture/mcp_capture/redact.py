"""Redact typed data before storage, including JSON encoded in MCP text blocks."""

import hashlib
import hmac
import json
import re
from typing import Any

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
CARD = re.compile(r"(?<![\w.])(?:[0-9][ -]?){12,18}[0-9](?![\w.]|-[0-9])")
PHONE = re.compile(
    r"(?i)(?<!\w)(?:\+|(?:phone|mobile|tel|call|fax)\s*[:=]?\s*\+?)[0-9(][0-9 ().-]{6,23}[0-9](?!\w)"
)
BEARER = re.compile(r"(?i)\b(bearer|sk|pk|ghp|gho|xox[abp])[-_ ][A-Za-z0-9_\-\.]{8,}")
SECRET = re.compile(
    r"""(?ix)\b(?:authToken|access_token|api[_-]?key|password|secret|token|cookie)\b["']?\s*[:=]\s*["']?[^\s,;"'}]+"""
)
PHONE_KEY = re.compile(r"(?i)(phone|mobile|telephone|fax|^tel$)")
DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")


def _h(s, salt):
    return hmac.new(salt.encode(), s.encode(), hashlib.sha256).hexdigest()[:10]


def _card(text):
    digits = [int(x) for x in reversed(text) if x.isdigit()]
    return (
        13 <= len(digits) <= 19
        and sum(d if i % 2 == 0 else 2 * d - (9 if d >= 5 else 0) for i, d in enumerate(digits)) % 10 == 0
    )


def redact(value: Any, keys: tuple[str, ...], salt: str) -> tuple[Any, int]:
    count = 0

    def clean(v, depth=0):
        nonlocal count
        if depth > 64:
            count += 1
            return "[REDACTED]"
        if isinstance(v, dict):
            out = {}
            for key, item in v.items():
                if any(s in str(key).lower() for s in keys) or PHONE_KEY.search(str(key)):
                    out[key] = "[REDACTED]"
                    count += 1
                else:
                    out[key] = clean(item, depth + 1)
            return out
        if isinstance(v, list):
            return [clean(x, depth + 1) for x in v]
        if not isinstance(v, str):
            return v
        if v.lstrip().startswith(("{", "[")):
            try:
                parsed = json.loads(v)
            except (ValueError, RecursionError):
                pass
            else:
                before = count
                new = clean(parsed, depth + 1)
                return v if count == before else json.dumps(new, ensure_ascii=False)
        for rx, tag in (
            (BEARER, "SECRET"),
            (SECRET, "SECRET"),
            (EMAIL, "EMAIL"),
            (CARD, "CARD"),
            (PHONE, "PHONE"),
        ):

            def sub(m, tag=tag):
                nonlocal count
                src = m[0]
                if tag == "CARD" and not _card(src):
                    return src
                if tag == "PHONE" and (DATE.search(src) or not 8 <= sum(c.isdigit() for c in src) <= 15):
                    return src
                count += 1
                return f"[{tag}:{_h(src, salt)}]"

            v = rx.sub(sub, v)
        return v

    return clean(value), count


def truncate(value: Any, max_chars: int):
    s = json.dumps(value, ensure_ascii=False, default=str)
    if len(s) <= max_chars:
        return value, False
    half = max(1, max_chars // 2)
    return {
        "_truncated": True,
        "_chars": len(s),
        "preview": s[:half],
        "tail": s[-half:],
        "shape": list(value)[:20] if isinstance(value, dict) else type(value).__name__,
    }, True
