"""Check the blind packet against the executed batches and aggregate manual labels."""
import hashlib
import json
from pathlib import Path
from reconstruct import validate

ROOT = Path(__file__).parent / "fixtures"


def load(name):
    return json.loads((ROOT / (name + ".json")).read_text())


def score():
    packet, alias, predictions = map(load, ["packet", "private_map", "predictions"])
    questions, follow, criteria, grades = map(load, ["questions", "follow", "criteria", "grades"])
    assert set(questions) == set(alias) == set(criteria) == set(grades) == set(load("answers"))
    assert set(follow) == set(load("follow_answers")) <= set(questions)
    assert set(packet) == {"catalogs", "traces"}
    assert set(predictions) == set(packet["traces"]) == set(alias.values())
    batches = [load("actions" + str(i)) for i in range(1, 6)]
    totals = dict(conversations=len(alias), calls=0, turns=0, visible=0, aligned=0, extra=0,
                  exact=0, covered=0, matched=0, criteria=0, visible_criteria=0, errors=0)
    views = [set(), set(), set()]
    detail = {}
    for case, key in alias.items():
        trace = packet["traces"][key]
        assert set(trace) == {"server", "calls"} and trace["server"] == questions[case][0]
        assert key == hashlib.sha256(json.dumps(trace, sort_keys=True).encode()).hexdigest()[:12]
        calls = trace["calls"]
        assert all(set(c) == {"tool", "arguments", "result", "error"} for c in calls)
        assert all(c["tool"] in {t["name"] for t in packet["catalogs"][trace["server"]]} for c in calls)
        for dest, fields in zip(views, (("tool","error"),("tool","error","arguments"),
                                        ("tool","error","arguments","result"))):
            dest.add(json.dumps([trace["server"],[[c[f] for f in fields] for c in calls]], sort_keys=True))
        truth = [questions[case][1]] + ([follow[case]] if case in follow else [])
        groups = [sum((b[case][1] for b in batches[:4] if case in b), [])]
        if case in follow:
            groups.append(batches[-1].get(case, [None, []])[1])
        assert len(groups) == len(truth) == len(grades[case]) == len(criteria[case])
        assert sum(groups, []) == [[c["tool"], c["arguments"]] for c in calls]
        totals["calls"] += len(calls)
        totals["errors"] += sum(c["error"] for c in calls)
        validate(trace, predictions[key])
        guesses = predictions[key]["requests"]
        used = set()
        start = 1
        detail[case] = []
        for idx, group in enumerate(groups):
            scope = set(range(start, start + len(group)))
            start += len(group)
            matches = [i for i, g in enumerate(guesses) if g["prompt"] and set(g["calls"]) <= scope]
            assert len(matches) <= 1, "regrade after splitting a turn"
            g = guesses[matches[0]] if matches else None
            used.update(matches)
            labels, hits = criteria[case][idx], grades[case][idx]
            assert sorted(set(hits)) == hits and all(1 <= h <= len(labels) for h in hits)
            assert g or not hits
            totals["turns"] += 1
            totals["aligned"] += int(bool(g))
            totals["visible"] += int(bool(group))
            totals["exact"] += int(bool(g) and g["prompt"] == truth[idx])
            totals["criteria"] += len(labels)
            totals["visible_criteria"] += len(labels) if group else 0
            totals["matched"] += len(hits)
            totals["covered"] += int(len(hits) == len(labels))
            detail[case].append({"original": truth[idx], "prediction": g, "scope": sorted(scope),
                                 "criteria": labels, "hits": hits})
        totals["extra"] += len(guesses) - len(used)
    totals["distinct_views"] = [len(s) for s in views]
    return totals, detail


if __name__ == "__main__":
    print(json.dumps(score()[0], indent=2))
