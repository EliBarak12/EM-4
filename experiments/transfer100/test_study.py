"""Run python -m unittest test_study in this directory."""

from collections import Counter
from unittest import TestCase

from study import rows, summary


class TransferTest(TestCase):
    def setUp(self):
        self.data = list(rows())

    def test_accounting(self):
        self.assertEqual(100, len(self.data))
        self.assertEqual({10}, set(Counter(x["service"] for x in self.data).values()))
        self.assertEqual(
            summary(self.data),
            dict(
                n=100,
                hits=165,
                full=26,
                clean=22,
                extras=7,
                splits=5,
                writes=22,
                unique=95,
                calls=243,
                errors=0,
            ),
        )

    def test_repeated_observations(self):
        twins = [x for x in self.data if x["twins"]]
        self.assertEqual(10, len(twins))
        for row in twins:
            (other,) = [x for x in twins if x["key"] == row["key"] and x is not row]
            self.assertNotEqual(other["prompt"], row["prompt"])
            for field in ("calls", "paraphrase", "unknown"):
                self.assertEqual(other[field], row[field])

    def test_breakdown(self):
        for write, count, hits, exact in [(False, 78, 113, 10), (True, 22, 52, 12)]:
            stats = summary([x for x in self.data if x["write"] == write])
            self.assertEqual(
                (count, hits, exact), (stats["n"], stats["hits"], stats["clean"])
            )


class NormalizationTest(TestCase):
    def test_only_redaction_hashes_can_vary(self):
        from replay import canonical

        def trace(a, b):
            return {"calls": [{"result": [a, b], "arguments": {"query": "hello"}}]}

        a, b = "[PHONE:1234567890]", "[PHONE:abcdefabcd]"
        self.assertEqual(canonical(trace(a, a)), canonical(trace(b, b)))
        self.assertNotEqual(canonical(trace(a, a)), canonical(trace(a, b)))
        self.assertNotEqual(
            canonical(trace(a, a)), canonical(trace(a, "[CARD:1234567890]"))
        )
        self.assertNotEqual(
            canonical(trace(a, a)), canonical(trace(a, "different text"))
        )
