import re

TOOLS=["jira_get_issue","jira_search","jira_get_transitions",
       "jira_transition_issue","jira_get_worklog","jira_add_comment"]

def initial():
    records=[
        ("CUT-40","Replace placeholder music","Task","Done","High","Ari",2,[30]),
        ("CUT-42","Fix audio drift","Bug","In Progress","High","Mika",14,[45,35]),
        ("CUT-44","Correct subtitle timing","Bug","To Do","Medium","Ari",12,[]),
        ("CUT-47","Render festival trailer","Task","In Progress","High","Rin",18,[60,30,15]),
        ("CUT-50","Check final credits","Task","In Progress","Low","Mika",21,[10]),
        ("CUT-52","Fix export flicker","Bug","Done","High","Rin",6,[15]),
        ("ART-18","Repair poster bleed","Bug","In Progress","High","Ari",8,[20])
    ]
    return {k:dict(project=k.split("-")[0], summary=summary, issuetype=typ, status=status,
                   priority=pri,assignee=owner,duedate=f"2026-05-{day:02d}",comments=[],work=minutes)
            for k,summary,typ,status,pri,owner,day,minutes in records}

def view(key,record,args):
    cols=set(record)-{"comments","work"}
    fields=args.get("fields","*all")
    if fields!="*all":
        requested={f.strip() for f in fields.split(",")}-{"key"}
        if requested-cols:
            raise ValueError("Unsupported fields")
        cols=requested
    out={"key":key,"fields":{c:record[c] for c in sorted(cols)}}
    if "issue_key" in args and record["comments"] and args.get("comment_limit",10):
        out["comments"]=record["comments"][-args.get("comment_limit",10):]
    return out

def search(db,args):
    parts=re.split(r"\s+ORDER\s+BY\s+",args["jql"].strip(),flags=re.I)
    rows=list(db.items())
    if len(parts)>2:
        raise ValueError("Invalid ordering")
    for clause in re.split(r"\s+AND\s+",parts[0],flags=re.I):
        match=re.fullmatch(r"""(project|statusCategory|status|priority|issuetype|summary|assignee|key)\s*(!=|=|~)\s*(?:"([^"]+)"|'([^']+)'|([\w-]+))""",clause,re.I)
        if not match:
            raise ValueError("Unsupported clause")
        col,op,*tokens=match.groups()
        col=col.lower()
        target=next(t.casefold() for t in tokens if t)
        def keep(k,r):
            value=k if col=="key" else r["status"] if col=="statuscategory" else r[col]
            value=value.casefold()
            return target in value if op=="~" else (target==value)==(op=="=")
        rows=[(k,r) for k,r in rows if keep(k,r)]
    if len(parts)==2:
        order=re.fullmatch(r"duedate(?:\s+(ASC|DESC))?",parts[1],re.I)
        if not order:
            raise ValueError("Unsupported ordering")
        rows.sort(key=lambda pair:pair[1]["duedate"],reverse=(order[1] or "asc").lower()=="desc")
    if "projects_filter" in args:
        projects={p.strip() for p in args["projects_filter"].split(",")}
        rows=[(k,r) for k,r in rows if r["project"] in projects]
    start=args.get("start_at",0)
    return {"total":len(rows),"startAt":start,"issues":[view(k,r,args) for k,r in rows[start:start+args.get("limit",10)]]}

def transitions(record):
    next_steps={"To Do":[("21","Start work","In Progress")],
                "In Progress":[("31","Complete","Done"),("11","Return to backlog","To Do")],
                "Done":[("41","Reopen","To Do")]}
    return [dict(id=i,name=n,to={"name":s}) for i,n,s in next_steps[record["status"]]]

def add(record,text):
    if not text.strip():
        raise ValueError("Empty comment")
    item={"id":str(501+len(record["comments"])),"body":text}
    record["comments"].append(item)
    return item

def handle(name,args,state):
    if name not in TOOLS:
        raise ValueError("Unsupported tool")
    if {"expand","properties","include","page_token","visibility","public"} & args.keys():
        raise ValueError("Unsupported option")
    db=state.setdefault("issues",initial())
    if name=="jira_search":
        return search(db,args)
    key=args["issue_key"]
    if key not in db:
        raise ValueError("Unknown issue")
    r=db[key]
    if name=="jira_get_issue":
        return view(key,r,args)
    if name=="jira_get_worklog":
        return {"key":key,"total":len(r["work"]),"worklogs":[{"id":str(i),"timeSpentSeconds":60*m} for i,m in enumerate(r["work"],1)]}
    if name=="jira_get_transitions":
        return {"key":key,"transitions":transitions(r)}
    if name=="jira_add_comment":
        return {"key":key,"comment":add(r,args["body"])}
    if "fields" in args:
        raise ValueError("Transition fields unsupported")
    for t in transitions(r):
        if args["transition_id"]==t["id"]:
            if "comment" in args:
                add(r,args["comment"])
            r["status"]=t["to"]["name"]
            return {"key":key,"status":r["status"],"transition":t["name"]}
    raise ValueError("Unavailable transition")
