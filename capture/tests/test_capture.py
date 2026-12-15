"""End-to-end tests: real MCP servers behind the capture, driven by the official MCP Python client."""

from __future__ import annotations

import asyncio
import json
import os
import socket
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

HERE = Path(__file__).parent
ROOT = HERE.parent
PY = sys.executable
FSDATA = Path(os.environ.get("FSDATA", "/tmp/mcp_capture_fsdata"))


def rows(db: Path) -> list[dict]:
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    return [dict(r) for r in con.execute("select * from mcp_events order by ts_start")]


async def wait_rows(db: Path, pred, timeout=8):
    t = time.time()
    while time.time() - t < timeout:
        if db.exists():
            try:
                r = rows(db)
                if pred(r):
                    return r
            except sqlite3.OperationalError:
                pass
        await asyncio.sleep(0.2)
    return rows(db) if db.exists() else []


async def test_stdio_real_filesystem_server(tmp_path):
    FSDATA.mkdir(parents=True, exist_ok=True)
    (FSDATA / "a.txt").write_text("hello alice@example.com, card 4111 1111 1111 1111\n")
    db = tmp_path / "cap.db"
    params = StdioServerParameters(command=PY, args=["-m", "mcp_capture", "stdio", "--sink", f"sqlite:///{db}", "--level", "3",
                                                     "--actor", "user-1", "--server-name", "filesystem", "--",
                                                     "npx", "-y", "@modelcontextprotocol/server-filesystem@2025.12.18", str(FSDATA)],
                                   cwd=str(ROOT), env={**os.environ, "PYTHONPATH": str(ROOT)})
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            tools = await s.list_tools()
            assert any(t.name == "read_text_file" for t in tools.tools)
            res = await s.call_tool("read_text_file", {"path": str(FSDATA / "a.txt")})
            assert "hello" in res.content[0].text            # the call itself is unaffected
            bad = await s.call_tool("read_text_file", {"path": "/etc/passwd"})
            assert bad.is_error
    evs = await wait_rows(db, lambda r: sum(e["mcp_method_name"] == "tools/call" for e in r) >= 2)
    calls = [e for e in evs if e["mcp_method_name"] == "tools/call"]
    assert len(calls) == 2
    ok, err = calls
    assert ok["gen_ai_tool_name"] == "read_text_file" and ok["network_transport"] == "pipe"
    assert ok["duration_ms"] is not None and ok["result_tokens"] > 0 and ok["arguments_tokens"] > 0
    assert ok["actor_id"].startswith("act_") and ok["client_name"]
    assert "[EMAIL:" in ok["tool_result"] and "alice@example.com" not in ok["tool_result"]  # redacted at the edge
    assert err["is_error"] == 1 and err["error_type"] in ("tool_error", "-32603", "-32602")
    con = sqlite3.connect(db)
    assert con.execute("select n_tools from mcp_tool_catalogs").fetchone()[0] >= 10
    assert con.execute("select count(*) from mcp_sessions").fetchone()[0] == 1


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


@pytest.fixture
def http_stack(tmp_path):
    up, px = free_port(), free_port()
    db = tmp_path / "cap.db"
    garage = ROOT.parent / "experiments" / "intent_reverse"
    a = subprocess.Popen([PY, "garage_server.py", "--port", str(up), "--log", str(tmp_path / "g.jsonl")], cwd=garage)
    b = subprocess.Popen([PY, "-m", "mcp_capture", "http", "--upstream", f"http://127.0.0.1:{up}", "--port", str(px),
                          "--sink", f"sqlite:///{db}", "--level", "3", "--server-name", "garage"], cwd=ROOT,
                         env={**os.environ, "PYTHONPATH": str(ROOT)})
    time.sleep(3)
    yield px, db
    a.terminate(); b.terminate(); a.wait(); b.wait()


async def test_http_proxy_streamable(http_stack):
    import httpx2
    from mcp.client.streamable_http import streamable_http_client
    px, db = http_stack
    hc = httpx2.AsyncClient(headers={"Authorization": "Bearer tok_A"}, timeout=30)
    async with streamable_http_client(f"http://127.0.0.1:{px}/mcp", http_client=hc) as (r, w, *_):
        async with ClientSession(r, w) as s:
            await s.initialize()
            await s.list_tools()
            res = await s.call_tool("get_vehicle", {"plate": "12-345-67"})
            assert "Corolla" in json.dumps([c.model_dump() for c in res.content])
            await s.call_tool("get_vehicle", {"plate": "00-000-00"})
    evs = await wait_rows(db, lambda r: sum(e["mcp_method_name"] == "tools/call" for e in r) >= 2)
    calls = [e for e in evs if e["mcp_method_name"] == "tools/call"]
    assert [c["gen_ai_tool_name"] for c in calls] == ["get_vehicle", "get_vehicle"]
    assert calls[0]["network_protocol_name"] == "http" and calls[0]["actor_id"].startswith("act_")
    assert calls[0]["is_error"] == 0 and calls[1]["is_error"] == 1
    assert calls[0]["result_tokens"] > 0


