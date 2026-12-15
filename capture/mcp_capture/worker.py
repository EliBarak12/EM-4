"""Debounce completed calls, lease distinct streams and commit decisions with queue acknowledgements."""

import asyncio
import logging
import time
import uuid
from contextlib import contextmanager

from . import insight, recognition
from .boundaries import infer_boundaries
from .sink import backend_for

log = logging.getLogger(__name__)
WINDOW = 256


@contextmanager
def transaction(store):
    if store.pg:
        with store.db.transaction():
            yield
    else:
        store.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            store.db.commit()
        except BaseException:
            store.db.rollback()
            raise


async def initialize(sink):
    backend = backend_for(sink)
    await backend.open()
    await backend.close()
    insight.Store(sink).db.close()


def lease(store, tenant, server, gap, concurrency):
    now = time.time()
    where = "tenant=? AND touched<=? AND lease_until<=?"
    args = [tenant, now - gap, now]
    if server:
        where += " AND server_name=?"
        args.append(server)
    lock = " FOR UPDATE SKIP LOCKED" if store.pg else ""
    jobs = []
    with transaction(store):
        for stream, attempts in store.q(
            f"SELECT stream,attempts FROM mcp_work WHERE {where} ORDER BY touched LIMIT ?{lock}",
            [*args, concurrency],
        ):
            owner = uuid.uuid4().hex
            store.q(
                "UPDATE mcp_work SET owner=?,lease_until=? WHERE stream=? RETURNING stream",
                (owner, now + 180, stream),
            )
            jobs.append((stream, owner, attempts))
    return jobs


async def process(store, job, tenant, gap, profiles, propose, model):
    stream, owner, attempts = job
    try:
        calls = store.calls(tenant, None, None, pending=stream, limit=WINDOW + 1)
        chunked = len(calls) > WINDOW
        calls = calls[:WINDOW]
        decisions = []
        edges = infer_boundaries(calls)
        start = 0
        for idx, turn in enumerate(insight.split_turns(calls, gap), 1):
            end = start + len(turn)
            uncertain = chunked or any(e.uncertain or e.split for e in edges[start : end - 1])
            uncertain |= start > 0 and (edges[start - 1].uncertain or not edges[start - 1].split)
            uncertain |= end < len(calls) and (edges[end - 1].uncertain or not edges[end - 1].split)
            start = end
            first = turn[0]
            uncertain |= not first.session_linked and not first.actor
            tools = store.catalog(tenant, first.server, first.ts)
            readonly = {
                t["name"]: t["annotations"]["readOnlyHint"]
                for t in tools
                if "readOnlyHint" in (t.get("annotations") or {})
            }
            plans = profiles.get(first.server)
            result = await recognition.explain(
                turn,
                tools=tools,
                plans=plans,
                propose=propose if plans is None else None,
                grouping_uncertain=uncertain,
            )
            if result["source"] == "proposal_failed":
                raise ValueError("Invalid model output")
            decisions.append(
                insight.intent_row(turn, result, readonly, idx, gap, model if propose else result["source"])
            )
        with transaction(store):
            lock = " FOR UPDATE" if store.pg else ""
            if not store.q("SELECT stream FROM mcp_work WHERE stream=? AND owner=?" + lock, (stream, owner)):
                return 0
            for row in decisions:
                store.save(row)
            if calls:
                store.q(
                    "DELETE FROM mcp_pending WHERE stream=? AND event_id IN ("
                    + ",".join("?" for _ in calls)
                    + ") RETURNING event_id",
                    [stream, *[c.event_id for c in calls]],
                )
            if store.q("SELECT 1 FROM mcp_pending WHERE stream=? LIMIT 1", (stream,)):
                store.q(
                    "UPDATE mcp_work SET owner=NULL,lease_until=0,attempts=0 WHERE stream=? RETURNING stream",
                    (stream,),
                )
            else:
                store.q("DELETE FROM mcp_work WHERE stream=? RETURNING stream", (stream,))
        return len(decisions)
    except Exception as exc:
        log.warning("Analysis deferred (%s)", type(exc).__name__)
        store.q(
            "UPDATE mcp_work SET owner=NULL,lease_until=?,attempts=attempts+1 "
            "WHERE stream=? AND owner=? RETURNING stream",
            (time.time() + min(900, 2 ** min(attempts + 1, 10)), stream, owner),
        )
        return 0


async def run(cfg, *, gap=30, concurrency=4, profiles=None, propose=None, model=None, once=False):
    if gap <= 0 or concurrency < 1:
        raise ValueError("gap and concurrency must be positive")
    await initialize(cfg.sink)
    store = insight.Store(cfg.sink)
    count = 0
    try:
        while True:
            jobs = lease(store, cfg.tenant, cfg.server_name, gap, concurrency)
            if not jobs:
                if once:
                    return count
                await asyncio.sleep(0.5)
                continue
            count += sum(
                await asyncio.gather(
                    *(process(store, job, cfg.tenant, gap, profiles or {}, propose, model) for job in jobs)
                )
            )
    finally:
        store.db.close()
