"""Optional single-gateway SQLite WAL outbox. Commit before signalling the writer."""

import json
import os
import sqlite3
from pathlib import Path


class Outbox:
    def __init__(self, path):
        f = Path(path)
        f.parent.mkdir(parents=True, exist_ok=True)
        os.close(os.open(f, os.O_CREAT | os.O_RDWR, 0o600))
        self.db = sqlite3.connect(f, isolation_level=None, timeout=0.1)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("CREATE TABLE IF NOT EXISTS outgoing(id INTEGER PRIMARY KEY,kind TEXT,payload TEXT)")

    def append(self, kind, row):
        self.db.execute(
            "INSERT INTO outgoing(kind,payload) VALUES(?,?)", (kind, json.dumps(row, default=str))
        )

    def take(self, limit):
        rows = self.db.execute(
            "SELECT id,kind,payload FROM outgoing ORDER BY id LIMIT ?", (limit,)
        ).fetchall()
        batch = {}
        for _, kind, raw in rows:
            batch.setdefault(kind, []).append(json.loads(raw))
        return (rows[-1][0] if rows else None), batch

    def ack(self, last):
        self.db.execute("DELETE FROM outgoing WHERE id<=?", (last,))
