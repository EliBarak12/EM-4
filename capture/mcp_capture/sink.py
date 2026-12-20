"""Fail-open writer with a bounded memory queue or an opt-in synchronous WAL outbox."""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import json
import logging
import os
import sqlite3
import time
from pathlib import Path
from typing import Any

from .analytics import ddl as analytics_ddl
from .schema import (
    CATALOG_COLUMNS,
    EVENT_COLUMNS,
    EXTRA_COLUMNS,
    MESSAGE_FIELDS,
    SESSION_COLUMNS,
    dialogue_ddl,
    jobs_ddl,
    postgres_ddl,
    postgres_partition_ddl,
    sqlite_ddl,
)

log = logging.getLogger("mcp_capture.sink")
JSON_COLS = {
    "arg_buckets",
    "operations",
    "tool_arguments",
    "tool_result",
    "content_types",
    "client_capabilities",
    "tools",
}
TABLES = {
    "message": ("mcp_messages", MESSAGE_FIELDS),
    "event": ("mcp_events", [c[0] for c in EVENT_COLUMNS]),
    "session": ("mcp_sessions", [c[0] for c in SESSION_COLUMNS]),
    "catalog": ("mcp_tool_catalogs", [c[0] for c in CATALOG_COLUMNS]),
}


def pending_jobs(rows):
    streams = {}
    pending = []
    stamp = time.time()
    for r in rows:
        if r.get("mcp_method_name") != "tools/call":
            continue
        tenant, server = r["tenant"], r.get("server_name") or "?"
        actor, session = r.get("actor_id"), r.get("mcp_session_id")
        identity = [
            tenant,
            server,
            actor,
            r.get("capture_stream") or session,
            None if (actor or session) and r.get("capture_stream")!="anon" else r["event_id"],
        ]
        if r.get("client_turn_id"):
            identity.append(r["client_turn_id"])
        stream = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
        streams[stream] = (stream, tenant, server, stamp)
        pending.append((stream, r["event_id"], r["ts_start"]))
    # Use consistent lock ordering across gateway replicas.
    return sorted(streams.values()), pending


WORK = """INSERT INTO mcp_work(stream,tenant,server_name,touched) VALUES {}
 ON CONFLICT(stream) DO UPDATE SET touched=excluded.touched"""
PENDING = "INSERT INTO mcp_pending(stream,event_id,ts_start) VALUES {} ON CONFLICT DO NOTHING"


class Backend:
    async def open(self): ...
    async def write(self, kind: str, rows: list[dict]): ...
    async def close(self): ...


class SQLiteBackend(Backend):
    def __init__(self, path: str):
        self.path = path

    async def open(self):
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(sqlite_ddl() + jobs_ddl(False) + dialogue_ddl(False))

        existing = {c[1] for c in self.db.execute("PRAGMA table_info(mcp_events)")}
        for col, _, typ in EXTRA_COLUMNS:
            if col not in existing:
                self.db.execute(f"ALTER TABLE mcp_events ADD COLUMN {col} {typ}")
        self.db.executescript(analytics_ddl(False))
        self.db.execute("CREATE INDEX IF NOT EXISTS mcp_events_session ON mcp_events (mcp_session_id)")

    def _write(self, kind, rows):
        table, cols = TABLES[kind]
        verb = "INSERT OR IGNORE"
        sql = f"{verb} INTO {table} ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})"
        vals = [
            [
                json.dumps(r.get(c), ensure_ascii=False, default=str)
                if c in JSON_COLS and r.get(c) is not None
                else (int(r[c]) if isinstance(r.get(c), bool) else r.get(c))
                for c in cols
            ]
            for r in rows
        ]
        self.db.execute("BEGIN")
        try:
            if kind != "event":
                self.db.executemany(sql, vals)
            else:
                fresh = [row for row, values in zip(rows, vals) if self.db.execute(sql, values).rowcount]
                streams, pending = pending_jobs(fresh)
                self.db.executemany(WORK.format("(?,?,?,?)"), streams)
                self.db.executemany(PENDING.format("(?,?,?)"), pending)
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    async def write(self, kind, rows):
        await asyncio.to_thread(self._write, kind, rows)

    async def close(self):
        self.db.close()


