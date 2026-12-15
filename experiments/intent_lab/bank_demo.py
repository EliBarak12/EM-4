"""Replay synthetic MCP exchanges through the tap, SQLite sink and local intent analyzer.

Run from repo root with Python 3.10+. No real financial data, model, network or credentials.
"""
import argparse
import asyncio
import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "capture"))
from mcp_capture.config import Config
from mcp_capture.sink import Sink
from mcp_capture.tap import Conn, Tap
from mcp_capture.recognition import reports

BASE = ["list_accounts", "get_transactions"]
PLANS = [
    {"goal": "Review spending", "steps": BASE + ["group_by_category"]},
    {"goal": "Find recurring payments", "steps": BASE + ["list_recurring_payments"]},
]


async def replay(seq, error=False):
    with tempfile.TemporaryDirectory() as tmp:
        cfg = Config(sink="sqlite:///" + str(Path(tmp) / "trace.db"), level=1,
                     tenant="demo", server_name="banking", sample_rate=1.0)
        sink = Sink(cfg.sink, 100, 10, 0.01)
        tap = Tap(cfg, sink)
        conn = Conn("demo", "pipe", actor_id="synthetic")
        await sink.start()
        try:
            for i, tool in enumerate(seq):
                t = 1797000000.0 + i * 1.5
                args = {"account": "demo"} if i else {}
                tap.on_message({"jsonrpc": "2.0", "id": i, "method": "tools/call",
                                "params": {"name": tool, "arguments": args}}, conn, True, t)
                tap.on_message({"jsonrpc": "2.0", "id": i,
                                "result": {"isError": error and i == len(seq)-1, "content": []}},
                               conn, False, t + 0.05)
        finally:
            await sink.close()
        rows = [r async for r in reports(cfg.sink, profiles={"banking": PLANS})]
        assert len(rows) == 1 and len(rows[0]["observed"]) == len(seq)
        r = rows[0]
        keep = ["intent_status", "intent_display", "reason_code", "reason", "supporting_calls", "task_completion"]
        return {**{k: r[k] for k in keep},
                "events": [{"tool": x["tool"], "status": x["status"]} for x in r["observed"]]}


async def samples():
    result = {"goals": [p["goal"] for p in PLANS], "first": await replay(BASE[:1]),
              "shared": await replay(BASE), "recurring": await replay(PLANS[1]["steps"]),
              "spending": await replay(PLANS[0]["steps"]), "failed": await replay(PLANS[1]["steps"], True)}
    assert result["shared"]["reason_code"] == "shared_trace"
    for name, plan in zip(("spending", "recurring"), PLANS):
        assert result[name]["intent_display"] == plan["goal"]
        assert result[name]["supporting_calls"] == [3]
    assert result["failed"]["intent_status"] == "unknown"
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-html", action="store_true", help="Compare the standalone demo with a new replay")
    args = parser.parse_args()
    results = asyncio.run(samples())
    if args.check_html:
        html = (HERE / "bank_demo.html").read_text(encoding="utf-8")
        saved, _ = json.JSONDecoder().raw_decode(html.split("const data=", 1)[1])
        if saved != results:
            raise SystemExit("The demo data differs from the current replay")
        print("All banking demo traces match the analyzer.")
    else:
        print(json.dumps(results, ensure_ascii=False, indent=2))
