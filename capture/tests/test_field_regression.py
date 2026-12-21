"""Synthetic reproductions of the four December field reports. No private traces."""

import asyncio
import json
import os
import sqlite3
import sys

import httpx
import pytest

from mcp_capture import worker
from mcp_capture.config import Config
from mcp_capture.http_proxy import build_app
from mcp_capture.insight import Store
from mcp_capture.middleware import capture
from mcp_capture.reconstruct import incremental, validate
from mcp_capture.redact import redact
from mcp_capture.spool import Outbox


@pytest.fixture
def cfg(tmp_path):
    return Config(
        sink="sqlite:///" + str(tmp_path / "test.db"),
        tenant="lab",
        server_name="test",
        level=3,
        hash_salt="fixed",
    )


def test_typed_redaction(cfg):
    original = dict(
        date="2026-09-20",
        total_in=123456789.99,
        line="lines 123456789",
        mobile="+12345678901",
        card="4111 1111 1111 1111",
        secret="hidden",
        text="abc@example.com",
        hash="f19c012345678901234567890abcd",
    )
    text, n = redact(json.dumps(original), cfg.redact_keys, cfg.hash_salt)
    data = json.loads(text)
    assert all(data[k] == original[k] for k in ("date", "line", "total_in", "hash"))
    assert n == 4 and "hidden" not in text and "[CARD:" in text


async def test_engage(cfg):
    cfg.bucket_keys = ("itemId", "authToken")
    async with capture(cfg) as host:
        data = {"status": "no_data", "items": [], "date": "2026-09-20", "total_in": 987654321.97}
        for i in range(2):
            host.record(
                "test",
                "spending_details",
                {"itemId": "Store", "authToken": "private", "from": "2026-09-20", "to": "2026-12-20"},
                10 + i * 5.3,
                11 + i * 5.3,
                actor="u",
                observed_result={
                    "structuredContent": data,
                    "content": [{"type": "text", "text": json.dumps(data)}],
                },
            )
    assert await worker.run(cfg, once=True) == 1
    s = Store(cfg.sink)
    assert s.q("SELECT category,n_calls FROM mcp_intents") == [("spending", 2)]
    assert s.q("SELECT calls,last_status FROM mcp_actor_calls") == [(2, "no_data")]
    assert s.q("SELECT actors,empty_rate,p95_ms FROM mcp_signature_daily") == [(1, 1.0, 1000.0)]
    assert s.q("SELECT calls,median_gap_ms FROM mcp_transitions") == [(1, 4300.0)]
    assert sorted(s.q("SELECT bucket FROM mcp_arg_values")) == [("91d",), ("Store",)]
    for a, b in s.q("SELECT tool_arguments,tool_result FROM mcp_events"):
        assert "private" not in a and json.loads(b) == {"structuredContent": data, "isError": False}
    s.db.close()


async def test_session_churn_and_proxy_token(cfg, monkeypatch):
    cfg.identity_header = "x-actor"
    cfg.forward_headers = ("authtoken",)
    monkeypatch.setenv("MCP_CAPTURE_PROXY_TOKEN", "X" * 32)
    sent = []

    async def target(req):
        sent.append(req)
        m = json.loads(req.content)
        return httpx.Response(
            200,
            json={
                "id": 1,
                "result": {"_meta": {"io.modelcontextprotocol/serverInfo": {"name": "test", "version": "5"}}}
                if m["method"] == "server/discover"
                else {"content": []},
            },
        )

    client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: client(transport=httpx.MockTransport(target), **kw)
    )
    app = build_app("https://test.example/mcp", cfg)
    async with (
        app.router.lifespan_context(app),
        client(transport=httpx.ASGITransport(app=app), base_url="http://localhost") as c,
    ):
        for i, user in enumerate(("a", "a", "a", "b")):
            meta = {
                "io.modelcontextprotocol/clientInfo": {"name": "lab", "version": "4"},
                "io.modelcontextprotocol/protocolVersion": "2026-07-28",
            }
            await c.post(
                "/mcp",
                headers={
                    "x-actor": user,
                    "authToken": "private",
                    "mcp-session-id": str(i),
                    "Authorization": "Bearer " + "X" * 32,
                },
                json={
                    "id": 1,
                    "method": "tools/call" if i else "server/discover",
                    "params": {"_meta": meta, "name": "button_search"},
                },
            )
    assert all(
        r.headers["authtoken"] == "private"
        and "x-actor" not in r.headers
        and "authorization" not in r.headers
        for r in sent
    )
    s = Store(cfg.sink)
    assert s.q(
        "SELECT count(DISTINCT actor_id),count(DISTINCT capture_stream),count(DISTINCT mcp_session_id) FROM mcp_events"
    ) == [(2, 2, 4)]
    assert s.q(
        "SELECT DISTINCT identity_source,server_version,client_name,mcp_protocol_version FROM mcp_events"
    ) == [("header:x-actor", "5", "lab", "2026-07-28")]
    assert len(s.q("SELECT * FROM mcp_sessions")) == 4
    s.db.close()
    cfg.forward_headers = ("authorization",)
    with pytest.raises(ValueError):
        build_app("https://test.example", cfg)