class PostgresBackend(Backend):
    def __init__(self, dsn: str):
        self.dsn = dsn
        self.next_maintenance = 0

    async def open(self):
        import psycopg

        self.conn = await psycopg.AsyncConnection.connect(self.dsn, autocommit=True, connect_timeout=4)
        try:
            await self.initialize()
        except BaseException:
            await self.conn.close()
            raise

    async def initialize(self):
        async with self.conn.transaction():
            await self.conn.execute("SELECT pg_advisory_xact_lock(445004)")
            await self.conn.execute(postgres_ddl() + jobs_ddl(True) + dialogue_ddl(True))
            for col, typ, _ in EXTRA_COLUMNS:
                await self.conn.execute(f"ALTER TABLE mcp_events ADD COLUMN IF NOT EXISTS {col} {typ}")

            await self.conn.execute(
                analytics_ddl(True).replace("CREATE VIEW IF NOT EXISTS", "CREATE OR REPLACE VIEW")
            )
            await self.partitions()
            # Create under the same schema lock as migrations. Creating with LIKE
            # during COPY can deadlock when another replica upgrades mcp_events.
            await self.conn.execute("CREATE TEMP TABLE em4_stage (LIKE mcp_events) ON COMMIT DELETE ROWS")

    async def partitions(self):
        import psycopg

        now = dt.datetime.now(dt.timezone.utc)
        for offset in range(3):
            y, m = divmod(now.year * 12 + now.month - 1 + offset, 12)
            try:
                async with self.conn.transaction():
                    await self.conn.execute("SET LOCAL TIME ZONE 'UTC'")
                    await self.conn.execute(postgres_partition_ddl(y, m + 1))
            except psycopg.errors.CheckViolation:
                log.warning("Default partition contains rows for %04d-%02d; migrate them offline", y, m + 1)
        self.next_maintenance = time.monotonic() + 86400

    async def write(self, kind, rows):
        from psycopg.types.json import Jsonb

        if not getattr(self, "conn", None) or self.conn.closed:
            await self.open()
        if time.monotonic() >= self.next_maintenance:
            async with self.conn.transaction():
                await self.conn.execute("SELECT pg_advisory_xact_lock(445004)")
                await self.partitions()
        table, cols = TABLES[kind]
        sql = f"INSERT INTO {table} ({','.join(cols)}) VALUES {{}} ON CONFLICT DO NOTHING"
        vals = [
            [Jsonb(r.get(c)) if c in JSON_COLS and r.get(c) is not None else r.get(c) for c in cols]
            for r in rows
        ]

        async def insert(template, data):
            for offset in range(0, len(data), 500):
                batch = data[offset : offset + 500]
                group = "(" + ",".join(["%s"] * len(batch[0])) + ")"
                await self.conn.execute(
                    template.format(",".join([group] * len(batch))), [v for row in batch for v in row]
                )

        async with self.conn.transaction():
            await self.conn.execute("SELECT pg_advisory_xact_lock_shared(445004)")
            if kind != "event":
                await insert(sql, vals)
            else:
                # Stage COPY in a connection-private table, then atomically enqueue
                # only newly inserted events. Replaying a committed WAL batch is safe.
                fields = ",".join(cols)
                async with self.conn.cursor() as cursor:
                    async with cursor.copy(f"COPY em4_stage ({fields}) FROM STDIN") as copy:
                        for row in vals:
                            await copy.write_row(row)
                inserted = await self.conn.execute(
                    f"INSERT INTO mcp_events ({fields}) SELECT {fields} FROM em4_stage ON CONFLICT DO NOTHING RETURNING event_id"
                )
                new = {str(r[0]) for r in await inserted.fetchall()}
                streams, pending = pending_jobs([r for r in rows if r["event_id"] in new])
                await insert(WORK, streams)
                await insert(PENDING, pending)

    async def close(self):
        if getattr(self, "conn", None):
            await self.conn.close()


class JsonlBackend(Backend):
    def __init__(self, path: str):
        self.path = Path(path)

    async def open(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)

    async def write(self, kind, rows):
        def w():
            with self.path.open("a") as f:
                for r in rows:
                    f.write(json.dumps({"kind": kind, **r}, ensure_ascii=False, default=str) + "\n")

        await asyncio.to_thread(w)


def backend_for(url: str) -> Backend | None:
    if not url:
        return None
    if url.startswith(("postgresql://", "postgres://")):
        return PostgresBackend(url)
    if url.startswith("sqlite:///"):
        return SQLiteBackend(url[len("sqlite:///") :])
    if url.startswith("jsonl:///"):
        return JsonlBackend(url[len("jsonl:///") :])
    raise ValueError(f"unsupported sink {url}")


