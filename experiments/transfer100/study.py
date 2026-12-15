"""Recompute metrics from the frozen answers, blind predictions and manual marks."""
import csv
import re
import sys
from collections import Counter
from freeze import SERVICES, ROOT, alias, get_calls, read

WRITES = set("""
slack_add_reaction slack_send_message_draft linear_createComment linear_setIssuePriority
API-create-a-comment API-patch-page add_issue_comment issue_write jira_add_comment
jira_transition_issue create_issue update_issue stripe_api_write update-order update-product
""".split())


def changed(calls):
    return any(c["tool"] in WRITES or (c["tool"] == "execute_sql" and
               re.match(r"\s*(UPDATE|INSERT|DELETE)\b", c["arguments"]["query"], re.I))
               for c in calls)


def rows():
    grades, extras = read(ROOT/"grades.json"), read(ROOT/"extras.json")
    assert set(grades) == set(SERVICES)
    for service, title in SERVICES.items():
        folder = ROOT / service
        cases, answers, predictions, traces, mapping, tools = [
            read(folder/(name+".json")) for name in
            ("cases", "answers", "predictions", "traces", "map", "tools")]
        actions = get_calls(folder)
        assert len(cases) == len(grades[service]) == len(mapping) == 10
        assert set(mapping.values()) == set(predictions) == set(traces)
        assert set(actions) == set(answers) == set(mapping)
        for n, case in enumerate(cases, 1):
            i = str(n)
            key, mask = mapping[i], grades[service][n-1]
            view, pred = traces[key], predictions[key]
            calls = view["calls"]
            assert alias(view) == key and view["server"] == service
            assert [[c["tool"], c["arguments"]] for c in calls] == actions[i]
            assert len(case["criteria"]) == 3 and answers[i].strip()
            assert set(pred) == {"requests","unknown"} and isinstance(pred["unknown"], list)
            assert pred["requests"]
            for req in pred["requests"]:
                assert req["boundary"] in {"first","likely","uncertain"}
                assert req["calls"] and all(1 <= j <= len(calls) for j in req["calls"])
            assert re.fullmatch(r"(-|1|2|3|12|13|23|123)!?",mask)
            extra = extras.get(service, {}).get(i, "")
            assert bool(extra) == mask.endswith("!")
            hits = [str(j) in mask for j in (1,2,3)]
            yield dict(service=title,number=n,write=changed(calls),key=key,
                       twins=[int(j) for j,k in mapping.items() if k == key and j != i],
                       prompt=case["prompt"],answer=answers[i],criteria=case["criteria"],
                       recovered=hits,score=sum(hits),extra=extra,clean=all(hits) and not extra,
                       paraphrase=" / ".join(x["prompt"] or "?" for x in pred["requests"]),
                       unknown=pred["unknown"], splits=len(pred["requests"])-1,
                       calls=calls,tools=len(tools))


def summary(group):
    return dict(n=len(group), hits=sum(x['score'] for x in group),
                full=sum(x['score']==3 for x in group), clean=sum(x['clean'] for x in group),
                extras=sum(bool(x['extra']) for x in group), splits=sum(bool(x['splits']) for x in group),
                writes=sum(x['write'] for x in group), unique=len({x['key'] for x in group}),
                calls=sum(len(x['calls']) for x in group),
                errors=sum(c['error'] for x in group for c in x['calls']))


def export(data, path):
    with open(path,'w',encoding='utf-8-sig',newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['Service','Trial','Operation','Original','Reconstructed','Unknown',
                         'Answer','Score / 3','Clean','Added requirement','Trace','Twin','Tool calls',
                         'Criterion 1','Hit 1','Criterion 2','Hit 2','Criterion 3','Hit 3'])
        for r in data:
            writer.writerow([r['service'],r['number'],'write' if r['write'] else 'read',
                             r['prompt'],r['paraphrase'],' | '.join(r['unknown']),r['answer'],
                             r['score'],r['clean'],r['extra'],r['key'],','.join(map(str,r['twins'])),
                             ' > '.join(c['tool'] for c in r['calls']),
                             *[v for pair in zip(r['criteria'],r['recovered']) for v in pair]])


if __name__ == '__main__':
    data = list(rows())
    for title in SERVICES.values():
        print(title,summary([x for x in data if x['service']==title]))
    for write in [False,True]:
        print('write',write,summary([x for x in data if x['write']==write]))
    print('All',summary(data),Counter(x['score'] for x in data))
    if len(sys.argv)>1:
        export(data,sys.argv[1])
