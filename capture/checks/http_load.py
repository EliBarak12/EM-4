"""TCP load check against a minimal local JSON-RPC responder. Uses a fresh benchmark tenant."""

import asyncio
import json
import os
import secrets
import statistics
import subprocess
import sys
import time
import uuid
from contextlib import ExitStack

import aiohttp
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route

from mcp_capture.insight import Store


async def respond(req):
    data = await req.json()
    return JSONResponse(
        {"jsonrpc": "2.0", "id": data["id"], "result": {"content": [{"type": "text", "text": "ok"}]}}
    )


app = Starlette(routes=[Route("/mcp", respond, methods=["POST"])])


async def main(n=3000, clients=24, replica=0):
    port = 9321 + 2 * replica
    tenant = "http-bench-" + uuid.uuid4().hex[:12]
    token = secrets.token_hex(32)
    env = {**os.environ, "MCP_CAPTURE_PROXY_TOKEN": token, "MCP_CAPTURE_TENANT": tenant}
    assert env["MCP_CAPTURE_SINK"].startswith("postgres") and not env.get("MCP_CAPTURE_UPSTREAM_TOKEN")
    if env.get("MCP_CAPTURE_SPOOL") and int(env.get("BENCH_REPLICAS","1")) > 1:
        # Each process owns its own outbox, including on restart.
        env["MCP_CAPTURE_SPOOL"] += f".replica-{replica}"
    samples = []
    with ExitStack() as stack:

        def launch(*args):
            proc = subprocess.Popen([sys.executable, "-m", *args], env=env)
            stack.callback(proc.wait, 15)
            stack.callback(proc.terminate)
            return proc

        origin = launch("uvicorn", "checks.http_load:app", "--port", str(port), "--log-level", "warning")
        proxy = launch("mcp_capture", "http", "--port", str(port + 1), "--upstream", f"http://127.0.0.1:{port}")
        async with aiohttp.ClientSession(
            base_url=f"http://127.0.0.1:{port + 1}",
            timeout=aiohttp.ClientTimeout(total=15),
            headers={"Authorization": "Bearer " + token},
        ) as client:
            for _ in range(60):
                await asyncio.sleep(0.1)
                try:
                    if (await client.get("/_capture/health")).status == 200:
                        # A healthy proxy can be ready before the local responder.
                        _, connection = await asyncio.open_connection("127.0.0.1", port)
                        connection.close()
                        await connection.wait_closed()
                        break
                except (aiohttp.ClientConnectionError, OSError):
                    pass
            else:
                raise RuntimeError("Local responder or proxy did not start")
            assert origin.poll() is None and proxy.poll() is None

            async def produce(i):
                for j in range(i, n, clients):
                    t = time.perf_counter()
                    res = await client.post(
                        "/mcp",
                        json={
                            "jsonrpc": "2.0",
                            "id": j,
                            "method": "tools/call",
                            "params": {"name": "search_issues", "arguments": {"limit": 10}},
                        },
                    )
                    reply = await res.json()
                    assert reply["id"] == j and res.status == 200, (res.status,reply.get("id"),j)
                    samples.append((time.perf_counter() - t) * 1000)

            start = time.perf_counter()
            await asyncio.gather(*(produce(i) for i in range(clients)))
            for _ in range(120):
                health = await (await client.get("/_capture/health")).json()
                if health["sink"]["written"] >= n:
                    break
                await asyncio.sleep(0.025)
            elapsed = time.perf_counter() - start
    db = Store(env["MCP_CAPTURE_SINK"])
    count, distinct = db.q(
        "SELECT count(*),count(DISTINCT jsonrpc_request_id) FROM mcp_events WHERE tenant=?", (tenant,)
    )[0]
    db.db.close()
    print(
        json.dumps(
            {
                "tenant": tenant,
                "received": len(samples),
                "stored": count,
                "seconds": round(elapsed, 3),
                "rate": round(count / elapsed),
                "p95_ms": round(statistics.quantiles(samples, n=100)[94], 2),
                **health,
            }
        )
    )
    assert count == distinct == n and health["sink"]["dropped"] == health["sink"]["write_errors"] == 0

    return start, start + elapsed, count


async def bench():
    replicas = int(os.getenv("BENCH_REPLICAS", "1"))
    clients = int(os.getenv("BENCH_CLIENTS", "24"))
    runs = await asyncio.gather(*(main(clients=clients, replica=i) for i in range(replicas)))
    elapsed = max(r[1] for r in runs) - min(r[0] for r in runs)
    total = sum(r[2] for r in runs)
    print(
        json.dumps(
            {
                "replicas": replicas,
                "clients_each": clients,
                "calls": total,
                "aggregate_rps": round(total / elapsed),
            }
        )
    )


if __name__ == "__main__":
    asyncio.run(bench())
