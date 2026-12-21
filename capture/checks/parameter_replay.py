"""Compare selection of literal argument clues on two fixed datasets, without a model."""

import json
import re
import random
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zipfile import ZipFile

from mcp_capture.config import Config
from mcp_capture.insight import Call
from mcp_capture.parameters import profile, summarize
from mcp_capture.redact import redact

ROOT = Path(__file__).resolve().parents[2] / "experiments"


def load(p):
    return json.loads(p.read_text())


def scenarios(source):
    base = ROOT / source
    if source == "original100":
        with ZipFile(base / "records.zip") as records:
            for folder in sorted((base / "operators").glob("*/catalog.json")):
                server = folder.parent.name
                for i in range(10):
                    lines = records.read(f"replay/{server}/{i + 1}/actions.jsonl").splitlines()
                    yield server, i, load(folder), [json.loads(x) for x in lines]
    else:
        for p in sorted(base.glob("*/traces.json")):
            traces = load(p)
            mapping = load(p.parent / "map.json")
            for i in range(10):
                calls = traces[mapping[str(i + 1)]]["calls"]
                yield (
                    p.parent.name,
                    i,
                    load(p.parent / "tools.json"),
                    [[[c["tool"], c["arguments"]], c["result"]] for c in calls],
                )


def select(source, seed=None):
    cfg = Config(hash_salt="test-only", level=3)
    histories = {}
    rng = random.Random(seed)
    for server, i, tools, events in scenarios(source):
        history = histories.setdefault(server, [])
        if not history:
            users = [str(j % 3) for j in range(10)]
            if seed is not None:
                rng.shuffle(users)
        user = users[i]  # Synthetic groups only. Each server's scenarios are contiguous.
        turn = []
        for n, ((tool, args), result) in enumerate(events):
            ts = datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(days=i, seconds=n)
            clean = redact([args, result], cfg.redact_keys, cfg.hash_salt)[0]
            turn.append(
                Call(
                    str(n),
                    "test",
                    server,
                    "local",
                    str(user),
                    ts,
                    ts + timedelta(milliseconds=100),
                    tool,
                    clean[0],
                    clean[1],
                    result.get("isError", False),
                    capture_level=3,
                )
            )
        data = profile(turn, tools, cfg)
        own = [p for u, p in history if u == user]

        def read(index, path):
            value = turn[index - 1].args
            for k in path:
                value = value[k]
            return value

        raw = [read(index, path) for index, _, path, *_ in data["params"]]
        choices = {"input_order": raw, "longest": sorted(raw, key=lambda v: -len(str(v)))}
        for name, prior, cohort in [
            ("current", [], []),
            ("client", [], history),
            ("personal", own, []),
            ("unanchored", own, history),
            ("both", own, history),
        ]:
            ctx = summarize(data, prior, cohort, anchor=name != "unanchored")
            choices[name] = [read(int(h["call"].split(".")[1]), h["path"]) for h in ctx["hints"]]
        history.insert(0, (user, data))
        yield server, i, len(turn), choices, ctx


def measure(source, seed=None):
    # Finish all selections before loading any questions.
    selected = list(select(source, seed))
    assert len(selected) == 100
    report = Counter()
    scores = {}
    ceiling = 0
    for server, i, length, variants, ctx in selected:
        base = ROOT / source
        cases = load(
            base / "truth" / (server + ".json") if source == "original100" else base / server / "cases.json"
        )
        question = cases[i]["prompt"].casefold()

        def hit(v, text=question):
            if isinstance(v, bool) or (isinstance(v, str) and len(v.strip()) < 3):
                return False
            return bool(re.search(r"(?<!\w)" + re.escape(str(v).casefold()) + r"(?!\w)", text))

        others = [c["prompt"].casefold() for j, c in enumerate(cases) if j != i]

        def unique(v):
            return hit(v) and not any(hit(v, other) for other in others)

        report["unique_eligible"] += any(map(unique, variants["input_order"]))
        report["calls"] += length
        report["multi"] += length > 1
        report["common_route"] += bool(ctx["client_same_route"])
        report["prior_user_route"] += bool(ctx["user_same_route"])
        ceiling += any(map(hit, variants["input_order"]))
        for baseline in ["input_order", "current"]:
            before = any(map(hit, variants[baseline][:3]))
            after = any(map(hit, variants["both"][:3]))
            report["gains_over_" + baseline] += after and not before
            report["losses_vs_" + baseline] += before and not after
        for method, values in variants.items():
            s = scores.setdefault(method, Counter())
            for n in [1, 3, 8]:
                s[f"top{n}"] += any(map(hit, values[:n]))
                s[f"unique{n}"] += any(map(unique, values[:n]))
            s["distinct_top3"] += len({str(v) for v in values[:3] if hit(v)})
    return dict(report, eligible=ceiling, scores=scores)


if __name__ == "__main__":
    for source in ("original100", "transfer100"):
        print(source, json.dumps(measure(source)))
    totals = Counter()
    for seed in range(20):
        results = [measure(s, seed)["scores"]["both"] for s in ("original100", "transfer100")]
        totals[sum(r["top3"] for r in results), sum(r["unique3"] for r in results)] += 1
    print("shuffled assignment (top3, unique3) counts", sorted(totals.items()))
