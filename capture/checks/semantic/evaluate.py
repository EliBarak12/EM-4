"""Blind and compare 3 prompts on the fixed synthetic transfer100 sample."""

import itertools
import json
import random
import statistics
import sys
from collections import Counter
from pathlib import Path

from prepare import METHODS, ROOT, load

sys.path.insert(0, str(ROOT))
from study import changed

GRADERS = ("one", "two")
GUIDE = """Each line is [id, original request, three criteria, three independent proposed requests].
For each proposal credit only the fully recovered criteria, accepting semantic equivalents and translations. A generic lookup does not recover a requested field, calculation, comparison, or decision. When an exact text is required it must be preserved. An opaque ID alone cannot establish the requested named entity. Add ! when the proposal attributes an unsupported substantive requirement to the user. Necessary intermediate actions, restatements and missing constraints are not extras. Never transfer details across proposals. An empty answer gets no marks. Output one JSON object keyed by id to a list of 3 grade strings in supplied order, each string containing the 1-based matched criterion numbers in ascending order or '-' for none and then optional '!'. Example ["13","-","123!"]."""


def samples():
    for p in sorted(ROOT.glob("*/traces.json")):
        service = p.parent.name
        traces = load(p)
        mapping = load(p.parent / "map.json")
        for i, case in enumerate(load(p.parent / "cases.json"), 1):
            key = mapping[str(i)]
            yield dict(
                id=f"{service}{i}",
                server=service,
                trace=key,
                write=bool(changed(traces[key]["calls"])),
                **case,
            )


def blind(folder, grader):
    rng = random.Random(301 if grader == "one" else 902)
    predictions = {m: load(folder / (m + ".json")) for m in METHODS}
    cases = list(samples())
    expected = {s["trace"] for s in cases}
    for name, pred in predictions.items():
        assert set(pred) == expected, (name, expected - set(pred), set(pred) - expected)
        for key, (status, goal) in pred.items():
            assert status in ("unknown", "likely", "partial") and isinstance(goal, str)
            assert bool(goal.strip()) == (status != "unknown"), (name, key)
    rng.shuffle(cases)
    for i, case in enumerate(cases, 1):
        order = list(METHODS)
        rng.shuffle(order)
        labels = [predictions[m][case["trace"]] for m in order]
        yield str(i), case, dict(zip(order, labels, strict=True))


def packets(folder):
    for g in GRADERS:
        with (folder / f"{g}.txt").open("w") as f:
            print(GUIDE, file=f)
            for i, r, p in blind(folder, g):
                print(
                    json.dumps(
                        [i, r["prompt"], r["criteria"], [v[1] for v in p.values()]],
                        ensure_ascii=False,
                    ),
                    file=f,
                )


def score(folder):
    data = {}
    for g in GRADERS:
        grades = load(folder / (g + ".json"))
        assert set(grades) == set(map(str, range(1, 101)))
        for i, r, p in blind(folder, g):
            row = data.setdefault(r["id"], dict(**r, methods={}))
            for (m, (status, goal)), code in zip(p.items(), grades[i], strict=True):
                assert code.removesuffix("!") in (
                    "-",
                    "1",
                    "2",
                    "3",
                    "12",
                    "13",
                    "23",
                    "123",
                ), (g, i, code)
                assert status != "unknown" or code == "-"
                item = row["methods"].setdefault(
                    m, {"status": status, "goal": goal, "grades": []}
                )
                item["grades"].append(code)
    return sorted(data.values(), key=lambda r: r["id"])


def stats(rows, m):
    c = Counter()
    for r in rows:
        item = r["methods"][m]
        c[item["status"]] += 1
        for g in item["grades"]:
            c["clean"] += 0.5 * (g == "123")
            c["extra"] += 0.5 * g.endswith("!")
            c["criteria"] += 0.5 * sum(d.isdigit() for d in g)
            c["clean_likely"] += 0.5 * (item["status"] == "likely" and g == "123")
    return dict(c)


def compare(rows):
    result = {}
    services = sorted({r["server"] for r in rows})
    groups = {s: [r for r in rows if r["server"] == s] for s in services}
    for m in METHODS:
        result[m] = {
            k: stats(rs, m)
            for k, rs in {
                "all": rows,
                "read": [r for r in rows if not r["write"]],
                "write": [r for r in rows if r["write"]],
                **groups,
            }.items()
        }
        result[m]["judges"] = [
            sum(r["methods"][m]["grades"][i] == "123" for r in rows) for i in [0, 1]
        ]
    intervals = {}
    for a, b in itertools.combinations(METHODS, 2):
        delta = [result[a][s]["clean"] - result[b][s]["clean"] for s in services]
        rng = random.Random(317)
        sims = [sum(rng.choices(delta, k=len(delta))) for _ in range(10000)]
        q = statistics.quantiles(sims, n=40, method="inclusive")
        intervals[a + "-" + b] = [sum(delta), q[0], q[-1]]
    result["clean_differences"] = intervals
    return result


if __name__ == "__main__":
    folder = Path(sys.argv[2])
    if sys.argv[1] == "packets":
        packets(folder)
    else:
        print(json.dumps(compare(score(folder)), indent=2))
