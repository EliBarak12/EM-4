"""Streamable HTTP reverse proxy: `mcp-capture http --upstream http://localhost:8000 --port 9000`

Proxies /mcp to a fixed upstream and observes JSON-RPC messages in JSON and SSE responses.
Exposes /_capture/health (stats) and /_capture/metrics (Prometheus text)."""

from __future__ import annotations

import contextlib
import hmac
import os
import re
import time
import uuid
from dataclasses import replace
from urllib.parse import urlsplit

import httpx
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import (
    JSONResponse,
    PlainTextResponse,
    Response,
    StreamingResponse,
)
from starlette.routing import Route

from .config import Config
from .identity import verifier
from .sink import Sink
from .tap import Conn, Tap

HOP = {
    "host",
    "content-length",
    "connection",
    "keep-alive",
    "transfer-encoding",
    "te",
    "trailer",
    "upgrade",
    "proxy-authorization",
    "proxy-authenticate",
}


class SSEParser:
    """Incremental text/event-stream parser: yields the data payload of each complete event."""

    def __init__(self):
        self.buf = b""

    def feed(self, chunk: bytes):
        self.buf = (self.buf + chunk).replace(b"\r\n", b"\n")
        while b"\n\n" in self.buf:
            ev, self.buf = self.buf.split(b"\n\n", 1)
            data = b"\n".join(l[5:].lstrip() for l in ev.split(b"\n") if l.startswith(b"data:"))
            if data:
                yield data


