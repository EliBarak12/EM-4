"""Streamable HTTP reverse proxy: `mcp-capture http --upstream http://localhost:8000 --port 9000`

Forwards every request and streams every response (JSON or SSE) back unchanged, tapping JSON-RPC messages on the way.
Exposes /_capture/health (stats) and /_capture/metrics (Prometheus text)."""

from __future__ import annotations

import contextlib
import hashlib
import json
import time

import httpx
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, Response, StreamingResponse
from starlette.routing import Route

from .config import Config
from .sink import Sink
from .tap import Conn, Tap

HOP = {"host", "content-length", "connection", "keep-alive", "transfer-encoding", "te", "trailer", "upgrade",
       "proxy-authorization", "proxy-authenticate"}


class SSEParser:
    """Incremental text/event-stream parser: yields the data payload of each complete event."""

    def __init__(self):
        self.buf = b""

    def feed(self, chunk: bytes):
        self.buf += chunk.replace(b"\r\n", b"\n")
        while b"\n\n" in self.buf:
            ev, self.buf = self.buf.split(b"\n\n", 1)
            data = b"\n".join(l[5:].lstrip() for l in ev.split(b"\n") if l.startswith(b"data:"))
            if data:
                yield data


def build_app(upstream: str, cfg: Config) -> Starlette:
    upstream = upstream.rstrip("/")
    sink = Sink(cfg.sink, cfg.queue_size, cfg.batch_size, cfg.flush_interval_s)
    tap = Tap(cfg, sink)
    conns: dict[str, Conn] = {}
    client = httpx.AsyncClient(timeout=httpx.Timeout(300, connect=10), follow_redirects=False)

    def conn_for(req: Request) -> Conn:
        sid = req.headers.get("mcp-session-id")
        auth = req.headers.get("authorization")
        actor = tap.actor_from_credential(auth) or tap.actor_from_credential(
            req.headers.get("x-forwarded-for", req.client.host if req.client else "anon"))
        key = f"s:{sid}" if sid else f"a:{actor}"
        c = conns.get(key)
        if c is None:
            if len(conns) > 100_000:
                conns.clear()
            c = conns[key] = Conn(key=key, transport="tcp", protocol_name="http", session_id=sid, actor_id=actor)
        c.client_address = (req.headers.get("x-forwarded-for", "").split(",")[0].strip()
                            or (req.client.host if req.client else None))
        c.protocol_version = req.headers.get("mcp-protocol-version") or c.protocol_version
        return c

    async def proxy(req: Request):
        body = await req.body()
        conn = conn_for(req)
        t0 = time.time()
        headers = {k: v for k, v in req.headers.items() if k.lower() not in HOP}
        up = client.build_request(req.method, upstream + req.url.path + (f"?{req.url.query}" if req.url.query else ""),
                                  headers=headers, content=body)
        try:
            r = await client.send(up, stream=True)
        except httpx.HTTPError as e:
            return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {"code": -32000, "message": f"upstream unavailable: {e}"}},
                                status_code=502)
        if body and req.method == "POST":
            tap.on_message(body, conn, True, t0)
        sid = r.headers.get("mcp-session-id")
        if sid and not conn.session_id:  # session assigned by initialize: move to session-keyed conn
            conn.session_id = sid
            conns[f"s:{sid}"] = conn
        out_headers = {k: v for k, v in r.headers.items() if k.lower() not in HOP | {"content-encoding"}}
        ctype = r.headers.get("content-type", "")
        if "text/event-stream" in ctype:
            parser = SSEParser()

            async def stream():
                try:
                    async for chunk in r.aiter_raw():
                        yield chunk                      # forward first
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

    async def health(_):
        return JSONResponse({"ok": True, "tap": tap.stats, "sink": sink.stats, "connections": len(conns)})

    async def metrics(_):
        lines = [f"mcp_capture_{k}_total {v}" for k, v in {**tap.stats, **{f"sink_{k}": v for k, v in sink.stats.items()}}.items()]
        return PlainTextResponse("\n".join(lines) + "\n")

    @contextlib.asynccontextmanager
    async def lifespan(_app):
        await sink.start()
        try:
            yield
        finally:
            await sink.close()
            await client.aclose()

    return Starlette(routes=[Route("/_capture/health", health), Route("/_capture/metrics", metrics),
                             Route("/{path:path}", proxy, methods=["GET", "POST", "DELETE", "PUT", "PATCH", "OPTIONS"])],
                     lifespan=lifespan)
