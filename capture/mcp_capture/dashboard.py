"""Read-only, tenant-scoped dashboard. No arguments, raw results, session IDs or credentials."""

import hmac
import os
from pathlib import Path
from urllib.parse import urlsplit

from starlette.applications import Starlette
from starlette.responses import JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from .conversations import conversations
from .insight import Store, _json, _ts

LIMIT = 2000
FIELDS = (
    "turn_key",
    "user_id",
    "server_name",
    "ts_start",
    "n_calls",
    "n_errors",
    "intent",
    "intent_status",
    "reason_code",
    "evidence",
    "category",
    "tool_names",
    "supporting_calls",
    "model",
    "possible_requirements",
    "unknowns",
)


def snapshot(cfg):
    store = Store(cfg.sink, read_only=True)
    try:
        where = "tenant=?"
        args = [cfg.tenant]
        if cfg.server_name:
            where += " AND server_name=?"
            args.append(cfg.server_name)
        results = store.q(
            f"SELECT {','.join(FIELDS)} FROM mcp_intents WHERE {where} ORDER BY ts_start DESC,turn_key LIMIT ?",
            [*args, LIMIT + 1],
        )
        items = []
        for values in results[:LIMIT]:
            row = dict(zip(FIELDS, values))
            row["ts_start"] = _ts(row["ts_start"]).isoformat()
            for k in ("tool_names", "supporting_calls", "possible_requirements", "unknowns"):
                row[k] = _json(row[k]) or []
            if row["intent_status"] not in ("likely", "unknown"):
                row.update(
                    evidence="This historical row has no verified decision.",
                    possible_requirements=[],
                    unknowns=[],
                )
            if row["intent_status"] != "likely":
                row.update(intent=None, intent_status="unknown")
            row["category"] = row["category"] or "Other"
            items.append(row)
        queue = store.q(
            f"SELECT COUNT(*),COUNT(CASE WHEN attempts>0 THEN 1 END) FROM mcp_work WHERE {where}", args
        )[0]
        return dict(
            inbox=conversations(store, cfg),
            items=items,
            limited=len(results) > LIMIT,
            pending=queue[0],
            retries=queue[1],
        )
    finally:
        store.db.close()


def build_dashboard(cfg, token, port):
    if not token or len(token) < 32:
        raise ValueError("Use at least 32 characters for MCP_CAPTURE_UI_TOKEN")
    origins = set(
        os.getenv("MCP_CAPTURE_UI_ORIGINS", f"http://127.0.0.1:{port},http://localhost:{port}").split(",")
    )
    hosts = {urlsplit(o).netloc for o in origins}

    def data(req):
        provided = req.headers.get("x-mcp-remote-auth", "").encode()
        if not hmac.compare_digest(provided, ("Bearer " + token).encode()):
            return Response(status_code=401)
        if "cid" in req.path_params:
            store = Store(cfg.sink, read_only=True)
            try:
                turns = conversations(store, cfg, req.path_params["cid"])
                if not turns:
                    return Response(status_code=404)
                return JSONResponse(turns)
            finally:
                store.db.close()
        return JSONResponse(snapshot(cfg))

    app = Starlette(
        routes=[
            Route("/api/intents", data),
            Route("/api/conversations/{cid}", data),
            Mount("/", StaticFiles(directory=Path(__file__).parent / "static", html=True)),
        ]
    )

    from starlette.middleware.base import BaseHTTPMiddleware

    async def protect(request, call_next):
        if request.headers.get("host") not in hosts or (
            "origin" in request.headers and request.headers["origin"] not in origins
        ):
            return Response(status_code=403)
        response = await call_next(request)
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'",
            }
        )
        return response

    app.add_middleware(BaseHTTPMiddleware, dispatch=protect)
    return app