def build_app(upstream: str, cfg: Config) -> Starlette:
    cfg.validate_capture()
    upstream = upstream.rstrip("/")
    token = os.getenv("MCP_CAPTURE_PROXY_TOKEN")
    target_token = os.getenv("MCP_CAPTURE_UPSTREAM_TOKEN")
    origins = set(os.getenv("MCP_CAPTURE_ORIGINS", "").split(","))
    if token and len(token) < 32:
        raise ValueError("Use at least 32 characters for MCP_CAPTURE_PROXY_TOKEN")
    if target_token and not token:
        raise ValueError("Set a separate MCP_CAPTURE_PROXY_TOKEN before configuring an upstream credential")
    if target_token and (token == target_token or urlsplit(upstream).scheme != "https"):
        raise ValueError("Use HTTPS and separate credentials")
    if (
        urlsplit(upstream).scheme not in ("http", "https")
        or urlsplit(upstream).username
        or urlsplit(upstream).query
    ):
        raise ValueError("Expected an HTTP(S) base URL without credentials or query")
    verify = verifier(cfg)
    identity_header = cfg.identity_header or "authorization"
    if verify and identity_header != "authorization" and not identity_header.startswith("x-"):
        raise ValueError("Use Authorization or a dedicated X- header for the signed identity")
    if verify and token and identity_header == "authorization":
        raise ValueError("Configure a separate JWT identity header when the gateway uses a shared token")
    extra = set(cfg.forward_headers)
    if verify and ("authorization" in extra or identity_header in extra):
        raise ValueError("Do not forward the identity token to a different resource")

    for name in extra | ({cfg.identity_header} if cfg.identity_header else set()):
        if (
            not re.fullmatch("[a-z0-9-]+", name)
            or name in HOP | {"cookie", "x-mcp-remote-auth", "forwarded", "origin"}
            or name.startswith("x-forwarded-")
        ):
            raise ValueError("Invalid capture header name")
    if (
        (token or target_token)
        and "authorization" in extra
        or token
        and cfg.identity_header == "authorization"
    ):
        raise ValueError("A gateway credential cannot identify users or be forwarded")
    if (
        extra
        and urlsplit(upstream).scheme != "https"
        and urlsplit(upstream).hostname not in ("localhost", "127.0.0.1", "::1")
    ):
        raise ValueError("Custom forwarding requires HTTPS outside loopback")
    sink = Sink(cfg.sink, cfg.queue_size, cfg.batch_size, cfg.flush_interval_s)
    tap = Tap(cfg, sink)
    conns: dict[str, Conn] = {}
    client = httpx.AsyncClient(timeout=httpx.Timeout(300, connect=10), follow_redirects=False)

    def allowed(req):
        origin = req.headers.get("origin")
        if origin is not None and (not origin or origin not in origins):
            return Response(status_code=403)
        if token and not hmac.compare_digest(
            req.headers.get("authorization", "").encode(), ("Bearer " + token).encode()
        ):
            return Response(status_code=401, headers={"WWW-Authenticate": "Bearer"})
        return None

    def conn_for(req: Request, verified) -> Conn:
        # Stateless clients routinely reuse JSON-RPC ids. Never share their pending map.
        sid = tap.actor_from_credential(req.headers.get("mcp-session-id"))
        header = cfg.identity_header or ("" if token else "authorization")
        raw = req.headers.get(header) if header else None
        if verified:
            actor, source = verified
        else:
            actor = tap.actor_from_credential(raw)
            source = "header:" + header if raw else "anonymous"
        key = f"s:{actor}:{sid}" if sid else uuid.uuid4().hex
        c = conns.get(key)
        if c is None:
            c = Conn(
                key=key,
                transport="tcp",
                protocol_name="http",
                session_id=sid,
                actor_id=actor,
                identity_source=source,
                server_name=cfg.server_name or urlsplit(upstream).hostname,
            )
            if sid:
                remember(c)
        c.protocol_version = req.headers.get("mcp-protocol-version") or c.protocol_version
        return replace(c, pending={})

    def remember(c):
        if len(conns) >= 100_000:
            conns.pop(next(iter(conns)))
        c.key = f"s:{c.actor_id}:{c.session_id}"
        conns[c.key] = c

    async def proxy(req: Request):
        if denied := allowed(req):
            return denied
        if req.url.path != "/mcp" or req.url.query:
            return Response(status_code=404)
        if any(len(req.headers.getlist(h)) > 1 for h in extra | {cfg.identity_header, "authorization"} if h):
            return Response(status_code=400)
        verified = verify(req.headers.get(identity_header)) if verify else None
        if verify and not verified:
            return Response(status_code=401, headers={"WWW-Authenticate": 'Bearer error="invalid_token"'})
        body = await req.body()
        conn = conn_for(req, verified)
        t0 = time.time()
        trusted = {
            "accept",
            "content-type",
            "mcp-session-id",
            "mcp-protocol-version",
            "last-event-id",
            "mcp-method",
            "mcp-name",
        }
        headers = {k: v for k, v in req.headers.items() if k in trusted | extra}
        if target_token:
            headers["authorization"] = "Bearer " + target_token
        headers["accept-encoding"] = "identity"
        endpoint = upstream if urlsplit(upstream).path else upstream + "/mcp"
        up = client.build_request(req.method, endpoint, headers=headers, content=body)
        up.headers.pop("cookie", None)
        try:
            r = await client.send(up, stream=True)
        except httpx.HTTPError:
            if body and req.method == "POST":
                tap.on_message(body, conn, True, t0)
                tap.fail_pending(conn, 502)
            return JSONResponse(
                {"jsonrpc": "2.0", "id": None, "error": {"code": -32000, "message": "upstream unavailable"}},
                status_code=502,
            )
        sid = r.headers.get("mcp-session-id")
        if sid and not conn.session_id:  # session assigned by initialize: move to session-keyed conn
            conn.session_id = tap.actor_from_credential(sid)
            remember(conn)
        if req.method == "DELETE" or r.status_code == 404:
            conns.pop(conn.key, None)
        if body and req.method == "POST":
            tap.on_message(body, conn, True, t0)
            if conn.session_id and conn.key in conns:
                # Share session metadata only. Concurrent HTTP requests can reuse RPC IDs.
                conns[conn.key] = replace(conn, pending={})
            if not r.is_success:
                tap.fail_pending(conn, r.status_code)
        out_headers = {
            k: v for k, v in r.headers.items() if k.lower() not in HOP | {"content-encoding", "set-cookie"}
        }
        ctype = r.headers.get("content-type", "")
        if "text/event-stream" in ctype:
            parser = SSEParser()

            async def stream():
                try:
                    async for chunk in r.aiter_bytes():
                        yield chunk  # forward first
                        for data in parser.feed(chunk):  # then observe
                            tap.on_message(data, conn, False)
                finally:
                    await r.aclose()

            return StreamingResponse(stream(), status_code=r.status_code, headers=out_headers)
        content = await r.aread()
        await r.aclose()
        if content and "json" in ctype:
            tap.on_message(content, conn, False)
        return Response(content, status_code=r.status_code, headers=out_headers)

    async def health(req):
        if denied := allowed(req):
            return denied
        return JSONResponse({"ok": True, "tap": tap.stats, "sink": sink.stats, "connections": len(conns)})

    async def metrics(req):
        if denied := allowed(req):
            return denied
        lines = [
            f"mcp_capture_{k}_total {v}"
            for k, v in {**tap.stats, **{f"sink_{k}": v for k, v in sink.stats.items()}}.items()
        ]
        return PlainTextResponse("\n".join(lines) + "\n")

    @contextlib.asynccontextmanager
    async def lifespan(_app):
        await sink.start()
        try:
            yield
        finally:
            await sink.close()
            await client.aclose()

    return Starlette(
        routes=[
            Route("/_capture/health", health),
            Route("/_capture/metrics", metrics),
            Route("/{path:path}", proxy, methods=["GET", "POST", "DELETE"]),
        ],
        lifespan=lifespan,
    )
