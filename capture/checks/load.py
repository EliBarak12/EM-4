"""Exercise the capture path, PostgreSQL persistence and the independent offline worker."""

import argparse
import asyncio
import json
import math
import statistics
import time
import uuid

from mcp_capture.config import Config
from mcp_capture.insight import Store
from mcp_capture.middleware import capture
from mcp_capture.worker import run


async def main(n, clients, batch, rate):
    namespace = "bench-" + uuid.uuid4().hex[:12]
    cfg = Config(tenant=namespace, batch_size=batch)
    assert cfg.sink.startswith("postgres")
    latencies = []
    payload = {"query": "Find active issues for the current release", "limit": 20, "token": "test-only"}

    async def respond(name, arguments):
        await asyncio.sleep(0)
        return {"isError": False}

    async def producer(i):
        for index in range(i, n, clients):
            if rate:
                await asyncio.sleep(max(0, start + index / rate - time.perf_counter()))
            before = time.perf_counter()
            await host.call(respond, "Load", "search_issues", payload, session=str(index // 10))
            latencies.append((time.perf_counter() - before) * 1000)

    start = time.perf_counter()
    async with capture(cfg) as host:
        await asyncio.gather(*(producer(i) for i in range(clients)))
    duration = time.perf_counter() - start
    db = Store(cfg.sink)
    count, unique = db.q(
        "SELECT COUNT(*),COUNT(DISTINCT event_id) FROM mcp_events WHERE tenant=?", (namespace,)
    )[0]
    stats = host.tap.sink.stats
    print(
        json.dumps(
            dict(
                tenant=namespace,
                submitted=n,
                clients=clients,
                batch=batch,
                seconds=round(duration, 3),
                persisted=count,
                unique=unique,
                stored_per_second=round(count / duration),
                p95_ms=round(statistics.quantiles(latencies, n=100)[94], 2),
                **stats,
            )
        ),
        flush=True,
    )
    assert count == unique == n and not stats["dropped"] and not stats["write_errors"]
    await asyncio.sleep(1.1)
    start = time.perf_counter()
    decisions = await run(cfg, gap=1.0, once=True, concurrency=16)
    seconds = time.perf_counter() - start
    total, groups = db.q("SELECT sum(n_calls),count(*) FROM mcp_intents WHERE tenant=?", (namespace,))[0]
    print(
        json.dumps(
            dict(
                offline_seconds=round(seconds, 3),
                decisions=decisions,
                decisions_per_second=round(decisions / seconds),
                linked_calls=total,
            )
        )
    )
    assert total == n and groups == decisions == math.ceil(n / 10)
    db.db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--calls", type=int, default=10000)
    parser.add_argument("--clients", type=int, default=64)
    parser.add_argument("--batch", type=int, default=200)
    parser.add_argument("--rate", type=int, default=0)
    args = parser.parse_args()
    asyncio.run(main(args.calls, args.clients, args.batch, args.rate))