async def test_git_long_overlapping_turn(cfg):
    async with capture(cfg) as host:
        for i in range(310):
            host.record("test", "git_status", {}, 100 + i / 100, 110, actor="dev")
        host.record("test", "git_branch", {}, 130, 131, actor="dev")
    await worker.run(cfg, once=True)
    s = Store(cfg.sink)
    assert s.q("SELECT n_calls FROM mcp_intents ORDER BY ts_start") == [(310,), (1,)]
    assert s.q("SELECT count(*) FROM mcp_turn_events") == [(311,)]
    assert s.q("SELECT count(*) FROM mcp_pending") == [(0,)]
    s.db.close()


async def test_single_argument_and_incremental(cfg):
    cfg.max_payload_chars = 90
    async with capture(cfg) as host:
        for n in [1, 2]:
            host.record(
                "test",
                "get_documentation",
                {"id": n},
                n * 100,
                n * 100 + 1,
                actor="u",
                observed_result={"structuredContent": {"title": "start" + "-" * 300 + "end"}},
            )
    profiles = {
        "test": [
            {"goal": "Read button", "steps": ["get_documentation"], "arguments": {"id": 1}},
            {"goal": "Read menu", "steps": ["get_documentation"], "arguments": {"id": 3}},
        ]
    }
    await worker.run(cfg, profiles=profiles, once=True)
    s = Store(cfg.sink)
    assert s.q("SELECT intent FROM mcp_intents ORDER BY ts_start") == [("Read button",), (None,)]
    cut = json.loads(s.q("select tool_result from mcp_events")[0][0])
    assert "end" in cut["tail"] and cut["_truncated"]
    prompts = []

    async def ask(p):
        prompts.append(p)
        if len(prompts) == 1:
            assert "start---" not in p and "get_documentation(id)" in p and '"fields"' not in p
            return {"lookup": ["1.1.arguments"]}
        return {"turns": {"1": {"goal": "Read item two", "call": "1.1", "status": "likely", "quote": 2}}}

    assert await incremental(s, cfg, "lab", ask) == {"likely": 1, "partial": 1}
    assert await incremental(s, cfg, "lab", ask) == {}
    assert s.q("SELECT count(*) FROM mcp_turn_estimates JOIN mcp_intents USING(turn_key)") == [(2,)]
    assert len(prompts) == 2
    s.db.close()


def test_wrong_call_and_tool_name(cfg):
    brief = {"turns": {"1": [dict(id="1.1", tool="git_status", truncated=False, failed=False)]}}
    candidate = dict(goal="Show status", call="1.1", status="likely", quote="git_status")
    assert validate(brief, {}, {"1": candidate}, cfg)["1"]["status"] == "partial"
    candidate.update(call="2.1", goal="token=private")
    rejected = validate(brief, {}, {"1": candidate}, cfg)["1"]
    assert rejected["reason"] == "wrong_call" and "private" not in rejected["attempted_goal"]


