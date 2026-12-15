"""Post-hoc default-level reader. Uses the same reference requirements and a new packet."""
from results import Counter, DATA, evaluate
import json
import hashlib
from reconstruct import validate


def low_score(cases):
    def load(name):
        return json.loads((DATA/f"low_{name}.json").read_text())
    packet,mapping,guesses,grades=map(load,("packet","map","predictions","grades"))
    assert set(cases)==set(mapping)==set(grades)
    assert set(packet["traces"])==set(guesses)==set(mapping.values())
    total=Counter()
    rows={}
    for q,case in cases.items():
        view=packet["traces"][mapping[q]]
        assert mapping[q]==hashlib.sha256(json.dumps(view,sort_keys=True).encode()).hexdigest()[:12]
        assert view["server"]==case["view"]["server"]
        for c,old in zip(view["calls"],case["view"]["calls"],strict=True):
            assert set(c)=={"arguments","tool","error"}
            assert c["tool"]==old["tool"] and c["error"]==old["error"]
        pred=guesses[mapping[q]]
        validate(view,pred)
        grade=grades[q]
        row=Counter(extra=len(grade["extra"]))
        for labels,scope,hits in zip(case["criteria"],case["scopes"],grade["hits"],strict=True):
            assert sorted(set(hits))==hits and all(1<=i<=len(labels) for i in hits)
            assert scope or not hits
            row.update(turns=1,details=len(labels),recovered=len(hits),visible=int(bool(scope)),
                       complete=int(len(labels)==len(hits)),
                       aligned=int(sum(1 for p in pred["requests"] if p["prompt"] and set(p["calls"])<=set(scope))==1))
        total.update(row)
        rows[q]={"guess":pred,"grade":grade,"totals":row,"view":view}
    return total,rows


if __name__=="__main__":
    print(low_score(evaluate(DATA)[1])[0])
