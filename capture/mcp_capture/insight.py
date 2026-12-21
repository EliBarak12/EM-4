"""Passive batch analysis with explicit abstention. build_prompt preserves the original
I6 prompt for reproducible comparisons only. Runtime decisions use recognition.explain.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import os
import re
import shutil
from .categories import activity
from dataclasses import dataclass
from datetime import datetime, timezone

MODEL = os.getenv("MCP_INSIGHT_MODEL", "claude-sonnet-5-5")
BURST_S = 0.5            # calls closer than this are one parallel batch, not a decision point
# Floor on the turn gap: a person reads the answer and types the next message, which takes tens of seconds.  The 3 s
# mixture threshold of experiments/forensics came from a simulated user that replied in 5-11 s; on 190 real agent
# sessions with one request each, 3 s cut 415 turns and 30 s cut 202 (agents sometimes think 30 s+ between calls).
MIN_TURN_GAP_S = float(os.getenv("MCP_INSIGHT_MIN_TURN_GAP", "30"))
DEFAULT_TURN_GAP_S = MIN_TURN_GAP_S  # used when there are too few gaps to fit the mixture
IDLE_S = 30 * 60

INTENT_COLUMNS = [
    ("turn_key", "TEXT PRIMARY KEY", "TEXT PRIMARY KEY"),
    ("tenant", "TEXT", "TEXT"),
    ("server_name", "TEXT", "TEXT"),
    ("stream_key", "TEXT", "TEXT"),          # mcp_session_id or actor_id the turn came from
    ("actor_id", "TEXT", "TEXT"),
    ("user_id", "TEXT", "TEXT"),
    ("client_turn_id", "TEXT", "TEXT"),
    ("profile_client", "TEXT", "TEXT"),
    ("parameter_profile", "JSONB", "TEXT"),
    ("turn_index", "INTEGER", "INTEGER"),    # order of the turn inside its stream
    ("ts_start", "TIMESTAMPTZ", "TEXT"),
    ("ts_end", "TIMESTAMPTZ", "TEXT"),
    ("event_ids", "JSONB", "TEXT"),
    ("n_calls", "INTEGER", "INTEGER"),
    ("n_writes", "INTEGER", "INTEGER"),
    ("n_errors", "INTEGER", "INTEGER"),
    ("intent", "TEXT", "TEXT"),
    ("requirements", "JSONB", "TEXT"),
    ("candidates", "JSONB", "TEXT"),
    ("outcome", "TEXT", "TEXT"),
    ("p_success", "DOUBLE PRECISION", "REAL"),
    ("evidence", "TEXT", "TEXT"),
    ("formula", "TEXT", "TEXT"),
    ("model", "TEXT", "TEXT"),
    ("grouping_status","TEXT","TEXT"),
    ("turn_gap_s", "DOUBLE PRECISION", "REAL"),
    ("created_at", "TIMESTAMPTZ", "TEXT"),
]
DECISION_COLUMNS = [
    ("category", "TEXT", "TEXT"),
    ("tool_names", "JSONB", "TEXT"),
    ("unknowns", "JSONB", "TEXT"),
    ("intent_status", "TEXT", "TEXT"),
    ("reason_code", "TEXT", "TEXT"),
    ("supporting_calls", "JSONB", "TEXT"),
    ("possible_requirements", "JSONB", "TEXT"),
]
INTENT_COLUMNS.extend(DECISION_COLUMNS)
JSON_COLS = {"parameter_profile", "tool_names", "unknowns", "event_ids", "requirements", "candidates", "supporting_calls", "possible_requirements"}


def intents_ddl(pg: bool) -> str:
    cols = ",\n  ".join(f"{n} {p if pg else s}" for n, p, s in INTENT_COLUMNS)
    return (f"CREATE TABLE IF NOT EXISTS mcp_intents (\n  {cols}\n);\n"
            "CREATE INDEX IF NOT EXISTS mcp_intents_stream ON mcp_intents (tenant, server_name, stream_key, turn_index);")


# ---------------------------------------------------------------- 1. load

@dataclass
class Call:
    event_id: str
    tenant: str
    server: str
    stream: str
    actor: str | None
    ts: datetime
    ts_end: datetime | None
    tool: str
    args: object
    result: object
    is_error: bool
    capture_level: int | None = None
    truncated: bool = False
    redactions: int = 0
    session_linked: bool = False
    client: str | None = None
    domain: str | None = None
    result_status: str | None = None
    user_id: str | None = None
    client_turn_id: str | None = None


def _ts(v) -> datetime:
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=timezone.utc)
    d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _json(v):
    if isinstance(v, (str, bytes)):
        try:
            return json.loads(v)
        except ValueError:
            return v
    return v


class Store:
    """Thin sync access to the capture DB (the pipeline is a batch job, not the hot path)."""

    def __init__(self, sink: str, *, read_only: bool = False):
        self.pg = sink.startswith("postgres")
        if self.pg:
            import psycopg
            self.db = psycopg.connect(sink, autocommit=True)
            if read_only:
                self.db.read_only = True
            self.ph = "%s"
        elif sink.startswith("sqlite:///"):
            import sqlite3
            path = sink[len("sqlite:///"):]
            if read_only:
                from pathlib import Path
                path = Path(path).resolve().as_uri() + "?mode=ro"
            self.db = sqlite3.connect(path, isolation_level=None, uri=read_only)
            self.ph = "?"
        else:
            raise SystemExit(f"analyze needs a postgresql:// or sqlite:/// sink, got {sink!r}")
        if read_only:
            return
        self.db.execute("""CREATE TABLE IF NOT EXISTS mcp_reconstructions (
            tenant TEXT, server_name TEXT, conversation_key TEXT, fingerprint TEXT,
            model TEXT, estimates TEXT, PRIMARY KEY(tenant,server_name,conversation_key))""")
        self.db.execute("""CREATE TABLE IF NOT EXISTS mcp_turn_events (
           tenant TEXT,server_name TEXT,event_id TEXT,turn_key TEXT,PRIMARY KEY(tenant,server_name,event_id))""")
        self.db.execute("CREATE INDEX IF NOT EXISTS mcp_event_turn ON mcp_turn_events(tenant,server_name,turn_key)")
        self.db.execute("""CREATE TABLE IF NOT EXISTS mcp_turn_estimates (
           tenant TEXT,server_name TEXT,turn_key TEXT,conversation_key TEXT,estimate TEXT,
           PRIMARY KEY(tenant,server_name,turn_key))""")
        self.db.execute("""CREATE TABLE IF NOT EXISTS mcp_dirty_turns (
           tenant TEXT,server_name TEXT,turn_key TEXT,version TEXT,PRIMARY KEY(tenant,server_name,turn_key))""")
        for stmt in intents_ddl(self.pg).split(";"):
            if stmt.strip():
                self.db.execute(stmt)

        # Additive migration. Historic I6 rows remain versioned and ungraded.
        existing = {c[0] for c in self.db.execute("SELECT * FROM mcp_intents LIMIT 0").description}
        for name, pg_type, sqlite_type in INTENT_COLUMNS:
            if name not in existing:
                clause = "IF NOT EXISTS " if self.pg else ""
                self.db.execute(f"ALTER TABLE mcp_intents ADD COLUMN {clause}{name} {pg_type if self.pg else sqlite_type}")

        self.db.execute("CREATE INDEX IF NOT EXISTS mcp_intents_by_stream_time ON mcp_intents(tenant,server_name,stream_key,ts_start)")
        self.db.execute("CREATE INDEX IF NOT EXISTS mcp_profile_client ON mcp_intents(tenant,server_name,profile_client,ts_end DESC,turn_key DESC)")
        self.db.execute("CREATE INDEX IF NOT EXISTS mcp_profile_user ON mcp_intents(tenant,server_name,profile_client,user_id,ts_end DESC,turn_key DESC)")
        self.db.execute("CREATE INDEX IF NOT EXISTS mcp_intents_time ON mcp_intents(tenant,ts_start DESC,turn_key)")

    def q(self, sql: str, args=()):
        return self.db.execute(sql.replace("?", self.ph), args).fetchall()

    def calls(self, tenant: str | None, server: str | None, since: str | None, *, pending=None, limit=257, event_ids=None) -> list[Call]:
        where, args = ["mcp_method_name = 'tools/call'"], []
        for col, v in (("tenant", tenant), ("server_name", server)):
            if v:
                where.append(f"{col} = ?"); args.append(v)
        if since:
            where.append("ts_start >= ?"); args.append(since)
        if event_ids:
            where.append("event_id IN ("+",".join("?" for _ in event_ids)+")")
            args.extend(event_ids)
        if pending is not None:
            # Bound index probes to the leased page and prune unrelated date partitions.
            page=self.q("SELECT ts_start,event_id FROM mcp_pending WHERE stream=? ORDER BY ts_start,event_id LIMIT ?",(pending,limit))
            if not page:
                return []
            where.append("ts_start BETWEEN ? AND ? AND event_id IN ("+",".join("?" for _ in page)+")")
            args.extend([page[0][0],page[-1][0],*[p[1] for p in page]])
        rows = self.q("SELECT event_id, tenant, server_name, coalesce(capture_stream,mcp_session_id, actor_id, 'anon'), actor_id, ts_start,"
                      " ts_end, gen_ai_tool_name, tool_arguments, tool_result, is_error, capture_level, truncated, "
                      "redactions, mcp_session_id,client_name,domain,result_status,user_id,client_turn_id FROM mcp_events WHERE "
                      + " AND ".join(where) + " ORDER BY ts_start, event_id", args)
        return [Call(str(r[0]), r[1], r[2] or "?", r[3], r[4], _ts(r[5]), _ts(r[6]) if r[6] else None, r[7] or "?",
                     _json(r[8]), _json(r[9]), bool(r[10]), r[11], bool(r[12]), r[13] or 0, bool(r[14] or r[3].startswith("client_")),r[15],r[16],r[17],r[18],r[19]) for r in rows]

    def catalog(self, tenant: str, server: str, as_of: datetime | None = None) -> list[dict]:
        if as_of is not None:
            rows = self.q("SELECT tools FROM mcp_tool_catalogs WHERE tenant = ? AND server_name = ? "
                          "AND first_seen <= ? ORDER BY first_seen DESC LIMIT 1",
                          (tenant, server, as_of if self.pg else as_of.astimezone(timezone.utc).isoformat(timespec="milliseconds")))
            return (_json(rows[0][0]) or []) if rows else []
        rows = self.q("SELECT tools FROM mcp_tool_catalogs WHERE tenant = ? AND server_name = ? ORDER BY first_seen DESC",
                      (tenant, server))
        return (_json(rows[0][0]) or []) if rows else []

    def done(self) -> set[str]:
        return {r[0] for r in self.q("SELECT turn_key FROM mcp_intents")}

    def save(self, row: dict):
        from .worker import transaction
        active = self.db.info.transaction_status if self.pg else self.db.in_transaction
        if active:
            return self._save(row)
        with transaction(self):
            self._save(row)

    def _save(self, row: dict):
        scope=(row["tenant"],row["server_name"])
        ids=row["event_ids"]
        key=row["turn_key"]
        # Supersede a former partition on re-analysis. Preserve disjoint turns.
        previous=set()
        for offset in range(0,len(ids),400):
            batch=ids[offset:offset+400]
            previous.update(v[0] for v in self.q("SELECT DISTINCT turn_key FROM mcp_turn_events WHERE tenant=? AND server_name=? AND event_id IN ("+",".join("?" for _ in batch)+")",(*scope,*batch)))
        # Old rows predate the reverse index. Find only matching event IDs in this scope.
        if not previous:
            for old,events in self.q("""SELECT turn_key,event_ids FROM mcp_intents i
                WHERE tenant=? AND server_name=? AND stream_key=? AND ts_start<=? AND ts_end>=?
                AND NOT EXISTS (SELECT 1 FROM mcp_turn_events t WHERE t.tenant=i.tenant AND
                    t.server_name=i.server_name AND t.turn_key=i.turn_key)""",
                    (*scope,row["stream_key"],row["ts_end"] if self.pg else row["ts_end"].isoformat(),
                     row["ts_start"] if self.pg else row["ts_start"].isoformat())):
                if set(ids).intersection(_json(events) or []):
                    previous.add(old)
        for old in previous | {key}:
            for table in ("mcp_turn_events","mcp_turn_estimates","mcp_dirty_turns","mcp_intents"):
                self.db.execute(f"DELETE FROM {table} WHERE tenant=? AND server_name=? AND turn_key=?".replace("?",self.ph),(*scope,old))
        for offset in range(0,len(ids),400):
            batch=ids[offset:offset+400]
            self.db.execute("INSERT INTO mcp_turn_events(tenant,server_name,event_id,turn_key) VALUES "+",".join(["("+",".join([self.ph]*4)+")"]*len(batch)),[v for eid in batch for v in (*scope,eid,key)])
        self.db.execute("INSERT INTO mcp_dirty_turns VALUES (?,?,?,?)".replace("?",self.ph),(*scope,key,str(row["created_at"])))
        cols = [c[0] for c in INTENT_COLUMNS]
        vals = []
        for c in cols:
            v = row.get(c)
            if c in JSON_COLS and v is not None:
                if self.pg:
                    from psycopg.types.json import Jsonb
                    v = Jsonb(v)
                else:
                    v = json.dumps(v, ensure_ascii=False)
            elif isinstance(v, datetime) and not self.pg:
                v = v.isoformat()
            vals.append(v)
        upsert = "ON CONFLICT (turn_key) DO UPDATE SET " + ", ".join(f"{c} = excluded.{c}" for c in cols[1:])
        self.db.execute(f"INSERT INTO mcp_intents ({','.join(cols)}) VALUES ({','.join([self.ph] * len(cols))}) {upsert}", vals)


# ---------------------------------------------------------------- 2. turns

def gmm_threshold(gaps: list[float]) -> float:
    """2-component Gaussian mixture on log(gap) by EM; the threshold is where the two posteriors are equal."""
    x = sorted(math.log(g + 0.05) for g in gaps)
    m1, m2 = x[len(x) // 4], x[3 * len(x) // 4]
    s1 = s2 = 1.0
    p = 0.5
    pdf = lambda v, m, s: math.exp(-((v - m) / s) ** 2 / 2) / s
    for _ in range(300):
        r = [p * pdf(v, m1, s1) / (p * pdf(v, m1, s1) + (1 - p) * pdf(v, m2, s2) + 1e-300) for v in x]
        n1 = sum(r)
        n2 = len(x) - n1
        if n1 < 1e-6 or n2 < 1e-6:
            break
        m1 = sum(ri * v for ri, v in zip(r, x)) / n1
        m2 = sum((1 - ri) * v for ri, v in zip(r, x)) / n2
        s1 = max(0.05, math.sqrt(sum(ri * (v - m1) ** 2 for ri, v in zip(r, x)) / n1))
        s2 = max(0.05, math.sqrt(sum((1 - ri) * (v - m2) ** 2 for ri, v in zip(r, x)) / n2))
        p = n1 / len(x)
    lo, hi = sorted([m1, m2])
    grid = [lo + (hi - lo) * k / 400 for k in range(401)]
    best = min(grid, key=lambda v: abs(p * pdf(v, m1, s1) - (1 - p) * pdf(v, m2, s2)))
    return math.exp(best) - 0.05


def streams(calls: list[Call]) -> dict[tuple, list[Call]]:
    out: dict[tuple, list[Call]] = {}
    for c in calls:
        out.setdefault((c.tenant, c.server, c.stream), []).append(c)
    return out


def gaps(stream: list[Call]) -> list[float]:
    """Idle time before each call after the first: from the end of the previous call (the assistant was thinking or
    the user was typing), so a slow tool does not look like a new question."""
    out = []
    busy=stream[0].ts if stream else None
    for a, b in zip(stream, stream[1:]):
        busy=max(busy,a.ts_end or a.ts)
        out.append(max(0.0, (b.ts - busy).total_seconds()))
    return out


def fit_turn_gap(all_streams: list[list[Call]], min_points: int = 30) -> float:
    g = [x for s in all_streams for x in gaps(s) if BURST_S <= x < IDLE_S]
    if len(g) < min_points:
        return DEFAULT_TURN_GAP_S
    return max(MIN_TURN_GAP_S, gmm_threshold(g))


def split_turns(stream: list[Call], turn_gap_s: float) -> list[list[Call]]:
    turns = [[stream[0]]] if stream else []
    for gap, c in zip(gaps(stream), stream[1:]):
        prev = turns[-1][-1]
        if (prev.client_turn_id != c.client_turn_id or (not c.client_turn_id and gap >= turn_gap_s)):
            turns.append([c])
        else:
            turns[-1].append(c)
    return turns


# ---------------------------------------------------------------- 3. intent (I6)

READ_SQL = re.compile(r"^\s*(with\b[\s\S]*?\)\s*)?(select|show|describe|explain|pragma|values)\b", re.I)
WRITE_NAME = re.compile(r"(write|create|update|delete|remove|move|rename|insert|edit|set|add|drop|alter|put|post|send|"
                        r"push|commit|merge|apply|upload|click|fill|type|navigate|press|drag|import|format|copy)", re.I)


def is_write(c: Call, readonly: dict[str, bool]) -> bool:
    """State-changing call? SQL text first, then the server's readOnlyHint annotation, then the tool name."""
    a = c.args if isinstance(c.args, dict) else {}
    sql = a.get("sql") or a.get("query")
    if isinstance(sql, str) and re.search(r"sql|query", c.tool, re.I):
        return not READ_SQL.match(sql)
    if c.tool in readonly:
        return not readonly[c.tool]
    return bool(WRITE_NAME.search(c.tool))


