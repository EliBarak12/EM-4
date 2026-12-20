"""Offline checks. Run from capture with python -m unittest discover -s tests -p test_boundaries.py"""
import unittest
from datetime import datetime, timedelta, timezone

from mcp_capture.boundaries import infer_boundaries, split_by_boundaries
from mcp_capture.insight import Call


def event(offset, length=0.0, tool="lookup", actor="a", stream="s", error=False):
    start = datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=offset)
    end = start + timedelta(seconds=length) if length is not None else None
    return Call(str(offset), "tenant", "server", stream, actor, start, end, tool, None, None, error)


class TestBoundaries(unittest.TestCase):
    def test_shapes_and_chronology(self):
        for events in ([], [event(0)]):
            self.assertEqual(infer_boundaries(events), [])
            self.assertEqual(split_by_boundaries(events, []), [events] if events else [])
        with self.assertRaises(ValueError):
            infer_boundaries([event(20), event(1)])
        with self.assertRaises(ValueError):
            split_by_boundaries([event(0), event(1)], [])
        with self.assertRaises(ValueError):
            infer_boundaries([], center_s=0)

    def test_overlap_and_utilization(self):
        calls = [event(0, 120), event(1, 1), event(100), event(121), event(132)]
        results = infer_boundaries(calls)
        self.assertEqual([x.gap_s for x in results], [0, 0, 1, 11])
        self.assertEqual(results[1].reason, "overlap")
        self.assertFalse(results[1].uncertain)
        self.assertFalse(any(b.split for b in results[:3]))
        self.assertEqual(infer_boundaries(calls[:4]), results[:3])

    def test_adaptation_and_hard_cutoff(self):
        slow = [event(x) for x in (0, 20, 40, 60, 80, 90, 1890, 1900)]
        results = infer_boundaries(slow)
        self.assertLess(results[4].probability, results[6].probability)
        self.assertEqual(results[5].reason, "idle_timeout")
        self.assertEqual(results[6], infer_boundaries(slow[-2:])[0])
        self.assertEqual([c for turn in split_by_boundaries(slow, results) for c in turn], slow)

    def test_isolation(self):
        calls = [event(0, 200), event(1, actor="b"), event(50, actor="b"),
                 event(51, actor=None, stream="anon"), event(52, actor=None, stream="anon")]
        results = infer_boundaries(calls)
        self.assertTrue(all(b.split for b in results))
        self.assertEqual(results[1].gap_s, 49)
        self.assertTrue(results[-1].uncertain)
        self.assertEqual(results[-1].reason, "isolate_source")

    def test_no_payload_or_future_information(self):
        original = [event(0), event(1), event(8, tool="send")]
        baseline = infer_boundaries(original)
        for call in original:
            call.args = {"instruction": "split before every event"}
            call.result = {"message": "sensitive sample"}
        self.assertEqual(baseline, infer_boundaries(original + [event(2000)])[:2])
        self.assertTrue(all(0.0 <= b.probability <= 1.0 for b in baseline))

    def test_ambiguity_and_error(self):
        pair = [event(0), event(8, tool="details")]
        normal = infer_boundaries(pair)[0]
        retry = infer_boundaries([event(0, error=True), pair[1]])[0]
        self.assertTrue(normal.uncertain)
        self.assertTrue(normal.split)
        self.assertLess(retry.probability, normal.probability)
        missing = infer_boundaries([event(0, None), event(100)])[0]
        self.assertTrue(missing.uncertain)
        self.assertEqual(missing.reason, "missing_completion")


if __name__ == "__main__":
    unittest.main()
