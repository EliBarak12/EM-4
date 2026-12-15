"""Run with python experiments/intent_lab/benchmark_test.py."""
import unittest
from dataclasses import replace

if __package__:
    from . import benchmark as bench
else:
    import benchmark as bench


class SavedBenchmarks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = bench.load()
        cls.small = [r for r in cls.rows if r.server in ("git", "time", "excel")]

    def test_fixture_counts_and_missing_grades(self):
        self.assertEqual(len(self.rows), 190)
        self.assertEqual(len({r.task for r in self.rows}), 140)
        self.assertEqual(len(bench.servers(self.rows)), 11)
        self.assertEqual(sum(r.judged[bench.BASE]["score"] is None for r in self.rows), 3)
        self.assertEqual(sum(r.passed is False for r in self.rows), 18)
        self.assertEqual(sum(r.passed is None for r in self.rows), 90)
        self.assertAlmostEqual(bench.macro(self.rows, lambda r: r.recall), .5986238466920285)

    def test_training_never_sees_held_server_labels(self):
        normal = bench.cross_fit(self.small, "evidence", lambda r: r.specific)
        flipped = bench.cross_fit(self.small, "evidence",
                                  lambda r: not r.specific if r.server == "git" else r.specific)
        for row in self.small:
            if row.server == "git":
                self.assertEqual(normal[row.id], flipped[row.id])

    def test_transcript_is_never_a_feature(self):
        for r in self.small:
            hidden = replace(r, id="hidden", prompt="hidden", n_req=-1, judged={}, passed=None)
            for mode in ("prior", "telemetry", "top", "evidence", "agreement", "outcome"):
                self.assertEqual(bench.signals(r, mode), bench.signals(hidden, mode))

    def test_task_leakage_is_rejected(self):
        clone = replace(self.small[0], id="duplicate", server="new")
        with self.assertRaisesRegex(ValueError, "crossed"):
            bench.cross_fit([clone, *self.small], "prior", lambda r: r.specific)

    def test_fixed_coverage_handles_ties(self):
        pred = {r.id: 0.5 for r in self.small}
        for c in (.1, .25, .5, .75, 1):
            specificity, recall = bench.select(self.small, pred, c)
            self.assertAlmostEqual(specificity, bench.macro(self.small, lambda r: r.specific))
            self.assertAlmostEqual(recall, bench.macro(self.small, lambda r: r.recall))

    def test_perfect_forecasts(self):
        pred = {r.id: int(r.specific) for r in self.small}
        self.assertEqual(bench.metrics(self.small, pred, lambda r: r.specific), (0., 0.))


if __name__ == "__main__":
    unittest.main()
