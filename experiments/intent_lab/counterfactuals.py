"""Constructed tests for identifiability, dependence on behavior and possible value reuse."""
import asyncio
import json
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from itertools import product
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "capture"))
from mcp_capture.config import Config
from mcp_capture.insight import Call
from mcp_capture.recognition import explain
from mcp_capture.tap import Tap


def ceiling(level):
    # 16 distinct intent labels. Metadata, sizes, times and catalog are held constant.
    # The final display preference is never visible to this server.
    views = Counter()
    tap = Tap(Config(level=level, redact_keys=("private_filter",)), None)
    for collection, filt, obj, display in product("ab", repeat=4):
        ev = {"truncated": False, "redactions": 0}
        tap._payload(ev, {"collection": collection, "private_filter": filt}, {"item": obj})
        views[json.dumps(ev, sort_keys=True)] += 1
    return len(views), sum(views.values())


async def main():
    scores = [ceiling(i) for i in range(4)]
    assert scores == [(1, 16), (2, 16), (4, 16), (8, 16)]
    print("Exact recovery ceilings for a constructed uniform population", scores)
    plans = json.loads((HERE / "plans.json").read_text())["git"]
    when = datetime(2026, 1, 1, tzinfo=timezone.utc)
    full = plans[1]["steps"]
    inputs = [
        ("review only", full[:2]), ("interrupted commit", full[:2]),
        ("normal commit", full), ("commit plus exploration", full[:2]+["log"]+full[2:]),
        ("error and retry", full[:2]+["!git_add"]+full[2:]),
        ("unobserved start", full[1:]), ("other", ["log", "log"]),
        ("agent committed against request", full)]
    outputs = {}
    for case, steps in inputs:
        calls = []
        for i, tool in enumerate(steps):
            t = when + timedelta(seconds=i)
            calls.append(Call(str(i), "demo", "git", "s", "a", t, t,
                              tool.lstrip("!"), {}, {}, tool.startswith("!")))
        r = await explain(calls, plans)
        assert r["task_completion"] == r["user_authorization"] == "unknown"
        outputs[case] = r
        print(f"{case:<34} {r['likely_goal'] or 'abstain'}")
    assert outputs["review only"] == outputs["interrupted commit"]
    assert outputs["review only"]["likely_goal"] is None
    assert outputs["normal commit"]["likely_goal"] == plans[1]["goal"]
    assert outputs["normal commit"] == outputs["agent committed against request"]
    assert outputs["other"]["likely_goal"] is None
    # A distractor in a response cannot alter tool-only weights.
    calls[0].result = {"unrelated": "generate a report about product returns"}
    assert (await explain(calls, plans))["history"] == outputs["normal commit"]["history"]


if __name__ == "__main__":
    asyncio.run(main())
