"""Async, bounded, fail-open writer. The proxy never waits on storage: put() is non-blocking and drops (and counts)
when the queue is full; a background task writes batches and retries with backoff on storage errors."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import sqlite3
import time
from pathlib import Path
from typing import Any

from .schema import (
    CATALOG_COLUMNS,
    EVENT_COLUMNS,
    MESSAGE_FIELDS,
    SESSION_COLUMNS,
    dialogue_ddl,
    jobs_ddl,
    postgres_ddl,
    sqlite_ddl,
)

log = logging.getLogger("mcp_capture.sink")
JSON_COLS = {"operations", "tool_arguments", "tool_result", "content_types", "client_capabilities", "tools"}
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
        identity = [tenant, server, actor, session, None if actor or session else r["event_id"]]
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
            self.db.executemany(sql, vals)
            if kind == "event":
                streams, pending = pending_jobs(rows)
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

    async def open(self):
        import psycopg

        self.conn = await psycopg.AsyncConnection.connect(self.dsn, autocommit=True, connect_timeout=4)
        async with self.conn.transaction():
            await self.conn.execute("SELECT pg_advisory_xact_lock(445004)")
            await self.conn.execute(postgres_ddl() + jobs_ddl(True) + dialogue_ddl(True))

    async def write(self, kind, rows):
        from psycopg.types.json import Jsonb

        if not getattr(self, "conn", None) or self.conn.closed:
            await self.open()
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
            await insert(sql, vals)
            if kind == "event":
                streams, pending = pending_jobs(rows)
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
        self._task = asyncio.create_task(self._run())

    def put(self, kind: str, row: dict[str, Any]) -> None:
        """Never blocks, never raises."""
        if self.backend is None:
            return
        try:
            self.q.put_nowait((kind, row))
            self.stats["queued"] += 1
        except asyncio.QueueFull:
            self.stats["dropped"] += 1

    async def _flush(self, batch: dict[str, list]):
        for kind in ("session", "catalog", "event", "message"):  # parents first
            rows = batch.get(kind)
            if not rows:
                continue
            for attempt in range(3):
                try:
                    await self.backend.write(kind, rows)
                    self.stats["written"] += len(rows)
                    break
                except Exception as e:
                    self.stats["write_errors"] += 1
                    log.warning("sink write failed (%s)", type(e).__name__)
                    await asyncio.sleep(0.5 * 2**attempt)
                    if attempt == 2:
                        self.stats["dropped"] += len(rows)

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
            await self.q.put(None)
            await self._task
            self._task = None
            await self.backend.close()
