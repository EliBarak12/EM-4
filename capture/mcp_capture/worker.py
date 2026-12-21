"""Debounce completed calls, lease distinct streams and commit decisions with queue acknowledgements."""

import asyncio
import logging
import time
import uuid
from contextlib import contextmanager

from . import insight, recognition, parameters
from .boundaries import client_gap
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
    from .tap import now_iso

    cutoff = now_iso(now - gap)
    where = """tenant=? AND lease_until<=? AND (touched<=? OR EXISTS (
        SELECT 1 FROM mcp_pending p WHERE p.stream=mcp_work.stream AND p.ts_start<=?))"""
    args = [tenant, now, now - gap, cutoff]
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


async def process(store, job, tenant, gap, profiles, propose, model, cfg=None):
    stream, owner, attempts = job
    try:
        calls = store.calls(tenant, None, None, pending=stream, limit=WINDOW + 1)
        decisions = []
        threshold = (
            gap if gap is not None else client_gap(store, calls[0]) if calls else insight.DEFAULT_TURN_GAP_S
        )
        turns = (
            [calls] if calls and calls[0].stream.startswith("msg_") else insight.split_turns(calls, threshold)
        )
        # Leave the unfinished turn in the durable pending set when possible.
        # A single very long burst gets bounded processing and a common anchor.
        if len(calls) > WINDOW and len(turns) > 1:
            turns.pop()
        elif len(calls) > WINDOW:
            turns = [calls[:WINDOW]]
        calls = [c for turn in turns for c in turn]
        prior = None
        if turns and turns[0][0].stream != "anon":
            first = turns[0][0]
            found = store.q(
                """SELECT turn_index,ts_end,event_ids FROM mcp_intents
                WHERE tenant=? AND server_name=? AND stream_key=? AND coalesce(actor_id,'')=?
                AND coalesce(client_turn_id,'')=? AND ts_start<=?
                ORDER BY ts_start DESC LIMIT 1""",
                (
                    tenant,
                    first.server,
                    first.stream,
                    first.actor or "",
                    first.client_turn_id or "",
                    first.ts if store.pg else first.ts.isoformat(),
                ),
            )
            if found:
                prior = found[0]
        index = prior[0] if prior else 0
        if (
            prior
            and prior[1]
            and (
                first.client_turn_id
                or first.stream.startswith("msg_")
                or (first.ts - insight._ts(prior[1])).total_seconds() < threshold
            )
        ):
            ids = insight._json(prior[2])
            if ids and len(ids) <= 4096 and not set(ids).intersection(c.event_id for c in calls):
                context = store.calls(tenant, first.server, None, event_ids=ids)
                if len(context) == len(ids):
                    turns[0] = context + turns[0]
                    index -= 1
        for idx, turn in enumerate(turns, index + 1):
            first = turn[0]
            uncertain = not first.session_linked and not first.actor and len(turn) > 1
            uncertain |= any(c.ts_end is None for c in turn)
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
                insight.intent_row(
                    turn, result, readonly, idx, threshold, model if propose else result["source"]
                )
            )
            if cfg:
                decisions[-1].update(
                    profile_client=first.client or "", parameter_profile=parameters.profile(turn, tools, cfg)
                )
        with transaction(store):
            lock = " FOR UPDATE" if store.pg else ""
            if not store.q("SELECT stream FROM mcp_work WHERE stream=? AND owner=?" + lock, (stream, owner)):
                return 0
            for row in decisions:
                if row.get("client_turn_id"):
                    # Different explicit turns have independent jobs. Serialize numbering
                    # within the conversation, retaining an index when a turn grows.
                    scope = (row["tenant"], row["server_name"], row["stream_key"])
                    if store.pg:
                        store.q("SELECT pg_advisory_xact_lock(hashtextextended(?,0))", (row["stream_key"],))
                    index = store.q(
                        """SELECT coalesce(max(CASE WHEN client_turn_id=? THEN turn_index END),
                                           max(turn_index)+1,1) FROM mcp_intents
                           WHERE tenant=? AND server_name=? AND stream_key=?""",
                        (row["client_turn_id"], *scope),
                    )
                    row["turn_index"] = index[0][0]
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


async def run(cfg, *, gap=None, concurrency=4, profiles=None, propose=None, model=None, once=False):
    watermark = gap if gap is not None else insight.DEFAULT_TURN_GAP_S
    if watermark <= 0 or concurrency < 1:
        raise ValueError("gap and concurrency must be positive")
    await initialize(cfg.sink)
    store = insight.Store(cfg.sink)
    count = 0
    try:
        while True:
            jobs = lease(store, cfg.tenant, cfg.server_name, watermark, concurrency)
            if not jobs:
                if once:
                    return count
                await asyncio.sleep(0.5)
                continue
            count += sum(
                await asyncio.gather(
                    *(
                        process(store, job, cfg.tenant, gap, profiles or {}, propose, model, cfg)
                        for job in jobs
                    )
                )
            )
    finally:
        store.db.close()
