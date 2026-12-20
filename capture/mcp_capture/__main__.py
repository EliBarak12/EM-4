"""CLI:
  python -m mcp_capture http  --upstream http://127.0.0.1:8000 --port 9000 [--sink postgresql://...]
  python -m mcp_capture stdio [--sink ...] [--actor alice] -- <server command...>
  python -m mcp_capture analyze --sink postgresql://... [--tenant t] [--server-name s] [--since 2026-12-01] [--dry-run]
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys

from .config import Config


def main() -> None:
    argv = sys.argv[1:]
    cmd: list[str] = []
    if "--" in argv:
        i = argv.index("--")
        argv, cmd = argv[:i], argv[i + 1:]
    ap = argparse.ArgumentParser(prog="mcp-capture")
    ap.add_argument("mode", choices=["http", "stdio", "init-db", "analyze", "explain", "worker", "dashboard", "reconstruct", "observations"])
    ap.add_argument("--once", action="store_true", help="worker: drain eligible streams and exit")
    ap.add_argument("--upstream")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=9000)
    ap.add_argument("--sink")
    ap.add_argument("--tenant")
    ap.add_argument("--server-name")
    ap.add_argument("--level", type=int)
    ap.add_argument("--actor")
    ap.add_argument("--since", help="analyze: only calls at or after this time")
    ap.add_argument("--turn-gap", type=float, help="analyze: seconds of idle that start a new turn (default: fitted)")
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--model", help="analyze: model id (default MCP_INSIGHT_MODEL or claude-sonnet-5-5)")
    ap.add_argument("--dry-run", action="store_true", help="analyze: segment and count turns, no LLM calls")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--plans", help="worker or explain: local JSON mapping server names to candidate plans")
    group.add_argument("--propose", action="store_true",
                       help="worker or explain: send stored payloads to the configured model for candidate generation")
    ap.add_argument("--strategy", choices=["standard", "contrast"], help="reconstruct: compare competing explanations with contrast")
    ap.add_argument("--incremental",action="store_true",help="reconstruct up to 100 newly processed turns")
    a = ap.parse_args(argv)
    if a.incremental and a.mode!="reconstruct":
        ap.error("--incremental requires reconstruct")
    if a.strategy and a.mode != "reconstruct":
        ap.error("--strategy is only valid for reconstruct")
    if a.once and a.mode != "worker":
        ap.error("--once is only valid for worker")
    if a.mode == "worker" and (a.since or a.dry_run):
        ap.error("--since and --dry-run require batch analysis")
    if a.mode == "reconstruct" and (not a.propose or not a.model or a.dry_run or a.since or a.turn_gap is not None):
        ap.error("reconstruct requires --propose --model with explicit scope and no batch flags")
    if (a.plans or (a.propose and a.mode != "reconstruct")) and a.mode not in ("explain", "worker"):
        ap.error("--plans and --propose require explain or worker")
    if a.mode == "explain" and (a.dry_run or a.turn_gap is not None):
        ap.error("explain uses adaptive boundaries and runs locally unless --propose is set")
    if a.propose and not (a.tenant and a.server_name):
        ap.error("scope model input with --tenant and --server-name")
    cfg = Config()
    for k, v in (("sink", a.sink), ("tenant", a.tenant), ("server_name", a.server_name), ("level", a.level), ("actor_hint", a.actor)):
        if v is not None:
            setattr(cfg, k, v)
    if a.mode in ("http","stdio"):
        if os.getenv("MCP_CAPTURE_ENV","dev")!="dev" and not (a.sink or os.getenv("MCP_CAPTURE_SINK")):
            ap.error("Set --sink or MCP_CAPTURE_SINK outside development")
        try:
            cfg.validate_capture()
        except ValueError as exc:
            ap.error(str(exc))
        if a.mode=="stdio" and not (a.sink or os.getenv("MCP_CAPTURE_SINK")) and os.getenv("MCP_CAPTURE_ENV")!="dev":
            ap.error("stdio needs an explicit --sink or MCP_CAPTURE_ENV=dev")
        if a.mode=="stdio" and not os.getenv("MCP_CAPTURE_SALT"):
            print("Development mode: ephemeral identity salt. Configure MCP_CAPTURE_SALT for stable identity.",file=sys.stderr)
    logging.basicConfig(level=os.getenv("MCP_CAPTURE_LOG", "WARNING"), stream=sys.stderr)  # never log to stdout (stdio!)
    if a.mode in ("dashboard", "worker", "init-db","observations","reconstruct") and not cfg.sink.startswith(("postgresql://", "postgres://", "sqlite:///")):
        ap.error("use a PostgreSQL or SQLite sink")
    if a.mode == "observations":
        if not (a.tenant and a.server_name):
            ap.error("observations requires --tenant and --server-name")
        from .analytics import serve
        serve(cfg).run(transport="stdio")
    elif a.mode == "reconstruct":
        from . import insight, reconstruct, worker
        asyncio.run(worker.initialize(cfg.sink))
        store = insight.Store(cfg.sink)
        try:
            job = reconstruct.incremental if a.incremental else reconstruct.run
            print(asyncio.run(job(store, cfg, a.model, lambda p: insight.llm(p, a.model), strategy=a.strategy or "standard")))
        finally:
            store.db.close()
    elif a.mode == "worker":
        import json
        from pathlib import Path
        from . import insight, recognition, worker
        profiles = {}
        if a.plans:
            profiles = {k: recognition.validate_plans(v) for k,v in json.loads(Path(a.plans).read_text()).items()}
        if a.propose and not a.model and not os.getenv("MCP_INSIGHT_MODEL"):
            ap.error("select a configured model with --model")
        model = a.model or insight.MODEL
        propose = (lambda p: insight.llm(p, model)) if a.propose else None
        print(asyncio.run(worker.run(cfg, gap=a.turn_gap,
                                     concurrency=a.concurrency, profiles=profiles, propose=propose,
                                     model=model, once=a.once)))
    elif a.mode == "dashboard":
        import secrets
        import uvicorn
        from .dashboard import build_dashboard
        from .worker import initialize
        token = os.getenv("MCP_CAPTURE_UI_TOKEN")
        if not token:
            if a.host not in ("127.0.0.1", "localhost", "::1"):
                ap.error("set MCP_CAPTURE_UI_TOKEN for non-loopback binding")
            token = secrets.token_hex(32)
            print("Local dashboard token", token, file=sys.stderr)
        if token in (os.getenv("MCP_CAPTURE_PROXY_TOKEN"), os.getenv("MCP_CAPTURE_UPSTREAM_TOKEN")):
            ap.error("dashboard credentials must be distinct")
        asyncio.run(initialize(cfg.sink))
        print(f"Dashboard http://{a.host}:{a.port}", file=sys.stderr)
        uvicorn.run(build_dashboard(cfg, token, a.port), host=a.host, port=a.port, log_level="warning")
    elif a.mode == "stdio":
        if not cmd:
            ap.error("stdio mode needs: -- <server command>")
        sys.exit(asyncio.run(__import__("mcp_capture.stdio_proxy", fromlist=["run"]).run(cmd, cfg)))
    elif a.mode == "explain":
        import json
        from pathlib import Path
        from . import insight, recognition
        profiles = None
        if a.plans:
            try:
                raw = json.loads(Path(a.plans).read_text(encoding="utf8"))
                if not isinstance(raw, dict) or not raw:
                    raise ValueError("expected a non-empty server mapping")
                profiles = {k: recognition.validate_plans(v) for k, v in raw.items()}
            except (OSError, ValueError) as exc:
                ap.error(str(exc))

        async def export():
            propose = (lambda p: insight.llm(p, a.model or insight.MODEL)) if a.propose else None
            async for report in recognition.reports(cfg.sink, a.tenant, a.server_name, a.since, profiles, propose):
                print(json.dumps(report, ensure_ascii=False, allow_nan=False))

        asyncio.run(export())
    elif a.mode == "analyze":
        import json
        from . import insight
        stats = asyncio.run(insight.analyze(cfg.sink, tenant=a.tenant, server=a.server_name, since=a.since,
                                            turn_gap_s=a.turn_gap, concurrency=a.concurrency,
                                            model=a.model or insight.MODEL, dry_run=a.dry_run))
        print(json.dumps(stats))
    elif a.mode == "http":
        import uvicorn
        from .http_proxy import build_app
        if not a.upstream:
            ap.error("http needs --upstream")
        if a.host not in ("127.0.0.1", "localhost", "::1") and not os.getenv("MCP_CAPTURE_PROXY_TOKEN"):
            ap.error("set MCP_CAPTURE_PROXY_TOKEN for non-loopback binding")
        uvicorn.run(build_app(a.upstream, cfg), host=a.host, port=a.port, log_level="warning")
    else:
        from .worker import initialize
        asyncio.run(initialize(cfg.sink))
        print("schema ready")


if __name__ == "__main__":
    main()
