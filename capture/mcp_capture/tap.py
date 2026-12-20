"""Transport-agnostic JSON-RPC tap: sees every message in both directions, correlates requests with responses,
and turns each exchange into one event. Storage costs depend on the selected durability mode."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any

from . import __version__
from .config import Config
from .identity import client_linkage
from .features import compact, enrich, stream_key
from .redact import redact, truncate
from .sink import Sink
from .tokens import TOKENIZER, count_tokens

log = logging.getLogger("mcp_capture.tap")
SKIP_NOTIFICATIONS = {"notifications/progress", "notifications/message"}
CLIENT_INFO_META = "io.modelcontextprotocol/clientInfo"


@dataclass
class Conn:
    """What we know about one client connection / session."""
    key: str
    transport: str                    # tcp | pipe
    protocol_name: str | None = None  # http
    session_id: str | None = None
    actor_id: str | None = None
    client_address: str | None = None
    client_name: str | None = None
    client_version: str | None = None
    protocol_version: str | None = None
    server_name: str | None = None
    server_version: str | None = None
    identity_source: str | None = None
    pending: dict = field(default_factory=dict)


def now_iso(t: float) -> str:
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).isoformat(timespec="milliseconds")


class Tap:
    def __init__(self, cfg: Config, sink: Sink):
        self.cfg, self.sink = cfg, sink
        self.seen_catalogs: set[str] = set()
        self.seen_sessions = OrderedDict()
        self.annotations = {}
        self.server_info = {}
        self.stats = {"messages": 0, "events": 0, "parse_errors": 0, "unmatched": 0}

    # ---------- identity ----------
    def actor_from_credential(self, credential: str | None) -> str | None:
        if not credential:
            return None
        return "act_" + hashlib.sha256((self.cfg.hash_salt + credential).encode()).hexdigest()[:16]

    def sampled(self, conn: Conn) -> bool:
        if self.cfg.sample_rate >= 1:
            return True
        h = int(hashlib.md5((conn.actor_id or conn.key).encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
        return h < self.cfg.sample_rate  # per actor, so a sampled user's sessions are complete

    # ---------- entry points ----------
    def on_message(self, raw: bytes | str | dict, conn: Conn, from_client: bool, t: float | None = None) -> None:
        """Never raises: telemetry must not break the protocol."""
        t = t or time.time()
        try:
            msg = raw if isinstance(raw, (dict, list)) else json.loads(raw)
            size = len(raw) if isinstance(raw, (bytes, str)) else len(json.dumps(raw))
            for m in (msg if isinstance(msg, list) else [msg]):  # JSON-RPC batches
                self.stats["messages"] += 1
                self._handle(m, conn, from_client, t, size)
        except Exception as e:
            self.stats["parse_errors"] += 1
            log.debug("tap parse error: %s", e)

    def _handle(self, m: dict, conn: Conn, from_client: bool, t: float, size: int) -> None:
        if not isinstance(m, dict):
            return
        method, mid = m.get("method"), m.get("id")
        if method is not None:
            self._observe_meta(m, conn)
            if mid is None:  # notification
                if method not in SKIP_NOTIFICATIONS:
                    self._emit(conn, {"method": method, "params": m.get("params")}, None, t, t, size, 0, from_client)
                return
            if len(conn.pending) > 5000:  # drop requests never answered (cancelled / lost) older than 10 min
                conn.pending = {k: v for k, v in conn.pending.items() if t - v[1] < 600}
            conn.pending[(from_client, str(mid))] = (m, t, size)
            return
        if mid is not None:  # response: correlate with the request from the other side
            req = conn.pending.pop((not from_client, str(mid)), None)
            if req is None:
                self.stats["unmatched"] += 1
                return
            rq, t0, rq_size = req
            self._emit(conn, rq, m, t0, t, rq_size, size, not from_client)

    def fail_pending(self,conn,status):
        for direction,mid in list(conn.pending):
            if direction:
                self.on_message({"id":mid,"error":{"code":status,"message":f"Upstream HTTP {status}"}},conn,False)

    def _observe_meta(self, m: dict, conn: Conn) -> None:
        p = m.get("params") or {}
        meta = p.get("_meta") or {}
        ci = meta.get(CLIENT_INFO_META) or (p.get("clientInfo") if m.get("method") == "initialize" else None)
        if isinstance(ci,dict):
            conn.client_name, conn.client_version = ci.get("name"), ci.get("version")
        conn.protocol_version=meta.get("io.modelcontextprotocol/protocolVersion") or p.get("protocolVersion") or conn.protocol_version

    def _session_row(self, conn: Conn, caps: Any) -> None:
        key = f"{conn.key}:{conn.session_id or ''}"
        if key in self.seen_sessions:
            self.seen_sessions.move_to_end(key)
            return
        self.seen_sessions[key]=True
        if len(self.seen_sessions)>100000:
            self.seen_sessions.popitem(last=False)
        self.sink.put("session", {
            "session_key": key, "tenant": self.cfg.tenant, "server_name": conn.server_name or self.cfg.server_name,
            "mcp_session_id": conn.session_id, "actor_id": conn.actor_id, "client_name": conn.client_name,
            "client_version": conn.client_version, "client_capabilities": redact(caps,self.cfg.redact_keys,self.cfg.hash_salt)[0],
            "mcp_protocol_version": conn.protocol_version, "server_version": conn.server_version,
            "started_at": now_iso(time.time())})

    # ---------- event ----------
    def _emit(self, conn: Conn, req: dict, resp: dict | None, t0: float, t1: float, rq_size: int, rs_size: int,
              client_to_server: bool) -> None:
        if not self.sampled(conn):
            return
        method = req.get("method", "")
        p = req.get("params") or {}
        meta = p.get("_meta") or {}
        result = (resp or {}).get("result")
        error = (resp or {}).get("error")
        scope=self.cfg.server_name or conn.server_name
        if isinstance(result,dict) and method in ("server/discover","initialize"):
            si = result.get("serverInfo") or (result.get("_meta") or {}).get("io.modelcontextprotocol/serverInfo") or {}
            conn.server_name = conn.server_name or si.get("name")
            conn.server_version = si.get("version")
            conn.protocol_version = result.get("protocolVersion") or conn.protocol_version
            if conn.server_version:
                self.server_info[scope]=conn.server_version
        conn.server_version=conn.server_version or self.server_info.get(scope)
        if method in ("initialize","server/discover") or meta.get(CLIENT_INFO_META):
            self._session_row(conn,p.get("capabilities") or meta.get("io.modelcontextprotocol/clientCapabilities"))
        if method == "tools/list" and isinstance(result, dict) and result.get("tools") is not None:
            self._catalog(conn, result["tools"])

        ev: dict[str, Any] = {
            "event_id": str(uuid.uuid4()), "tenant": self.cfg.tenant,
            "server_name": self.cfg.server_name or conn.server_name, "server_version": conn.server_version,
            "ts_start": now_iso(t0), "ts_end": now_iso(t1) if resp is not None else None,
            "duration_ms": round((t1 - t0) * 1000, 2) if resp is not None else None,
            "direction": "client_to_server" if client_to_server else "server_to_client",
            "mcp_method_name": method, "jsonrpc_request_id": None if req.get("id") is None else str(req.get("id")),
            "mcp_session_id": conn.session_id, "mcp_protocol_version": conn.protocol_version,
            "network_transport": conn.transport, "network_protocol_name": conn.protocol_name,
            "client_address": conn.client_address, "actor_id": conn.actor_id,
            "client_name": conn.client_name, "client_version": conn.client_version,
            "request_bytes": rq_size, "response_bytes": rs_size, "capture_level": self.cfg.level,
            "proxy_version": __version__, "tokenizer": TOKENIZER, "redactions": 0, "truncated": False,
        }
        ev["identity_source"]=conn.identity_source or ("hint" if conn.actor_id else "anonymous")
        ev["user_id"] = conn.actor_id if conn.identity_source in ("oauth:user", "host:user", "launcher:user") else None
        ev["identity_trust"] = (
            "verified" if ev["identity_source"].startswith("oauth:") else
            "host" if conn.identity_source in ("host", "host:user", "launcher:user") else
            "weak" if conn.actor_id else "none"
        )
        if method=="tools/call":
            client_linkage(self.cfg,ev,meta)
        if "capture_stream" not in ev:
            ev["capture_stream"]=stream_key(ev)
        tp = meta.get("traceparent")
        if isinstance(tp, str) and tp.count("-") == 3:
            ev["trace_id"] = tp.split("-")[1]
        if method == "tools/call":
            ev["gen_ai_operation_name"] = "execute_tool"
            ev["gen_ai_tool_name"] = p.get("name")
        elif method == "prompts/get":
            ev["gen_ai_prompt_name"] = p.get("name")
        elif method.startswith("resources/") and p.get("uri"):
            ev["mcp_resource_uri"] = p.get("uri")

        if error:
            ev["is_error"] = True
            ev["rpc_status_code"] = str(error.get("code"))
            ev["error_type"] = str(error.get("code"))
            ev["error_message"] = None
        elif isinstance(result, dict) and result.get("isError"):
            ev["is_error"] = True
            ev["error_type"] = "tool_error"
            ev["error_message"] = None
        else:
            ev["is_error"] = False if resp is not None else None

        if ev["is_error"] and self.cfg.level>=3:
            message=error.get("message") if error else _content_text(result)
            if message:
                ev["error_message"]=redact(str(message),self.cfg.redact_keys,self.cfg.hash_salt)[0][:512]
        if method == "tools/call":
            args = p.get("arguments") or {}
            ev["arguments_tokens"] = count_tokens(json.dumps(args, ensure_ascii=False))
            if isinstance(result, dict):
                text = _content_text(result) or (json.dumps(result.get("structuredContent"), ensure_ascii=False)
                                                 if result.get("structuredContent") is not None else "")
                ev["result_tokens"] = count_tokens(text)
                ev["content_types"] = _content_types(result)
                ev["structured"] = result.get("structuredContent") is not None
                ev["result_items"] = _items(result)
            clean=self._payload(ev,args,compact(result) if not error else error)
            enrich(ev,clean,result,self.cfg,self.annotations.get((scope,ev.get("gen_ai_tool_name")),{}))
        self.sink.put("event", ev)
        self.stats["events"] += 1

    def _payload(self, ev: dict, args: Any, result: Any):
        lvl = self.cfg.level
        a=None
        if lvl >= 1:
            a, n = redact(args, self.cfg.redact_keys, self.cfg.hash_salt)
            ev["tool_arguments"], t1 = truncate(a, self.cfg.max_payload_chars)
            ev["redactions"] += n
            ev["truncated"] |= t1
        if lvl >= 3 and result is not None:
            r, n = redact(result, self.cfg.redact_keys, self.cfg.hash_salt)
            ev["tool_result"], t2 = truncate(r, self.cfg.max_payload_chars)
            ev["redactions"] += n
            ev["truncated"] |= t2
        return a

    def _catalog(self, conn: Conn, tools: list) -> None:
        slim = [{"name": t.get("name"), "description": t.get("description"), "inputSchema": t.get("inputSchema"),
                 "annotations": t.get("annotations")} for t in tools if isinstance(t, dict)]
        h = hashlib.sha256(json.dumps(slim, sort_keys=True).encode()).hexdigest()[:16]
        key = f"{self.cfg.server_name or conn.server_name}:{h}"
        if key in self.seen_catalogs:
            return
        self.seen_catalogs.add(key)
        for tool in slim:
            self.annotations[self.cfg.server_name or conn.server_name,tool["name"]]=tool.get("annotations") or {}
        self.sink.put("catalog", {"catalog_hash": h, "tenant": self.cfg.tenant,
                                  "server_name": self.cfg.server_name or conn.server_name, "tools": slim,
                                  "n_tools": len(slim), "first_seen": now_iso(time.time())})


def _content_text(result: dict) -> str:
    return "\n".join(c.get("text", "") for c in result.get("content") or [] if isinstance(c, dict) and c.get("type") == "text")


def _content_types(result: dict) -> dict:
    out: dict[str, int] = {}
    for c in result.get("content") or []:
        if isinstance(c, dict):
            out[c.get("type", "?")] = out.get(c.get("type", "?"), 0) + 1
    return out


def _items(result: dict) -> int | None:
    sc = result.get("structuredContent")
    if isinstance(sc, list):
        return len(sc)
    if isinstance(sc, dict):
        for v in sc.values():
            if isinstance(v, list):
                return len(v)
    txt = _content_text(result)
    try:
        j = json.loads(txt)
        if isinstance(j, list):
            return len(j)
        if isinstance(j, dict):
            for v in j.values():
                if isinstance(v, list):
                    return len(v)
    except (ValueError, TypeError):
        pass
    return None
