"""No real credentials, hosted accounts or model access."""

from dataclasses import replace

import httpx
import pytest

from checks.identity_replay import replay, setup
from mcp_capture import worker
from mcp_capture.config import Config
from mcp_capture.http_proxy import build_app
from mcp_capture.identity import pseudonym, verifier
from mcp_capture.insight import Store
from mcp_capture.middleware import capture


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.delenv("MCP_CAPTURE_PROXY_TOKEN", raising=False)
    monkeypatch.delenv("MCP_CAPTURE_UPSTREAM_TOKEN", raising=False)
    return Config(
        tenant="alpha",
        server_name="Docs",
        sink="sqlite:///" + str(tmp_path / "events.db"),
        hash_salt="test-only",
    )


@pytest.fixture
def sign(tmp_path, monkeypatch):
    env, sign = setup(tmp_path)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    return sign


def test_subject_scope_and_profile(cfg, sign, monkeypatch, tmp_path):
    check = verifier(cfg)
    identity = check(sign(1, 1))
    assert identity[1] == "oauth:user" and identity[0].startswith("usr_")
    assert check(sign(1, 2)) == identity
    assert check(sign(2, 1)) != identity
    for kwargs in [{"tenant": "beta"}, {"server_name": "other"}, {"hash_salt": "other"}]:
        assert verifier(replace(cfg, **kwargs))(sign(1, 1)) != identity
    assert pseudonym(cfg, cfg.server_name, "another-issuer", "person-1") != identity[0]
    for invalid in [
        None,
        "Bearer opaque",
        sign(1, 1, exp=0),
        sign(1, 1, typ="JWT"),
        sign(1, 1, sub=""),
        sign(1, 1, iss="https://elsewhere.example"),
        sign(1, 1, aud="different"),
        sign(1, 1, nbf=9999999999),
    ]:
        assert check(invalid) is None
    foreign = tmp_path / "elsewhere"
    foreign.mkdir()
    assert check(setup(foreign)[1](1, 1)) is None
    for kwargs in [
        {"principal_type": "service"},
        {"grant_type": "client_credentials"},
        {"sub": "same-client"},
    ]:
        assert check(sign(1, 2, **kwargs))[1] == "oauth:principal"
    monkeypatch.delenv("MCP_CAPTURE_JWT_USER_RULE")
    assert verifier(cfg)(sign(1, 2))[1] == "oauth:principal"
    monkeypatch.delenv("MCP_CAPTURE_JWT_ISSUER")
    with pytest.raises(ValueError):
        verifier(cfg)


async def test_gateway_separates_identity_and_access(cfg, sign, monkeypatch):
    token = "a" * 32
    monkeypatch.setenv("MCP_CAPTURE_PROXY_TOKEN", token)
    with pytest.raises(ValueError):
        build_app("https://example.test", cfg)
    cfg.identity_header = "x-local-assertion"
    cfg.forward_headers = (cfg.identity_header,)
    with pytest.raises(ValueError):
        build_app("https://example.test", cfg)
    cfg.forward_headers = ()
    client = httpx.AsyncClient
    seen = []

    async def respond(req):
        seen.append(req)
        return httpx.Response(200, json={"id": 1, "result": {"content": []}})

    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: client(transport=httpx.MockTransport(respond), **kw)
    )
    app = build_app("https://example.test", cfg)
    async with (
        app.router.lifespan_context(app),
        client(transport=httpx.ASGITransport(app=app), base_url="http://localhost") as c,
    ):
        c.headers["authorization"] = "Bearer " + token
        body = {"id": 1, "method": "tools/call", "params": {"name": "list", "_meta": {"userId": "spoof"}}}
        for invalid in ["Bearer opaque", sign(1, 2, aud="other")]:
            assert (
                await c.post("/mcp", headers={cfg.identity_header: invalid}, json=body)
            ).status_code == 401
        for assertion in [
            sign(1, 1),
            sign(2, 2),
            sign(1, 3),
            sign(3, 4, principal_type="app"),
            sign(3, 5, principal_type="app"),
        ]:
            assert (
                await c.post("/mcp", headers={cfg.identity_header: assertion}, json=body)
            ).status_code == 200
    assert len(seen) == 5
    assert all("authorization" not in r.headers and cfg.identity_header not in r.headers for r in seen)
    await worker.initialize(cfg.sink)
    s = Store(cfg.sink)
    assert s.q("SELECT known_users,attributed_calls,unattributed_calls FROM mcp_identity_daily") == [
        (2, 3, 2)
    ]
    assert s.q("SELECT count(*) FROM mcp_work") == [(4,)]
    s.db.execute("UPDATE mcp_work SET touched=0")
    await worker.run(cfg, once=True)
    assert sorted(s.q("SELECT n_calls FROM mcp_intents WHERE user_id IS NOT NULL")) == [(1,), (2,)]
    assert s.q("SELECT n_calls FROM mcp_intents WHERE user_id IS NULL") == [(1,), (1,)]
    dump = " ".join(s.db.iterdump())
    assert all(x not in dump for x in ["person-1", "same-client", "spoof", "Bearer ", token])
    s.db.close()