async def test_fail_open_when_db_down(tmp_path):
    """Storage unreachable: tool calls must still work."""
    FSDATA.mkdir(parents=True, exist_ok=True)
    (FSDATA / "a.txt").write_text("x")
    params = StdioServerParameters(command=PY, args=["-m", "mcp_capture", "stdio", "--sink", "postgresql://nobody:x@127.0.0.1:1/none",
                                                     "--", "npx", "-y", "@modelcontextprotocol/server-filesystem@2025.12.18", str(FSDATA)],
                                   cwd=str(ROOT), env={**os.environ, "PYTHONPATH": str(ROOT)})
    t = time.time()
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            res = await s.call_tool("list_directory", {"path": str(FSDATA)})
            assert "a.txt" in res.content[0].text
    assert time.time() - t < 60


def test_redaction_unit():
    from mcp_capture.redact import redact
    v, n = redact({"password": "hunter2", "q": "mail bob@x.io", "nested": [{"api_key": "k"}]}, ("password", "api_key"), "s")
    assert v["password"] == "[REDACTED]" and v["nested"][0]["api_key"] == "[REDACTED]"
    assert "bob@x.io" not in v["q"] and n == 3


# ---------------------------------------------------------------- intent pipeline (analyze)

def test_analyze_turns_and_idempotent(tmp_path):
    import sqlite3
    import uuid
    from datetime import datetime, timedelta, timezone
    from mcp_capture import insight
    from mcp_capture.schema import sqlite_ddl

    db = tmp_path / "c.db"
    con = sqlite3.connect(db)
    con.executescript(sqlite_ddl())
    t0 = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    # one actor: a burst of 3 calls, agent thinking briefly, then the user comes back 2 minutes later with 2 more calls
    offsets = [0, 0.1, 0.2, 1.0, 125.0, 126.0]
    for i, off in enumerate(offsets):
        ts = t0 + timedelta(seconds=off)
        con.execute("INSERT INTO mcp_events (event_id, tenant, server_name, ts_start, ts_end, mcp_method_name, "
                    "gen_ai_tool_name, actor_id, tool_arguments, is_error) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (str(uuid.uuid4()), "t", "files", ts.isoformat(), (ts + timedelta(milliseconds=20)).isoformat(),
                     "tools/call", "write_file" if i == 5 else "read_file", "act_1", '{"path": "a.txt"}', 0))
    con.execute("INSERT INTO mcp_tool_catalogs VALUES (?,?,?,?,?,?)", ("h", "t", "files",
                '[{"name": "read_file", "annotations": {"readOnlyHint": true}}, {"name": "write_file"}]', 2, t0.isoformat()))
    con.commit()
    prompts = []

    async def fake_llm(p):
        prompts.append(p)
        return {"plans": [{"goal": "Review", "steps": ["read_file"]},
                          {"goal": "Summarize", "steps": ["read_file"]}]}

    stats = asyncio.run(insight.analyze(f"sqlite:///{db}", llm_fn=fake_llm))
    assert stats["turns"] == 2 and stats["analyzed"] == 2
    assert "read_file" in prompts[0] and "possible_requirements" in prompts[0]
    rows = con.execute("SELECT turn_index, n_calls, n_writes, intent, intent_status FROM mcp_intents ORDER BY turn_index").fetchall()
    assert rows == [(1, 4, 0, None, "unknown"), (2, 2, 1, None, "unknown")]
    again = asyncio.run(insight.analyze(f"sqlite:///{db}", llm_fn=fake_llm))
    assert again["analyzed"] == 0 and again["skipped"] == 2 and len(prompts) == 2


def test_gmm_threshold_separates_modes():
    from mcp_capture.insight import gmm_threshold
    gaps = [1.0 + 0.1 * (i % 7) for i in range(80)] + [60.0 + 5 * (i % 9) for i in range(40)]
    assert 2.0 < gmm_threshold(gaps) < 50.0
