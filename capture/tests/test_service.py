import asyncio
import json

import httpx
import pytest

from mcp_capture import worker
from mcp_capture.config import Config
from mcp_capture.dashboard import build_dashboard, snapshot
from mcp_capture.http_proxy import SSEParser, build_app
from mcp_capture.insight import Store
from mcp_capture.middleware import capture
from mcp_capture.sink import Sink


@pytest.fixture
def cfg(tmp_path):
    return Config(sink="sqlite:///" + str(tmp_path / "capture.db"), tenant="a", hash_salt="test-salt")


async def record(cfg):
    async with capture(cfg) as host:
        for i, name in enumerate(["search", "update", "get"]):
            host.record(
                "Docs",
                name,
                {"token": "private-test-credential", "q": "abc@example.com"},
                i + 1,
                i + 2,
                session="test",
            )


async def test_model_and_dashboard_isolation(cfg, tmp_path, monkeypatch):
    await record(cfg)
    await record(Config(sink=cfg.sink, tenant="b"))
    prompts = []

    async def propose(prompt):
        prompts.append(prompt)
        return {
            "plans": [
                {"goal": "Change a document", "steps": ["search", "update", "get"]},
                {"goal": "Review a document", "steps": ["search", "get"]},
            ],
            "unknowns": ["exact wording"],
            "possible_requirements": [{"calls": [2], "claim": "Edit content"}],
        }

    assert await worker.run(cfg, gap=0.001, propose=propose, model="stub", once=True) == 1
    assert await worker.run(cfg, gap=0.001, once=True) == 0
    assert (
        len(prompts) == 1
        and "abc@example.com" not in prompts[0]
        and "private-test-credential" not in prompts[0]
    )
    store = Store(cfg.sink)
    assert store.q("SELECT COUNT(*) FROM mcp_pending")[0][0] == 3
    assert json.loads(store.q("SELECT unknowns FROM mcp_intents")[0][0]) == ["exact wording"]
    store.db.close()
    data = snapshot(cfg)
    assert len(data["items"]) == 1 and data["items"][0]["category"] == "Update"
    assert data["items"][0]["intent_status"] == "likely"
    assert "arguments" not in str(data) and "abc@example.com" not in str(data)
    assert snapshot(Config(sink=cfg.sink, tenant="b"))["pending"] == 1
    token = "a" * 32
    from mcp_capture import dashboard

    monkeypatch.setattr(dashboard, "__file__", str(tmp_path / "dashboard.py"))
    (tmp_path / "static").mkdir()
    app = build_dashboard(cfg, token, 9400)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost:9400"
    ) as client:
        assert (await client.get("/api/intents")).status_code == 401
        client.headers["x-mcp-remote-auth"] = "Bearer " + token
        for h in [{"origin": "https://other.example"}, {"host": "other.example"}]:
            assert (await client.get("/api/intents", headers=h)).status_code == 403
        r = await client.get("/api/intents?tenant=b")
        assert r.json() == data and r.headers["cache-control"] == "no-store"


async def test_leases_retry_and_restart(cfg):
    await record(cfg)
    await worker.initialize(cfg.sink)
    db = Store(cfg.sink)
    stream, owner, attempts = worker.lease(db, "a", "", 0.001, 4)[0]
    assert not worker.lease(db, "a", "", 0.001, 4)
    db.db.execute("UPDATE mcp_work SET lease_until=0")
    assert await worker.run(cfg, once=True, gap=0.001, propose=lambda _: asyncio.sleep(0)) == 0
    assert snapshot(cfg)["retries"] == 1
    assert await worker.process(db, (stream, owner, attempts), "a", 0.001, {}, None, None) == 0
    db.db.execute("UPDATE mcp_work SET lease_until=0")
    assert await worker.run(cfg, once=True, gap=0.001) == 1
    assert snapshot(cfg)["items"][0]["intent"] is None
    assert not db.q("SELECT * FROM mcp_pending")
    db.db.close()


async def test_exception_does_not_swallow_tool_error(cfg):
    async def fail(*a):
        raise RuntimeError("private failure")

    async with capture(cfg) as host:
        with pytest.raises(RuntimeError, match="private failure"):
            await host.call(fail, "Docs", "get", {})
    store = Store(cfg.sink)
    assert store.q("SELECT is_error,error_message FROM mcp_events") == [(1, None)]
    store.db.close()


async def test_flush_waits_for_inflight_and_counts_drops(cfg):
    sink = Sink(cfg.sink, queue_size=2, batch_size=1)
    await sink.start()
    entered = asyncio.Event()
    release = asyncio.Event()

    async def slow(*args):
        entered.set()
        await release.wait()

    sink.backend.write = slow
    sink.put("event", {})
    await entered.wait()
    for _ in range(3):
        sink.put("event", {})
    close = asyncio.create_task(sink.close())
    await asyncio.sleep(0)
    assert not close.done()
    release.set()
    await close
    assert sink.stats["written"] == 3 and sink.stats["dropped"] == 1


async def test_proxy_separates_tokens_and_stateless_ids(monkeypatch, cfg):
    monkeypatch.setenv("MCP_CAPTURE_PROXY_TOKEN", "a" * 32)
    monkeypatch.setenv("MCP_CAPTURE_UPSTREAM_TOKEN", "b" * 32)
    sent = []

    async def target(req):
        sent.append(req)
        await asyncio.sleep(0.01)
        return httpx.Response(200, json={"id": 1, "jsonrpc": "2.0", "result": {"content": []}})

    original = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(target), **kw)
    )
    app = build_app("https://test.example/custom/mcp", cfg)
    async with (
        app.router.lifespan_context(app),
        original(transport=httpx.ASGITransport(app=app), base_url="http://localhost") as c,
    ):
        assert (await c.get("/mcp")).status_code == 401
        c.headers.update(
            {
                "authorization": "Bearer " + "a" * 32,
                "x-mcp-remote-auth": "secret",
                "cookie": "private-test-credential",
            }
        )
        assert (await c.get("/mcp", headers={"Origin": "null"})).status_code == 403
        assert (await c.get("/other")).status_code == 404
        await asyncio.gather(
            *(
                c.post("/mcp", json={"id": 1, "method": "tools/call", "params": {"name": str(i)}})
                for i in range(10)
            )
        )
    assert len(sent) == 10
    for req in sent:
        assert req.headers["authorization"] == "Bearer " + "b" * 32
        assert "cookie" not in req.headers and "x-mcp-remote-auth" not in req.headers
        assert req.url.path == "/custom/mcp"
    store = Store(cfg.sink)
    assert len(store.calls("a", None, None)) == 10
    assert store.q("SELECT COUNT(*) FROM mcp_work") == [(10,)]
    store.db.close()


def test_split_crlf():
    parser = SSEParser()
    assert list(parser.feed(b"data: hello\r")) == []
    assert list(parser.feed(b"\n\r")) == []
    assert list(parser.feed(b"\n")) == [b"hello"]