async def test_wal_replay(cfg, tmp_path, monkeypatch):
    path = tmp_path / "outbox.db"
    monkeypatch.setenv("MCP_CAPTURE_SPOOL", str(path))
    spool = Outbox(path)
    spool.append(
        "event",
        dict(
            tenant="lab",
            event_id="abc",
            server_name="test",
            ts_start="2026-12-20T00:00:00Z",
            mcp_method_name="tools/call",
            gen_ai_tool_name="status",
        ),
    )
    spool.db.close()
    async with capture(cfg):
        pass
    db = sqlite3.connect(path)
    assert db.execute("select count(*) from outgoing").fetchone() == (0,)
    db.close()
    s = Store(cfg.sink)
    assert s.q("SELECT count(*) FROM mcp_events") == [(1,)]
    s.db.close()


async def test_production_stdio_no_secret(tmp_path):
    env = {k: v for k, v in os.environ.items() if not k.startswith("MCP_CAPTURE_")}
    env["MCP_CAPTURE_ENV"] = "production"
    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "mcp_capture",
        "stdio",
        "--sink",
        "sqlite:///" + str(tmp_path / "no.db"),
        "--",
        "bad",
        env=env,
        stderr=asyncio.subprocess.PIPE,
    )
    _, err = await proc.communicate()
    assert proc.returncode == 2 and b"MCP_CAPTURE_SALT" in err