async def test_application_identity_is_explicit(cfg):
    async with capture(cfg) as host:
        host.record("Docs", "get", {}, 1, 2, actor="technical")
        host.record("Docs", "get", {}, 3, 4, user_id="member")
        t = host.turn("Docs", "convo", 1, "question", user_id="member")
        t.record("read", {}, 6, 7)
        t.finish()
        with pytest.raises(ValueError):
            host.record("Docs", "read", {}, 8, 9, user_id="member", actor="shared")
    s = Store(cfg.sink)
    assert s.q("SELECT count(user_id),count(distinct user_id),count(*) FROM mcp_events") == [(2, 1, 3)]
    s.db.close()


async def test_signed_replay(tmp_path):
    assert await replay(tmp_path) == dict(
        calls=225,
        user_id_calls=225,
        technical_actors=100,
        mixed_actor_ids=0,
        split_users=0,
        multi_call=65,
        exact_groups=100,
        mixed_groups=0,
    )


async def test_rapid_followups_with_explicit_boundary(tmp_path):
    result = await replay(tmp_path, pause=5, explicit=True)
    assert result["technical_actors"] == 50
    assert result["exact_groups"] == 100 and result["mixed_groups"] == 0


async def test_metadata_is_request_scoped_and_unverified(cfg):
    from mcp_capture.tap import Conn
    from mcp_capture.conversations import conversations

    cfg.subject_meta = "com.example/subject"
    cfg.conversation_meta = "com.example/thread"
    cfg.turn_meta = "com.example/turn"
    async with capture(cfg) as host:
        conn = Conn("shared", "tcp", protocol_version="2026-07-28", server_name="Docs")
        for i, (subject, turn) in enumerate(
            [("alice", "first"), ("bob", "first"), ("alice", "next"), ("alice", "first"), (None, None)]
        ):
            hints = {cfg.subject_meta: subject, cfg.conversation_meta: "shared-thread", cfg.turn_meta: turn}
            req = {"id": i, "method": "tools/call", "params": {"name": "read", "_meta": hints}}
            host.tap.on_message(req, conn, True, 10 + i)
            host.tap.on_message({"id": i, "result": {}}, conn, False, 10.5 + i)
    assert await worker.run(cfg, once=True) == 4
    s = Store(cfg.sink)
    assert s.q("SELECT count(user_id),count(distinct actor_id),count(client_turn_id) FROM mcp_events") == [
        (0, 2, 4)
    ]
    assert s.q("SELECT count(*) FROM mcp_events WHERE identity_trust='reported'") == [(4,)]
    assert s.q("SELECT count(*) FROM mcp_intents WHERE grouping_status='client_reported'") == [(3,)]
    assert s.q("SELECT max(turn_index) FROM mcp_intents") == [(2,)]
    assert sorted(t["turns"] for t in conversations(s, cfg)["threads"]) == [1, 1, 2]
    assert all(x not in " ".join(s.db.iterdump()) for x in ("alice", "bob", "shared-thread"))
    s.db.close()


async def test_stdio_trusted_launcher_restart(cfg):
    import asyncio
    import json
    import os
    import sys

    program = """import os,json,sys
assert 'MCP_CAPTURE_USER_ID' not in os.environ
r=json.loads(sys.stdin.readline())
print(json.dumps({'id':r['id'],'result':{'content':[]}}),flush=True)
"""
    for subject in ["alice", "alice", "bob"]:
        env = {**os.environ, "MCP_CAPTURE_USER_ID": subject, "MCP_CAPTURE_SALT": "persistent"}
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "mcp_capture",
            "stdio",
            "--server-name",
            "Docs",
            "--sink",
            cfg.sink,
            "--",
            sys.executable,
            "-c",
            program,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            env=env,
        )
        out, _ = await proc.communicate(b'{"id":1,"method":"tools/call","params":{"name":"read"}}\n')
        assert proc.returncode == 0 and json.loads(out)["id"] == 1
    s = Store(cfg.sink)
    assert s.q("SELECT count(user_id),count(distinct user_id) FROM mcp_events") == [(3, 2)]
    s.db.close()


async def test_opaque_bearer_and_anonymous_requests_do_not_identify_users(cfg, monkeypatch):
    client = httpx.AsyncClient

    async def respond(req):
        return httpx.Response(200, json={"id": 1, "result": {"content": []}})

    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: client(transport=httpx.MockTransport(respond), **kw)
    )
    app = build_app("https://example.test", cfg)
    async with (
        app.router.lifespan_context(app),
        client(transport=httpx.ASGITransport(app=app), base_url="http://localhost") as c,
    ):
        for header in [{}, {"authorization": "Bearer shared"}] * 2:
            headers = {**header, "mcp-protocol-version": "2026-07-28", "mcp-session-id": "shared"}
            response = await c.post(
                "/mcp",
                headers=headers,
                json={
                    "id": 1,
                    "method": "tools/call",
                    "params": {
                        "name": "read",
                        "_meta": {
                            "io.modelcontextprotocol/clientInfo": {"name": "same"},
                            "userId": "untrusted",
                        },
                    },
                },
            )
            assert response.status_code == 200
    s = Store(cfg.sink)
    assert s.q("SELECT count(user_id),count(*) FROM mcp_events") == [(0, 4)]
    assert s.q("SELECT count(*) FROM mcp_work") == [(4,)]
    s.db.close()