class Sink:
    def __init__(self, url: str, queue_size=10000, batch_size=200, flush_interval_s=1.0):
        self.backend = backend_for(url)
        self.spool_path = os.getenv("MCP_CAPTURE_SPOOL")
        self.spool = None
        self.stopping = False
        self.signal = asyncio.Event()
        count = int(os.getenv("MCP_CAPTURE_WRITERS", "1")) if isinstance(self.backend, PostgresBackend) else 1
        if not 1 <= count <= 16:
            raise ValueError("Expected 1 to 16 writers")
        self.writers = [self.backend] + [backend_for(url) for _ in range(count - 1)]
        self.q: asyncio.Queue[tuple[str, dict] | None] = asyncio.Queue(maxsize=queue_size)
        self.batch_size, self.flush_interval_s = batch_size, flush_interval_s
        self.stats = {"queued": 0, "dropped": 0, "written": 0, "write_errors": 0}
        self._task: asyncio.Task | None = None

    async def start(self):
        if self.backend is None:
            return
        if self.batch_size < 1 or self.q.maxsize < 1 or self.flush_interval_s <= 0:
            raise ValueError("queue, batch and flush interval must be positive")
        if not isinstance(self.backend, PostgresBackend):
            await self.backend.open()
        if self.spool_path:
            if isinstance(self.backend, JsonlBackend):
                raise ValueError("WAL replay requires an idempotent database sink")
            from .spool import Outbox

            self.spool = Outbox(self.spool_path)
        self._task = asyncio.create_task(self._drain() if self.spool else self._run())

    def put(self, kind: str, row: dict[str, Any]) -> None:
        """Default queue is nonblocking. Durable mode waits for a local WAL commit."""
        if self.backend is None:
            return
        try:
            if self.spool:
                self.spool.append(kind, row)
                self.signal.set()
            else:
                self.q.put_nowait((kind, row))
            self.stats["queued"] += 1
        except (asyncio.QueueFull, sqlite3.Error, ValueError, TypeError):
            self.stats["dropped"] += 1

    async def _drain(self):
        while True:
            self.signal.clear()
            last, batch = self.spool.take(self.batch_size)
            if not batch:
                if self.stopping:
                    return
                await self.signal.wait()
                continue
            if await self._flush(batch):
                self.spool.ack(last)
            elif self.stopping:
                return
            else:
                await asyncio.sleep(1)

    async def _flush(self, batch: dict[str, list]):
        for kind in ("session", "catalog", "event", "message"):  # parents first
            rows = batch.get(kind)
            if not rows:
                continue
            for attempt in range(3):
                try:
                    if kind == "event" and len(self.writers) > 1:
                        # Keep each actor on one writer within a batch.
                        shards = [[] for w in self.writers]
                        for row in rows:
                            key = row.get("actor_id") or row.get("mcp_session_id") or row["event_id"]
                            shards[hash(key) % len(shards)].append(row)
                        outcomes = await asyncio.gather(
                            *(w.write(kind, part) for w, part in zip(self.writers, shards) if part),
                            return_exceptions=True,
                        )
                        for outcome in outcomes:
                            if isinstance(outcome, BaseException):
                                raise outcome
                    else:
                        await self.backend.write(kind, rows)
                    self.stats["written"] += len(rows)
                    break
                except Exception as e:
                    self.stats["write_errors"] += 1
                    log.warning("sink write failed (%s)", type(e).__name__)
                    await asyncio.sleep(0.5 * 2**attempt)
                    if attempt == 2:
                        if self.spool:
                            return False
                        self.stats["dropped"] += len(rows)
        return True

    async def _run(self):
        if isinstance(self.backend, PostgresBackend):
            try:
                await self.backend.open()
            except Exception:
                log.warning("Postgres unavailable, retrying on flush")
        while True:
            item = await self.q.get()
            if item is None:
                return
            if self.q.qsize() + 1 < self.batch_size:
                await asyncio.sleep(min(self.flush_interval_s, 0.025))
            batch = {item[0]: [item[1]]}
            closing = False
            for _ in range(min(self.q.qsize(), self.batch_size - 1)):
                item = self.q.get_nowait()
                if item is None:
                    closing = True
                    break
                batch.setdefault(item[0], []).append(item[1])
            await self._flush(batch)
            if closing:
                return

    async def close(self):
        if self._task:
            if self.spool:
                self.stopping = True
                self.signal.set()
            else:
                await self.q.put(None)
            await self._task
            self._task = None
            if self.spool:
                self.spool.db.close()
            for writer in self.writers:
                await writer.close()
