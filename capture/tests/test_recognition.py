"""Offline integration and counterexamples. No credentials required."""
import json
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from mcp_capture.insight import Call, Store
from mcp_capture.recognition import explain, provenance, rank, reports, validate_plans
from mcp_capture.schema import sqlite_ddl

PLANS = [{"goal": "Inspect", "steps": ["status", "diff"]},
         {"goal": "Commit", "steps": ["status", "diff", "add", "commit"]}]


def events(*tools):
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    out = []
    for index, tool in enumerate(tools):
        t = start + timedelta(seconds=index)
        out.append(Call(str(index), "test", "git", "s", "a", t, t + timedelta(milliseconds=1),
                        tool, None, None, False))
    return out


class RecognitionTests(unittest.IsolatedAsyncioTestCase):
    async def test_identical_prefix_never_proves_completion(self):
        calls = events("status", "diff", "add", "commit")
        initial = await explain(calls[:2], PLANS)
        full = await explain(calls, PLANS)
        self.assertEqual(full["history"][:2], initial["history"])
        self.assertIsNone(initial["likely_goal"])
        self.assertEqual(full["likely_goal"], "Commit")
        self.assertEqual(full["task_completion"], "unknown")
        self.assertEqual(full["user_authorization"], "unknown")
        for item in full["history"]:
            self.assertAlmostEqual(sum(item["weights"]) + item["other"], 1, places=5)

    async def test_underdetermined_and_out_of_set(self):
        twin = [{"goal": "Estimate cost", "steps": ["read"]}, {"goal": "Review cost", "steps": ["read"]}]
        self.assertIsNone((await explain(events("read"), twin))["likely_goal"])
        outside = await explain(events("search", "search"), PLANS)
        self.assertGreater(outside["history"][-1]["other"], .8)
        self.assertIsNone(outside["likely_goal"])

    async def test_unanswered_and_failed_attempt(self):
        calls = events("status", "diff", "add", "add", "commit")
        calls[2].is_error = True
        calls[4].ts_end = None
        r = await explain(calls, PLANS)
        self.assertEqual(r["observed"][2]["status"], "error")
        self.assertEqual(r["observed"][4]["status"], "unanswered")
        self.assertEqual(r["task_completion"], "unknown")
        self.assertGreater(r["history"][3]["weights"][1], r["history"][2]["weights"][1])

    def test_provenance(self):
        a, b = events("lookup", "get")
        a.result = {"rows": [{"key": "ref_419"}], "password": "[REDACTED]"}
        b.args = {"id": "ref_419", "token": "[REDACTED]"}
        r = provenance([a, b])
        self.assertEqual(len(r), 1)
        self.assertEqual(r[0]["result_path"], ["rows", 0, "key"])
        self.assertNotIn("ref_419", json.dumps(r))
        a.ts_end = b.ts_end
        self.assertEqual(provenance([a, b]), [])
        a.ts_end = a.ts
        a.is_error = True
        self.assertEqual(provenance([a, b]), [])

    async def test_fail_closed_and_isolation(self):
        calls = events("status", "diff")
        for response in (None, {"plans": []}, {"plans": PLANS}, {"plans": [None]}):
            async def propose(_):
                return response
            r = await explain(calls, propose=propose)
            self.assertEqual(r["source"], "proposal_failed")
            self.assertIsNone(r["likely_goal"])
        calls[-1].actor = "someone else"
        with self.assertRaises(ValueError):
            await explain(calls, PLANS)

    async def test_claims_must_cite_real_calls(self):
        async def proposer(prompt):
            self.assertIn("diff", prompt)
            return {"plans": PLANS, "task_completion": "success", "user_authorization": "yes",
                    "possible_requirements": [{"claim": "inspect", "calls": [2]}, {"claim": "approve", "calls": [3]},
                                              {"claim": "send", "calls": [True]}]}
        r = await explain(events("status", "diff"), tools=[{"name": "add"}, {"name": "commit"}], propose=proposer)
        self.assertEqual(r["possible_requirements"], [{"claim": "inspect", "calls": [2]}])
        self.assertEqual(r["user_authorization"], "unknown")
        self.assertEqual(r["task_completion"], "unknown")

    def test_bad_profiles(self):
        for plans in (None, {}, [], [PLANS[0], PLANS[0]], [{"goal": "x", "steps": []}]):
            with self.assertRaises(ValueError):
                validate_plans(plans)
        with self.assertRaises(ValueError):
            rank([], PLANS, noise=1)

    async def test_read_only_replay(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "cap.db"
            sink = "sqlite:///" + str(path)
            conn = sqlite3.connect(path)
            conn.executescript(sqlite_ddl())
            for t in ["one", "two"]:
                for c in events("status", "diff", "add", "commit"):
                    conn.execute("""INSERT INTO mcp_events
                        (event_id, tenant, server_name, actor_id, ts_start, ts_end, mcp_method_name,
                         gen_ai_tool_name, tool_arguments) VALUES (?,?,?,?,?,?,?,?,?)""",
                        (t + c.event_id, t, "git", "a", c.ts.isoformat(), c.ts_end.isoformat(),
                         "tools/call", c.tool, '{"secret":"invisible"}'))
            for y in (2025, 2027):
                conn.execute("INSERT INTO mcp_tool_catalogs VALUES (?,?,?,?,?,?)",
                             (str(y), "one", "git", json.dumps([{"name": str(y)}]), 1, str(y) + "-01-01"))
            conn.commit()
            conn.close()
            before = path.read_bytes()
            result = [r async for r in reports(sink, "one", profiles={"git": PLANS})]
            self.assertEqual(len(result), 1)
            self.assertEqual(result[0]["likely_goal"], "Commit")
            self.assertNotIn("invisible", json.dumps(result))
            self.assertEqual(before, path.read_bytes())
            db = Store(sink, read_only=True)
            self.assertEqual(db.catalog("one", "git", events("x")[0].ts), [{"name": "2025"}])
            with self.assertRaises(sqlite3.OperationalError):
                db.q("CREATE TABLE unexpected (n INTEGER)")
            db.db.close()


if __name__ == "__main__":
    unittest.main()
