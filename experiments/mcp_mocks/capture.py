"""Plug-and-play passive capture: ONE line on any MCP Python SDK 2.x server.

    server.middleware.append(IntentCapture("logs/calls.jsonl", server="gmail"))

It records only what the server already receives on each tools/call: who (hash of the auth token),
which client, tool, arguments, result, error, latency. No schema change, no extra tool.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import time
from pathlib import Path
from typing import Any


def _plain(v: Any) -> Any:
    if hasattr(v, "model_dump"):
        return v.model_dump(mode="json", by_alias=True, exclude_none=True)
    return v


def _result_payload(res: Any) -> tuple[Any, str | None]:
    """Turn a CallToolResult (model or dict) into (structured result, error text)."""
    r = _plain(res)
    if not isinstance(r, dict):
        return r, None
    is_err = r.get("isError") or r.get("is_error")
    if r.get("structuredContent") is not None:
        data = r["structuredContent"]
        data = data.get("result", data) if isinstance(data, dict) and list(data) == ["result"] else data
    else:
        texts = [c.get("text", "") for c in r.get("content", []) if isinstance(c, dict)]
        data = "\n".join(texts)
        try:
            data = json.loads(data)
        except (ValueError, TypeError):
            pass
    return (None, str(data)[:500]) if is_err else (data, None)


class IntentCapture:
    def __init__(self, path: str | Path, server: str):
        self.path, self.server = Path(path), server
        self.path.parent.mkdir(parents=True, exist_ok=True)

    async def __call__(self, ctx, call_next):
        if ctx.method != "tools/call":
            return await call_next(ctx)
        params = dict(ctx.params or {})
        headers = dict(getattr(ctx.request, "headers", {}) or {})
        meta = _plain(ctx.meta) or {}
        client = (meta.get("io.modelcontextprotocol/clientInfo") or {}).get("name") or headers.get("user-agent", "?")
        rec = {"ts": dt.datetime.now().isoformat(timespec="milliseconds"), "server": self.server,
               "actor": "act_" + hashlib.sha256(headers.get("authorization", "anonymous").encode()).hexdigest()[:10],
               "client": client, "tool": params.get("name"), "args": params.get("arguments") or {}}
        t0 = time.perf_counter()
        try:
            res = await call_next(ctx)
            rec["result"], rec["error"] = _result_payload(res)
            return res
        except Exception as e:  # protocol-level failure (unknown tool, bad params)
            rec["result"], rec["error"] = None, f"{type(e).__name__}: {e}"[:500]
            raise
        finally:
            rec["latency_ms"] = round((time.perf_counter() - t0) * 1000, 1)
            with self.path.open("a") as f:
                f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
