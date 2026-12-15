"""Build a blinded packet from SQLite. Only tool metadata, inputs and redacted results."""
from pathlib import Path
import hashlib, json, sqlite3, sys, re
from collections import defaultdict

ROOT=Path(__file__).resolve().parent
SERVICES={"slack":"Slack","linear":"Linear","notion":"Notion","github":"GitHub","supabase":"Supabase",
          "jira":"Jira","aws":"AWS CloudWatch","gitlab":"GitLab","stripe":"Stripe","shopify":"Shopify"}


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def save(path,data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=1)+"\n",encoding="utf8")


def alias(view):
    return hashlib.sha256(json.dumps(view,sort_keys=True).encode()).hexdigest()[:16]


def get_calls(folder):
    batches=sorted(folder.glob("actions[0-9]*.json"),key=lambda p:int(p.stem[7:]))
    actions=defaultdict(list)
    for batch in batches:
        assert re.fullmatch(r'actions[0-9]+',batch.stem)
        for k,v in read(batch).items():
            actions[str(int(k))].extend(v)
    return actions


def collect(folder):
    actions=get_calls(folder)
    mapping,views,tools={}, {},None
    assert len(actions)==10
    for i in range(1,11):
        file=folder/"captures"/f"q{i}.sqlite"
        with sqlite3.connect(file.resolve().as_uri()+"?mode=ro",uri=True) as conn:
            rows=conn.execute("select tools from mcp_tool_catalogs").fetchall()
            assert len(rows)==1
            current=[{k:t[k] for k in ("name","description","inputSchema")} for t in json.loads(rows[0][0])]
            if tools is None:tools=current
            assert current==tools
            data=conn.execute("select gen_ai_tool_name,tool_arguments,tool_result,is_error,truncated,ts_end,server_name from mcp_events where mcp_method_name='tools/call' order by rowid").fetchall()
            calls=[]
            for name,args,res,err,trunc,end,source in data:
                assert not trunc and end and source==folder.name
                calls.append(dict(tool=name,arguments=json.loads(args),result=json.loads(res),error=bool(err)))
            assert calls and [[c["tool"],c["arguments"]] for c in calls]==actions[str(i)],(i,folder.name)
            view={"server":folder.name,"calls":calls}
            key=alias(view)
            assert views.setdefault(key,view)==view
            mapping[str(i)]=key
    return tools,dict(sorted(views.items())),mapping


def package(folder):
    tools,views,mapping=collect(folder)
    cases=read(folder/"cases.json")
    assert len(cases)==10 and len({x["prompt"] for x in cases})==10
    assert all(len(x["criteria"])==3 for x in cases)
    assert set(read(folder/"answers.json"))==set(mapping)
    save(folder/"tools.json",tools)
    save(folder/"traces.json",views)
    save(folder/"map.json",mapping)
    # Reader sees real tool names, descriptions and input parameter names. Large schema internals omitted.
    public=[dict(name=t["name"],description=(t["description"] or "")[:700],
                 arguments=list(t["inputSchema"].get("properties",{})),
                 required=t["inputSchema"].get("required",[])) for t in tools]
    packet={"catalogs":{folder.name:public},"traces":views}
    dest=ROOT/"observer"/folder.name
    dest.mkdir(exist_ok=True,parents=True)
    (dest/"guide.txt").write_text((ROOT/"guide.txt").read_text())
    (dest/"packet.json").write_text(json.dumps(packet,ensure_ascii=False))
    print(folder.name,len(tools),len(views),sum(len(views[k]["calls"]) for k in mapping.values()),
          sum(c["error"] for k in mapping.values() for c in views[k]["calls"]),len(json.dumps(packet)))


if __name__=="__main__":
    for name in sys.argv[1:] or SERVICES:
        if (ROOT/name/"answers.json").exists():
            package(ROOT/name)
