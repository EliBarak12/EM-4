"""Safe, low-cardinality projections for the local analytics worker."""

import hashlib
import hmac
import json
import re
from datetime import date


def stream_key(row):
    session = row.get("mcp_session_id")
    actor = row.get("actor_id")
    # Preserve host message linkage. Explicit host sessions distinguish concurrent conversations.
    if session and (session.startswith("msg_") or row.get("network_transport") == "internal"):
        return session
    # An application credential or opaque bearer may be shared across many users.
    if row.get("identity_source") in ("oauth:principal", "header:authorization"):
        return "anon"
    if row.get("mcp_protocol_version") == "2026-07-28" and not actor:
        return "anon"
    if actor and row.get("network_transport") != "internal":
        key = [actor, row.get("client_name")]
        return "client_" + hashlib.sha256(json.dumps(key).encode()).hexdigest()[:32]
    return session or actor or "anon"


def payload(result):
    if not isinstance(result, dict):
        return None
    if result.get("structuredContent") is not None:
        return result["structuredContent"]
    blocks = result.get("content")
    if isinstance(blocks, list) and len(blocks) == 1 and isinstance(blocks[0], dict):
        try:
            return json.loads(blocks[0].get("text", ""))
        except (TypeError, ValueError):
            pass


def compact(result):
    if not isinstance(result, dict) or result.get("structuredContent") is None:
        return result
    blocks = result.get("content")
    if (
        isinstance(blocks, list)
        and len(blocks) == 1
        and isinstance(blocks[0], dict)
        and set(blocks[0]) <= {"type", "text"}
    ):
        other = payload({"content": blocks})
        if json.dumps(other, sort_keys=True) == json.dumps(result["structuredContent"], sort_keys=True):
            return {k: v for k, v in result.items() if k != "content"}
    return result


def enrich(ev, args, result, cfg, annotations):
    name = ev.get("gen_ai_tool_name") or "unknown"
    value = payload(result)
    for part in cfg.status_path.split("."):
        value = value.get(part) if isinstance(value, dict) else None
    empty = ev.get("result_items") == 0 or (isinstance(value, str) and value.lower() in cfg.empty_statuses)
    ev.update(
        domain=re.split(r"[-_./:]", name, 1)[0][:80],
        read_only=annotations.get("readOnlyHint"),
        result_empty=None if ev["is_error"] else empty,
        result_status="error" if ev["is_error"] else "no_data" if empty else "ok",
    )
    safe = args if isinstance(args, dict) and cfg.level else {}
    fields = sorted(safe)[:64]
    ev["call_signature"] = name + "(" + ",".join(k[:80] for k in fields) + ")"
    if not cfg.level:
        return
    canonical = json.dumps([cfg.tenant, ev["server_name"], name, safe], sort_keys=True, ensure_ascii=False)
    ev["args_hash"] = hmac.new(cfg.hash_salt.encode(), canonical.encode(), hashlib.sha256).hexdigest()
    buckets = {}
    for k in cfg.bucket_keys:
        v = safe.get(k)
        if isinstance(v, (int, float, bool, str)) and "[" not in str(v) and len(str(v)) <= 80:
            buckets[k] = str(v)
    for lo, hi in (("from", "to"), ("startDate", "endDate"), ("start_date", "end_date")):
        try:
            days = (date.fromisoformat(safe[hi]) - date.fromisoformat(safe[lo])).days
            if days >= 0:
                buckets["window"] = str(days) + "d"
                break
        except (KeyError, ValueError, TypeError):
            continue
    ev["arg_buckets"] = buckets
