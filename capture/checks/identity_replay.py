"""Local HTTP identity benchmark. Uses archived tool inputs and synthetic interleaved JWTs."""

import asyncio
import json
import os
import tempfile
import time
from collections import defaultdict
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import httpx
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from mcp_capture import worker, tap
from mcp_capture.config import Config
from mcp_capture.http_proxy import build_app
from mcp_capture.insight import Store, _json

ROOT = Path(__file__).resolve().parents[2] / "experiments" / "original100"


def setup(directory):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    filename = directory / "public.pem"
    filename.write_bytes(
        key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
    )
    env = dict(
        MCP_CAPTURE_JWT_ISSUER="https://issuer.example",
        MCP_CAPTURE_JWT_AUDIENCE="https://example.test/mcp",
        MCP_CAPTURE_JWT_USER_RULE="principal_type=user",
        MCP_CAPTURE_JWT_PUBLIC_KEY_FILE=str(filename),
        MCP_CAPTURE_SALT="synthetic-only",
    )

    now = int(time.time())

    def sign(n, seq, *, typ="at+jwt", **overrides):
        claims = dict(
            iss=env["MCP_CAPTURE_JWT_ISSUER"],
            aud=env["MCP_CAPTURE_JWT_AUDIENCE"],
            sub=f"person-{n}",
            jti=str(seq),
            iat=now,
            exp=now + 600,
            principal_type="user",
            client_id="same-client",
        )
        return "Bearer " + jwt.encode({**claims, **overrides}, key, algorithm="RS256", headers={"typ": typ})

    return env, sign


async def replay(directory, *, pause=None, refresh=True, explicit=False):
    env, sign = setup(directory)
    if explicit:
        env["MCP_CAPTURE_TURN_META"] = "com.example/turn"
        env["MCP_CAPTURE_CONVERSATION_META"] = "com.example/thread"
    dburl = "sqlite:///" + str(directory / "replay.db")
    owners = {}
    subjects = {}
    payloads = {}
    client = httpx.AsyncClient

    async def respond(req):
        data = json.loads(req.content)
        assert "authorization" not in req.headers
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": data["id"], "result": payloads[data["id"]]})

    with patch.dict(os.environ, env), ZipFile(ROOT / "records.zip") as z:
        for folder in sorted((ROOT / "engine").iterdir()):
            if not (folder / "responses.json").exists():
                continue
            server = folder.name
            cfg = Config(
                tenant="lab", server_name=server, sink=dburl, hash_salt=env["MCP_CAPTURE_SALT"], level=1
            )
            rows = [z.read(f"replay/{server}/{n}/actions.jsonl").splitlines() for n in range(1, 11)]
            with patch.object(
                httpx, "AsyncClient", lambda **kw: client(transport=httpx.MockTransport(respond), **kw)
            ):
                app = build_app("https://example.test/mcp", cfg)
            async with (
                app.router.lifespan_context(app),
                client(transport=httpx.ASGITransport(app=app), base_url="http://localhost") as c,
            ):
                for step in range(max(map(len, rows))):
                    for n, actions in enumerate(rows):
                        if step >= len(actions):
                            continue
                        (name, args), result = json.loads(actions[step])
                        rid = len(owners) + 1
                        user = n if pause is None else n % 5
                        subjects[str(rid)] = (server, user)
                        payloads[rid] = result
                        owners[str(rid)] = (server, n)
                        meta = {"io.modelcontextprotocol/clientInfo": {"name": "shared", "version": "1.0"}}
                        if explicit:
                            meta.update({"com.example/turn": str(n // 5), "com.example/thread": "same-id"})
                        req = {
                            "jsonrpc": "2.0",
                            "method": "tools/call",
                            "id": rid,
                            "params": {"name": name, "arguments": args, "_meta": meta},
                        }
                        # If requested, two scripted turns per subject. Both calls in a
                        # burst use a fixed timeline regardless of host scheduling.
                        stamp = 1_700_000_000 + 0.2 * step + (pause if pause and n >= 5 else 0)
                        clock = tap.now_iso
                        with patch.object(tap, "now_iso", lambda _: clock(stamp)):
                            response = await c.post(
                                "/mcp",
                                json=req,
                                headers={
                                    "Authorization": sign(user, rid if refresh else 0),
                                    "MCP-Protocol-Version": "2026-07-28",
                                    "Mcp-Method": "tools/call",
                                    "Mcp-Name": name,
                                },
                            )
                        assert response.status_code == 200 and response.json()["id"] == rid
        cfg.server_name = ""
        await worker.initialize(dburl)
        s = Store(dburl)
        s.db.execute("UPDATE mcp_work SET touched=0")
        await worker.run(cfg, once=True)
        ids = defaultdict(set)
        expected = defaultdict(set)
        reverse = defaultdict(set)
        supports_user_id = "user_id" in {r[1] for r in s.q("PRAGMA table_info(mcp_events)")}
        user_calls = 0
        for eid, rid, actor, user in s.q(
            "SELECT event_id,jsonrpc_request_id,actor_id,"
            + ("user_id" if supports_user_id else "NULL")
            + " FROM mcp_events"
        ):
            owner = owners[rid]
            ids[subjects[rid]].add(actor)
            expected[owner].add(eid)
            reverse[(owner[0], actor)].add(subjects[rid])
            user_calls += user is not None
        groups = [set(_json(row[0])) for row in s.q("SELECT event_ids FROM mcp_intents")]
        assert sum(map(len, groups)) == len(owners) == 225 and len(expected) == 100
        s.db.close()
        return dict(
            calls=len(owners),
            user_id_calls=user_calls,
            technical_actors=len(reverse),
            mixed_actor_ids=sum(len(v) > 1 for v in reverse.values()),
            split_users=sum(len(v) > 1 for v in ids.values()),
            multi_call=sum(len(v) > 1 for v in expected.values()),
            exact_groups=sum(v in groups for v in expected.values()),
            mixed_groups=sum(sum(bool(v & g) for v in expected.values()) > 1 for g in groups),
        )


if __name__ == "__main__":
    for gap, refresh, explicit in [
        (None, True, False),
        (20, True, False),
        (20, False, False),
        (5, True, False),
        (5, True, True),
    ]:
        with tempfile.TemporaryDirectory() as temp:
            result = asyncio.run(replay(Path(temp), pause=gap, refresh=refresh, explicit=explicit))
            print(json.dumps(dict(pause=gap, refresh=refresh, explicit=explicit, **result)))
