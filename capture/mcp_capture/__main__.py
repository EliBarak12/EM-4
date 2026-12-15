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
    ap.add_argument("mode", choices=["http", "stdio", "init-db", "analyze", "explain"])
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
    group.add_argument("--plans", help="explain: local JSON mapping server names to candidate plans")
    group.add_argument("--propose", action="store_true",
                       help="explain: send stored payloads to the configured model for candidate generation")
    a = ap.parse_args(argv)
    if (a.plans or a.propose) and a.mode != "explain":
        ap.error("--plans and --propose require explain")
    if a.mode == "explain" and (a.dry_run or a.turn_gap is not None):
        ap.error("explain uses adaptive boundaries and runs locally unless --propose is set")
    if a.propose and not (a.tenant and a.server_name):
        ap.error("scope model input with --tenant and --server-name")
    cfg = Config()
    for k, v in (("sink", a.sink), ("tenant", a.tenant), ("server_name", a.server_name), ("level", a.level), ("actor_hint", a.actor)):
        if v is not None:
            setattr(cfg, k, v)
    logging.basicConfig(level=os.getenv("MCP_CAPTURE_LOG", "WARNING"), stream=sys.stderr)  # never log to stdout (stdio!)
    if a.mode == "stdio":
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
        uvicorn.run(build_app(a.upstream, cfg), host=a.host, port=a.port, log_level="warning")
    else:
        from .sink import backend_for

        async def init():
            b = backend_for(cfg.sink)
            await b.open()
            await b.close()
        asyncio.run(init())
        print("schema ready:", cfg.sink)


if __name__ == "__main__":
    main()
