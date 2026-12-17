"""Walk forward by observed time. Only tool-name counts cross thread boundaries."""

from collections import Counter, defaultdict
from heapq import heappop, heappush

MIN_SUPPORT = 3


def walk(records):
    """Each record contains start, end, source, id, items and ordered tools per turn."""
    pending = []
    counts = defaultdict(Counter)
    for start, end, source, cid, items, turns in sorted(records):
        while pending and pending[0][0] < start:
            _, _, group, earlier = heappop(pending)
            # A conversation votes once per tool, at its first occurrence.
            seen = set()
            for i, tools in enumerate(earlier):
                for name in tools:
                    if name in seen:
                        continue
                    seen.add(name)
                    following = earlier[i + 1] if i + 1 < len(earlier) else []
                    counts[group, name][following[0] if following else None] += 1
        patterns = {}
        covered = set()
        for n, tools in enumerate(turns, 1):
            if not tools:
                continue
            name = tools[-1]
            if name in covered:
                continue
            covered.add(name)
            votes = counts[source, name]
            total = sum(votes.values())
            top = [
                (tool, num)
                for tool, num in votes.most_common()
                if tool and num >= MIN_SUPPORT
            ][:3]
            if top:
                patterns[str(n)] = {
                    "after": name,
                    "threads": total,
                    "next": [{"tool": tool, "count": num} for tool, num in top],
                }
        yield cid, items, patterns
        heappush(pending, (end, cid, source, turns))
