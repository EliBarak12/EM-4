import json
import unittest
from copy import deepcopy

from score import load, score
from reconstruct import predict, validate
from report import make


class BlindReplayTests(unittest.IsolatedAsyncioTestCase):
    def test_collision(self):
        mapping = load("private_map")
        self.assertEqual(mapping["q2"], mapping["q6"])
        for field in ("questions", "answers"):
            self.assertNotEqual(load(field)["q2"], load(field)["q6"])

    def test_coverage(self):
        t, rows = score()
        self.assertEqual((t["calls"], t["visible"], t["aligned"], t["extra"]), (35,15,15,0))
        self.assertEqual((t["matched"], t["criteria"], t["covered"]), (37,60,4))
        self.assertEqual(t["distinct_views"], [7,11,11])
        self.assertEqual([q for q in sorted(rows) if any(not r["scope"] for r in rows[q])], ["q12","q9"])

    def test_no_original_questions_or_conversation_labels(self):
        packet = load("packet")
        raw = json.dumps(packet, ensure_ascii=False)
        for text in [v[1] for v in load("questions").values()] + list(load("follow").values()):
            self.assertNotIn(text,raw)
        for key, view in packet["traces"].items():
            self.assertRegex(key, "^[a-f0-9]{12}$")
            self.assertEqual(set(view), {"calls","server"})
            for call in view["calls"]:
                self.assertEqual(set(call), {"tool","arguments","result","error"})

    async def test_optional_provider(self):
        packet, guesses = load("packet"), load("predictions")
        async def provider(prompt):
            sent = json.loads(prompt.splitlines()[-1])
            self.assertEqual(len(sent["traces"]), 1)
            key = next(iter(sent["traces"]))
            return {key: guesses[key]}
        self.assertEqual(await predict(packet, provider), guesses)

    def test_invalid_references(self):
        packet, guesses = load("packet"), load("predictions")
        key = next(iter(guesses))
        g = deepcopy(guesses[key])
        for bad in ([0], [], [True], [999], [2,1]):
            g["requests"][0]["calls"] = bad
            with self.assertRaises(ValueError):
                validate(packet["traces"][key],g)

    def test_report(self):
        report = make()
        self.assertEqual(report.count("<article "),12)
        self.assertEqual(report.count("<section>"),17)
        self.assertEqual(report.count("<details>"),report.count("</details>"))
        self.assertNotIn("<script", report)
