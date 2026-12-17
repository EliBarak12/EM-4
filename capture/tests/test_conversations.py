import asyncio
import json

import httpx
import pytest

from mcp_capture import dashboard, worker
from mcp_capture.config import Config
from mcp_capture.conversations import conversations
from mcp_capture.insight import Store
from mcp_capture.middleware import capture


@pytest.fixture
def cfg(tmp_path):
    return Config(
        sink="sqlite:///" + str(tmp_path / "thread.db"), tenant="lab", hash_salt="test-only", level=0
    )


async def test_followups_and_redaction(cfg, monkeypatch, tmp_path):
    rules = tmp_path / "topics.json"
    rules.write_text(json.dumps({"Service health": ["תקלה", "outage"]}))
    monkeypatch.setenv("MCP_CAPTURE_TOPICS", str(rules))
    async with capture(cfg) as host:
        for actor in ["user-A", "user-B"]:
            chat = host.turn("Docs", "shared-id", 1, "מה קרה בתקלה?", actor=actor, consent=True)

            async def invoke(name, args):
                return {"secret": "provider content"}

            assert await chat.call(invoke, "get_status", {"password": "abc"}) == {
                "secret": "provider content"
            }
            chat.finish("Send to me@example.org")
            chat.finish("duplicate")
            host.turn("Docs", "shared-id", 2, "Can you rephrase?", actor=actor, consent=True).finish(
                "Rephrased"
            )
    await asyncio.sleep(0.03)
    assert await worker.run(cfg, gap=0.01, once=True) == 2
    data = dashboard.snapshot(cfg)
    threads = data["inbox"]["threads"]
    assert len(threads) == 2 and len(set(t["id"] for t in threads)) == 2
    assert all((t["topic"], t["turns"], t["calls"]) == ("Service health", 2, 1) for t in threads)
    assert "Rephrased" not in str(data)
    store = Store(cfg.sink)
    detail = conversations(store, cfg, threads[0]["id"])
    assert detail[1]["operations"] == [] and detail[1]["answer"] == "Rephrased"
    assert "[EMAIL:" in detail[0]["answer"]
    assert all(s not in str(detail) for s in ("provider content", "me@example.org", "shared-id", "user-A"))
    assert store.q("SELECT COUNT(*) FROM mcp_events") == [(2,)]
    assert store.q("SELECT COUNT(*) FROM mcp_messages") == [(4,)]
    store.db.close()


async def test_passive_order_idle_and_abstention(cfg):
    async with capture(cfg) as host:
        for i in [0, 120, 3000]:
            t = host.turn("Docs", "key", i + 1, "Never stored", actor="actor")
            t.record("read", {}, 100 + i, 101 + i)
            t.finish("Never stored")
        for i in range(2):
            host.record("Docs", "get", {}, 100 + i * 90, 101 + i * 90, actor="shared")
    await asyncio.sleep(0.05)
    await worker.run(cfg, once=True, gap=0.01)
    store = Store(cfg.sink)
    assert not store.q("SELECT * FROM mcp_messages")
    threads = conversations(store, cfg)["threads"]
    assert sorted(t["turns"] for t in threads) == [1, 1, 1, 2]
    thread = next(t for t in threads if t["turns"] == 2)
    detail = conversations(store, cfg, thread["id"])
    assert [m["ordinal"] for m in detail] == [1, 2]
    assert all(m["question"] is None and m["answer"] is None for m in detail)
    assert "Never stored" not in str(detail)
    store.db.close()


async def test_authenticated_thread_scope(cfg, tmp_path, monkeypatch):
    async with capture(cfg) as host:
        turn = host.turn("Docs", "same", 1, "Original", actor="actor", consent=True, simulated=True)
        turn.finish("Content")
    await worker.initialize(cfg.sink)
    thread = dashboard.snapshot(cfg)["inbox"]["threads"][0]
    assert thread["source"] == "simulation"
    monkeypatch.setattr(dashboard, "__file__", str(tmp_path / "dashboard.py"))
    (tmp_path / "static").mkdir()
    token = "z" * 32
    for tenant, server, expected in [("lab", "Docs", 200), ("lab", "Other", 404), ("else", "Docs", 404)]:
        app = dashboard.build_dashboard(Config(sink=cfg.sink, tenant=tenant, server_name=server), token, 9400)
        path = "/api/conversations/" + thread["id"]
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://localhost:9400"
        ) as client:
            assert (await client.get(path)).status_code == 401
            r = await client.get(path + "?tenant=lab", headers={"x-mcp-remote-auth": "Bearer " + token})
            assert r.status_code == expected
            assert ("Content" in r.text) == (expected == 200)
