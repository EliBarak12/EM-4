"""Decision policy and batch persistence. No network or model required."""
import json
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from mcp_capture.insight import Call, Store, analyze
from mcp_capture.recognition import explain, reports
from mcp_capture.schema import sqlite_ddl

START = datetime(2026, 1, 1, tzinfo=timezone.utc)
PLANS = [{"goal": "Review spending", "steps": ["accounts", "history", "categories"]},
         {"goal": "Find recurring payments", "steps": ["accounts", "history", "recurring"]}]


def trace():
    rows = []
    for i, name in enumerate(PLANS[1]["steps"]):
        t = START + timedelta(seconds=i)
        rows.append(Call(str(i), "t", "bank", "a", "a", t, t + timedelta(milliseconds=30),
                         name, {}, None, False))
    return rows


class Decisions(unittest.IsolatedAsyncioTestCase):
    async def test_shared_prefix_then_distinctive_step(self):
        calls = trace()
        r = await explain(calls[:2], PLANS)
        self.assertEqual((r["intent_status"], r["intent_display"], r["reason_code"]),
                         ("unknown", "We don’t know", "shared_trace"))
        self.assertIsNone(r["likely_goal"])
        r = await explain(calls, PLANS)
        self.assertEqual((r["intent_status"], r["likely_goal"], r["supporting_calls"]),
                         ("likely", "Find recurring payments", [3]))
        self.assertEqual((r["user_authorization"], r["task_completion"]), ("unknown", "unknown"))

    async def test_failed_or_incomplete_distinguishing_call(self):
        for key, value, reason in [("is_error", True, "no_distinctive_call"),
                                   ("truncated", True, "missing_evidence"), ("ts_end", None, "missing_evidence")]:
            calls = trace()
            setattr(calls[-1], key, value)
            r = await explain(calls, PLANS)
            self.assertEqual((r["reason_code"], r["likely_goal"], r["supporting_calls"]), (reason, None, []))

    async def test_no_alternative(self):
        self.assertEqual((await explain(trace()))["reason_code"], "no_hypotheses")
        self.assertEqual((await explain(trace(), PLANS[1:]))["reason_code"], "single_hypothesis")
        plans = [{"goal": "A", "steps": ["accounts"]}, {"goal": "B", "steps": ["history"]}]
        self.assertEqual((await explain(trace()[:1], plans))["reason_code"], "single_call")

    async def test_uncertain_skips_proposer(self):
        async def unexpected(prompt):
            self.fail("should not send uncertain group")
        r = await explain(trace(), propose=unexpected, grouping_uncertain=True)
        self.assertEqual(r["reason_code"], "uncertain_grouping")


class Persistence(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "db.sqlite"
        self.sink = "sqlite:///" + str(path)
        self.db = sqlite3.connect(path, isolation_level=None)
        self.addCleanup(self.db.close)
        self.db.executescript(sqlite_ddl())
        self.db.execute("INSERT INTO mcp_tool_catalogs VALUES (?,?,?,?,?,?)",
                        ("h", "t", "bank", '[{"name":"categories"}]', 1, (START - timedelta(days=1)).isoformat()))
        for c in trace():
            self.db.execute("INSERT INTO mcp_events (event_id,tenant,server_name,actor_id,ts_start,ts_end,"
                            "mcp_method_name,gen_ai_tool_name,is_error) VALUES (?,?,?,?,?,?,?,?,?)",
                            (c.event_id, c.tenant, c.server, c.actor, c.ts.isoformat(), c.ts_end.isoformat(),
                             "tools/call", c.tool, 0))

    async def test_failure_retry_and_cache(self):
        async def broken(_):
            return {"plans": []}
        async def ok(_):
            return {"plans": PLANS}
        self.assertEqual((await analyze(self.sink, dry_run=True))["skipped"], 1)
        stats = await analyze(self.sink, llm_fn=broken)
        self.assertEqual((stats["unknown"], stats["failed"]), (0, 1))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM mcp_intents").fetchone(), (0,))
        self.assertEqual((await analyze(self.sink, llm_fn=ok))["likely"], 1)
        row = self.db.execute("SELECT intent_status,intent,supporting_calls,outcome,p_success FROM mcp_intents").fetchone()
        self.assertEqual(row, ("likely", "Find recurring payments", json.dumps([3]), "unknown", None))
        self.assertEqual((await analyze(self.sink, llm_fn=broken))["skipped"], 1)

    async def test_legacy_rows_remain_cached_and_ungraded(self):
        self.db.execute("CREATE TABLE mcp_intents(turn_key TEXT PRIMARY KEY, tenant TEXT, server_name TEXT,"
                        "stream_key TEXT, turn_index INTEGER, intent TEXT)")
        self.db.execute("INSERT INTO mcp_intents(turn_key,intent) VALUES ('old','Historical prediction')")
        store = Store(self.sink)
        self.addCleanup(store.db.close)
        self.assertEqual(store.done(), {"old"})
        self.assertEqual(store.q("SELECT intent,intent_status FROM mcp_intents"), [("Historical prediction", None)])

    async def test_unlinked_calls_remain_isolated(self):
        self.db.execute("UPDATE mcp_events SET actor_id=NULL")
        async def unexpected(_):
            self.fail("should not send unlinked calls")
        rows = [r async for r in reports(self.sink, propose=unexpected)]
        self.assertEqual([r["reason_code"] for r in rows], ["uncertain_grouping"] * 3)
        self.assertEqual((await analyze(self.sink, llm_fn=unexpected))["unknown"], 3)