async def test_read_only_observer_over_stdio(cfg):
    from dataclasses import replace

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    for scope in (cfg, replace(cfg, tenant="other"), replace(cfg, server_name="alien")):
        async with capture(scope) as host:
            host.record(scope.server_name, "find", {"secret": "private"}, 1, 2, actor="a")
        await worker.run(scope, once=True)
    params = StdioServerParameters(
        command=sys.executable,
        args=[
            "-m",
            "mcp_capture",
            "observations",
            "--sink",
            cfg.sink,
            "--tenant",
            "lab",
            "--server-name",
            "test",
        ],
        env={**os.environ},
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as session:
        await session.initialize()
        tools = {t.name for t in (await session.list_tools()).tools}
        assert tools == {
            "get_actor_calls", "list_signatures", "get_turn", "list_turns", "list_transitions", "get_turn_context"
        }
        res = await session.call_tool("list_turns", {})
        text = " ".join(c.text for c in res.content)
        assert "private" not in text and text.count("turn_key") == 1
        s = Store(cfg.sink)
        for tenant, server, key in s.q("select tenant,server_name,turn_key from mcp_intents"):
            info = await session.call_tool("get_turn_context", {"turn_key": key})
            assert not info.is_error
            assert any("user_turns" in c.text for c in info.content) == (tenant == "lab" and server == "test")
            r = await session.call_tool("get_turn", {"turn_key": key})
            assert any("call_signature" in c.text for c in r.content) == (
                tenant == "lab" and server == "test"
            )
        s.db.close()


async def test_errors_and_shape(cfg):
    async with capture(cfg) as host:
        host.record(
            "test",
            "read",
            {},
            1,
            2,
            failed=True,
            observed_result={
                "content": [{"type": "text", "text": "invalid token=private email bob@example.com"}]
            },
        )
    s = Store(cfg.sink)
    msg, status = s.q("select error_message,result_status from mcp_events")[0]
    assert status == "error" and "private" not in msg and "bob@" not in msg and "invalid" in msg
    s.db.close()


async def test_repartition(cfg):
    from mcp_capture.insight import intent_row, split_turns
    from mcp_capture.recognition import explain

    async with capture(cfg) as host:
        for n in range(4):
            host.record("test", "search", {}, 1 + 4 * n, 2 + 4 * n, actor="a")
    await worker.run(cfg, once=True)
    db = Store(cfg.sink)
    old = db.q("select turn_key from mcp_intents")[0][0]
    calls = db.calls("lab", "test", None)
    for gap in (2, 30):
        for i, turn in enumerate(split_turns(calls, gap)):
            db.save(intent_row(turn, await explain(turn), {}, i + 1, gap, "test"))
        assert db.q("SELECT sum(n_calls),count(*) FROM mcp_intents") == [(4, 4 if gap == 2 else 1)]
        assert db.q("SELECT count(*) FROM mcp_turn_events") == [(4,)]
    assert db.q("SELECT turn_key FROM mcp_intents") == [(old,)]
    db.db.close()


async def test_abrupt_exit_replay(cfg, tmp_path, monkeypatch):
    """Crash after append, before the event loop can schedule a writer."""
    monkeypatch.setenv("MCP_CAPTURE_SPOOL", str(tmp_path / "spool.db"))
    child = """
import asyncio,os,sys
from mcp_capture.config import Config
from mcp_capture.middleware import capture
async def run():
    async with capture(Config(sink=sys.argv[1],tenant="lab",hash_salt="fixed")) as host:
        for i in range(20):
            host.record("test","lookup",{"id":i},10,11,actor="a")
        os._exit(42)
asyncio.run(run())
"""
    p = await asyncio.create_subprocess_exec(sys.executable, "-c", child, cfg.sink)
    assert await p.wait() == 42
    for expected in (0, 20, 20):
        with sqlite3.connect(cfg.sink[len("sqlite:///") :]) as db:
            assert db.execute("select count(distinct event_id) from mcp_events").fetchone() == (expected,)
            assert db.execute("select count(*) from mcp_pending").fetchone() == (expected,)
        async with capture(cfg):
            pass


async def test_followup_visibility_and_incremental_link(cfg):
    from mcp_capture.conversations import conversations

    async with capture(cfg) as host:
        for i in range(8):
            t = host.turn(
                "test",
                "case",
                i + 1,
                "private ground truth",
                actor="test",
                simulated=True,
                consent=True,
                started=100 * i + 1,
            )
            if i % 2 == 0:
                t.record("search", {"q": "demo"}, 100 * i + 1, 100 * i + 2)
                t.record("read", {}, 100 * i + 21, 100 * i + 22)
            t.finish("hidden answer")
    assert await worker.run(cfg, once=True) == 4
    s = Store(cfg.sink)

    async def ask(prompt):
        assert "private ground truth" not in prompt and "hidden answer" not in prompt
        return {"turns": {"1": {"status": "likely", "call": "1.1", "goal": "Search", "quote": "search"}}}

    assert await incremental(s, cfg, "test", ask) == {"partial": 4}
    thread = conversations(s, cfg)["threads"][0]
    messages = conversations(s, cfg, thread["id"])
    assert len(messages) == 8
    assert [m.get("estimate", {}).get("status") for m in messages] == ["partial", None] * 4
    s.db.close()


def test_value_evidence_does_not_cite_keys_or_truncated_text():
    from mcp_capture.reconstruct import contains_value

    content = {"text": json.dumps({"category": "books", "id": 12})}
    assert contains_value(content, 12) and not contains_value(content, "category")
    assert not contains_value({"_truncated": True, "preview": "category"}, "category")


async def test_blind_lab_scoring(cfg):
    from checks.field_eval import evaluate
    from mcp_capture.tap import now_iso

    async with capture(cfg) as host:
        for n in [1, 2, 3]:
            host.record("test", "read", {"id": n}, n * 2, n * 2 + 1, actor="u")
        host.record("test", "read", {"id": 4}, 101, 102, actor="u")
    plans = {
        "test": [
            {"goal": "four", "steps": ["read"], "arguments": {"id": 4}},
            {"goal": "five", "steps": ["read"], "arguments": {"id": 5}},
        ]
    }
    await worker.run(cfg, profiles=plans, once=True)
    s = Store(cfg.sink, read_only=True)
    windows = [
        {"start": now_iso(a), "end": now_iso(b), "accepted_goals": ["four"]}
        for a, b in [(1, 4), (4, 10), (20, 40), (100, 104)]
    ]
    result = evaluate(s, "lab", "test", windows)
    assert result["no_observed_calls"] == 1 and result["split_or_merged"] == 2
    assert result["worker_exact_goal"] == result["exact_groups"] == 1
    with pytest.raises(ValueError):
        evaluate(s, "lab", "test", windows[::-1])
    s.db.close()
