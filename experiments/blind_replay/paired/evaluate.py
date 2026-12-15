"""Paired scores on synthetic conversations. Reviewer sees per-trace randomized X/Y labels."""
import hashlib
import json
from pathlib import Path
import random
import sys
from collections import Counter, defaultdict

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from reconstruct import validate

DATA = HERE / "data"
ARMS = ("original", "evidence")


def read(k, data=DATA):
    return json.loads((data / (k + ".json")).read_text(encoding="utf-8"))


def actions(prefix, data=DATA):
    files = sorted(data.glob(prefix + "[0-9]*.json"), key=lambda p:int(p.stem[len(prefix):]))
    out = defaultdict(list)
    for p in files:
        for key, (_, batch) in read(p.stem, data).items():
            out[key].extend(batch)
    return out


def evaluate(data=DATA):
    def load(k):
        return read(k,data)

    packet, mapping, mask, grades, criteria, support = map(load, (
        "packet", "private_map", "mask", "grades", "criteria", "support"))
    questions, follow, answers, replies = map(load, ("questions","follow","answers","follow_answers"))
    initial, later = actions("actions",data), actions("followactions",data)
    preds = [load(name) for name in ARMS]
    assert set(questions) == set(answers) == set(mapping) == set(grades) == set(support) == set(criteria)
    assert set(replies) == set(follow) <= set(questions)
    assert set(preds[0]) == set(preds[1]) == set(mask) == set(mapping.values()) == set(packet["traces"])
    clusters = defaultdict(lambda: [Counter(), Counter()])
    cases = {}
    for q in sorted(questions,key=lambda s:int(s[1:])):
        key = mapping[q]
        view = packet["traces"][key]
        assert hashlib.sha256(json.dumps(view,sort_keys=True).encode()).hexdigest()[:12] == key
        assert view["server"] == questions[q][0]
        assert all(set(c)=={"tool","arguments","error","result"} for c in view["calls"])
        assert [[c["tool"], c["arguments"]] for c in view["calls"]] == initial[q] + later[q]
        truth = [questions[q][1]] + ([follow[q]] if q in follow else [])
        assert len(truth) == len(criteria[q]) == len(support[q])
        scopes = [list(range(1,len(initial[q])+1))]
        if q in follow:
            scopes.append(list(range(len(initial[q])+1, len(view["calls"])+1)))
        case = {"original": truth, "answers": [answers[q]] + ([replies[q]] if q in follow else []),
                "scopes":scopes,"view":view,"criteria":criteria[q],"support":support[q],"arms":[]}
        for side, guesses in enumerate(preds):
            assert mask[key] in (0,1)
            grade = grades[q]["XY"[side ^ mask[key]]]
            pred = guesses[key]
            validate(view, pred)
            prompts = [r for r in pred["requests"] if r["prompt"]]
            assert len(grade["hits"]) == len(truth)
            totals = Counter(cases=1, calls=len(view["calls"]), turns=len(truth),
                             visible=sum(bool(s) for s in scopes), proposed=len(prompts),
                             extra=len(grade["extra"]), uncertain=sum(g["boundary"]=="uncertain" for g in prompts))
            for i, labels in enumerate(criteria[q]):
                scope = set(scopes[i])
                matched = [r for r in prompts if set(r["calls"]) <= scope]
                hits, sup = grade["hits"][i], support[q][i]
                for lst in (hits, sup):
                    assert sorted(set(lst)) == lst and all(1 <= n <= len(labels) for n in lst)
                assert not hits or (scope and prompts)
                totals.update(details=len(labels), supported=len(sup), recovered=len(hits),
                              grounded=len(set(hits)&set(sup)), complete=int(len(hits)==len(labels)),
                              aligned=int(len(matched)==1),
                              exact=int(any(r["prompt"]==truth[i] for r in prompts)))
            clusters[key][side].update(totals)
            case["arms"].append({"guess":pred,"grade":grade,"totals":dict(totals)})
        cases[q]=case
    return list(clusters.values()),cases


def summarize(clusters, repeats=10000):
    def aggregate(sample):
        return [sum((pair[i] for pair in sample),Counter()) for i in range(2)]
    def delta(rows):
        a,b=rows
        return (100*(b["grounded"]/b["supported"]-a["grounded"]/a["supported"]),
                100*(b["recovered"]/b["details"]-a["recovered"]/a["details"]),
                (b["extra"]-a["extra"])/b["cases"])
    totals=aggregate(clusters)
    rng=random.Random(170)
    draws=[delta(aggregate(rng.choices(clusters,k=len(clusters)))) for _ in range(repeats)]
    metrics={}
    for metric,point,values in zip(("supported_pp","overall_pp","extras_per_case"),delta(totals),zip(*draws)):
        values=sorted(values)
        metrics[metric]=[round(x,3) for x in (point,values[int(.025*repeats)],values[int(.975*repeats)-1])]
    return {"totals":dict(zip(ARMS,totals)),"delta_and_95pct":metrics}


if __name__ == "__main__":
    print(json.dumps(summarize(evaluate()[0]),indent=2))