def clip(v, n: int) -> str:
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, default=str)
    return s if len(s) <= n else s[: n // 2] + f" …[{len(s)} chars]… " + s[-n // 2:]


def render(turn: list[Call], budget: int = 70000) -> str:
    lines = []
    for i, c in enumerate(turn, 1):
        err = " ERROR" if c.is_error else ""
        line = f"{i}. {c.tool}({clip(c.args, 700) if c.args is not None else ''}){err}"
        if c.result is not None:
            line += f"\n   -> {clip(c.result, 900)}"
        lines.append(line)
    return clip("\n".join(lines), budget)


def catalog_text(tools: list[dict]) -> str:
    return "\n".join(f"- {t.get('name')}: {(t.get('description') or '')[:160]}" for t in tools) or "(not captured)"


PROMPT = """You analyse anonymous MCP server telemetry. One user (through their AI assistant) used the server below in one
turn of a conversation. You never see the user's words or the assistant's reply - only what the server logged.
Server: {server}. Tool calls in this turn: {n}.

The server offers these tools:
{catalog}

Tool calls with arguments{and_results}:
{trace}

Plan recognition: propose 3 candidate requests the user could have made. For each, judge how cheaply an assistant
would reach it with these tools and whether the observed calls are the plan an assistant would follow for it (an
unnecessary or missing step lowers its likelihood). Rank them.
Return ONLY JSON: {{"result": {{"candidates": [{{"intent": "...", "likelihood": <0..1>}}],
"intent": "<the top candidate, fully specific: what, on which objects, with which constraints/required outputs>",
"requirements": ["<each concrete thing the user asked for>"], "outcome": "success|failure",
"p_success": <0..1, probability every requirement was fully met>, "evidence": "<one sentence>"}}}}"""


def build_prompt(server: str, turn: list[Call], tools: list[dict]) -> str:
    has_results = any(c.result is not None for c in turn)
    return PROMPT.format(server=server, n=len(turn), catalog=catalog_text(tools),
                         and_results=" and results" if has_results else " (results not captured)", trace=render(turn))


def parse(text: str) -> dict | None:
    for m in re.finditer(r"\{", text or ""):
        try:
            obj, _ = json.JSONDecoder().raw_decode(text[m.start():])
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and isinstance(obj.get("result"), dict):
            return obj["result"]
    return None


async def llm(prompt: str, model: str = MODEL) -> dict | None:
    """Anthropic API when a key is set, else the local `claude` CLI (headless, no tools)."""
    for attempt in range(3):
        try:
            if os.getenv("ANTHROPIC_API_KEY"):
                import anthropic
                msg = await anthropic.AsyncAnthropic().messages.create(
                    model=model, max_tokens=2000, messages=[{"role": "user", "content": prompt}])
                text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
            elif shutil.which("claude"):
                p = await asyncio.create_subprocess_exec(
                    "claude", "-p", prompt, "--model", model, "--tools", "", "--output-format", "json",
                    "--setting-sources", "", stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
                out, _ = await p.communicate()
                text = json.loads(out).get("result") or ""
            else:
                raise SystemExit("analyze needs ANTHROPIC_API_KEY (pip install anthropic) or the claude CLI")
            r = parse(text)
            if r is not None:
                return r
        except SystemExit:
            raise
        except Exception:
            await asyncio.sleep(2 ** attempt)
    return None


# ---------------------------------------------------------------- 4. run

def turn_key(turn: list[Call]) -> str:
    first=turn[0]
    return hashlib.sha256(json.dumps([first.tenant,first.server,first.event_id]).encode()).hexdigest()[:32]


def intent_row(turn, r, readonly, idx, gap, model):
    return {**activity(turn), "unknowns": r.get("unknowns", []),
            "turn_key": turn_key(turn), "tenant": turn[0].tenant, "server_name": turn[0].server,
            "stream_key": turn[0].stream, "actor_id": turn[0].actor, "user_id": turn[0].user_id,
            "client_turn_id": turn[0].client_turn_id, "turn_index": idx, "ts_start": turn[0].ts, "ts_end": max(c.ts_end or c.ts for c in turn),
            "event_ids": [c.event_id for c in turn], "n_calls": len(turn),
            "n_writes": sum(is_write(c, readonly) for c in turn),
            "n_errors": sum(c.is_error for c in turn), "intent": r["likely_goal"],
            "intent_status": r["intent_status"], "reason_code": r["reason_code"],
            "supporting_calls": r["supporting_calls"], "possible_requirements": r["possible_requirements"],
            "requirements": [], "candidates": r["candidates"],
            "outcome": "unknown", "p_success": None,
            "evidence": r["reason"], "formula": "intent_v2", "model": model,
            "grouping_status": ("client_reported" if turn[0].client_turn_id else "host" if turn[0].stream.startswith("msg_") else "uncertain" if r.get("grouping_uncertain")
                              else "unlinked" if turn[0].stream=="anon" else "estimated"),
            "turn_gap_s": gap, "created_at": datetime.now(timezone.utc)}


async def analyze(sink: str, tenant: str | None = None, server: str | None = None, since: str | None = None,
                  turn_gap_s: float | None = None, concurrency: int = 4, model: str = MODEL, dry_run: bool = False,
                  llm_fn=None) -> dict:
    from .recognition import explain
    from .boundaries import infer_boundaries
    store = Store(sink)
    calls = store.calls(tenant, server, since)
    by_stream = {}
    for c in calls:
        key = (c.tenant, c.server, c.stream, c.actor, c.session_linked)
        by_stream.setdefault(key, []).append(c)
    gap = turn_gap_s or fit_turn_gap(list(by_stream.values()))
    done = {k:_json(ids) for k,ids in store.q("SELECT turn_key,event_ids FROM mcp_intents")}
    sem = asyncio.Semaphore(concurrency)
    llm_fn = llm_fn or (lambda p: llm(p, model))
    stats = {"calls": len(calls), "streams": len(by_stream), "turn_gap_s": round(gap, 2), "turns": 0, "analyzed": 0,
             "skipped": 0, "failed": 0, "unknown": 0, "likely": 0}

    async def run_stream(key, stream):
        ten, srv, sk, actor, linked = key
        isolated = sk=="anon" or (not linked and not actor)
        sessions = [[c] for c in stream] if isolated else split_turns(stream, IDLE_S)
        idx = 0
        for sess in sessions:
            boundaries = infer_boundaries(sess)
            start = 0
            for turn in split_turns(sess, gap):
                end = start + len(turn)
                uncertain = isolated or any(b.uncertain or b.split for b in boundaries[start:end-1])
                uncertain |= start > 0 and (boundaries[start-1].uncertain or not boundaries[start-1].split)
                uncertain |= end < len(sess) and (boundaries[end-1].uncertain or not boundaries[end-1].split)
                start = end
                idx += 1
                stats["turns"] += 1
                k = turn_key(turn)
                if done.get(k)==[c.event_id for c in turn] or dry_run:
                    stats["skipped"] += 1
                    continue
                tools = store.catalog(ten, srv, turn[0].ts)
                readonly = {t["name"]: bool(t["annotations"]["readOnlyHint"]) for t in tools
                            if "readOnlyHint" in (t.get("annotations") or {})}
                # Avoid sending unrelated events to a model when boundaries disagree.
                async with sem:
                    r = await explain(turn, tools=tools, propose=None if uncertain else llm_fn,
                                      grouping_uncertain=uncertain)
                if r["source"] == "proposal_failed":
                    stats["failed"] += 1
                    continue
                store.save(intent_row(turn, r, readonly, idx, gap, model))
                stats[r["intent_status"]] += 1
                stats["analyzed"] += 1

    try:
        await asyncio.gather(*(run_stream(k, s) for k, s in by_stream.items()))
        return stats
    finally:
        store.db.close()
