from datetime import date, datetime, timedelta, timezone

TOOLS = ["linear_getTeams", "linear_getIssueById", "linear_searchIssues",
         "linear_setIssuePriority", "linear_createComment", "linear_getComments"]
TEAMS = {"MAP":dict(id="t1",name="Cartography",key="MAP"),
         "NAV":dict(id="t2",name="Navigation",key="NAV")}
USERS = {n:dict(id=f"u{i}",name=n) for i,n in enumerate(("Me","Rae","Lev","Mika"))}

def initial_issues():
    data = [
        ("MAP-41","Smooth coastal contours","In Progress","Rae",2,5,6),
        ("MAP-42","Tune offline tile cache","Todo","Lev",3,3,12),
        ("MAP-43","Recolor elevation contours","Done","Rae",4,2,1),
        ("MAP-44","Fix label collisions","In Progress","Mika",3,2,8),
        ("NAV-8","Restore route preview","In Progress","Rae",1,5,9),
        ("NAV-9","Shorten spoken prompts","Todo","Lev",2,3,6),
        ("NAV-10","Round walking distances","Todo","Rae",3,2,9),
        ("NAV-11","Align arrival markers","Todo","Lev",3,5,10)]
    return [dict(id=f"i{i}",identifier=key,title=title,state=dict(name=status),
                 assignee=USERS[user],team=TEAMS[key.split("-")[0]],priority=p,
                 estimate=points,dueDate=f"2026-07-{day:02}")
            for i,(key,title,status,user,p,points,day) in enumerate(data)]

def comment(index, issue, user, body):
    dt = datetime(2026,7,2,10,tzinfo=timezone.utc) + timedelta(hours=index)
    return dict(id=f"c{index}",body=body,issue=dict(id=issue["id"],identifier=issue["identifier"]),
                user=USERS[user],createdAt=dt.isoformat(),updatedAt=dt.isoformat())

def matches(issue,args):
    if args.get("query","").casefold() not in issue["title"].casefold():
        return False
    for key in ("team","assignee","project"):
        if key+"Id" in args and issue.get(key,{}).get("id")!=args[key+"Id"]:
            return False
    if "states" in args and issue["state"]["name"] not in args["states"]:
        return False
    for field, bounds in args.get("dates",{}).items():
        if field!="due":
            raise ValueError("Only due dates available")
        due=date.fromisoformat(issue["dueDate"])
        for operator,value in bounds.items():
            if value is None:
                continue
            bound=date.fromisoformat(value)
            if not {"after":due>=bound,"before":due<bound,"on":due==bound}[operator]:
                return False
    return True

def handle(name,args,state):
    if name not in TOOLS:
        raise ValueError("unknown tool")
    if name=="linear_getTeams":
        return dict(items=list(TEAMS.values()))
    issues=state.setdefault("issues",initial_issues())
    if name=="linear_searchIssues":
        limit=int(args.get("limit",10))
        if limit<1:
            raise ValueError("invalid limit")
        return dict(items=[i for i in issues if matches(i,args)][:limit])
    key=args.get("id") or args.get("issueId")
    issue=next((i for i in issues if key in (i["id"],i["identifier"])),None)
    if not issue:
        raise ValueError("unknown issue or unsupported target")
    if name=="linear_getIssueById":
        return issue
    if name=="linear_setIssuePriority":
        issue["priority"]=args["priority"]
        return dict(success=True,issue={k:issue[k] for k in ("id","identifier","priority","title")})
    comments=state.setdefault("comments",[
        comment(1,issues[0],"Rae","Need a higher resolution shoreline sample."),
        comment(2,issues[0],"Lev","Sample received. Still blocked on design approval for the smoothing radius.")])
    if name=="linear_createComment":
        if set(args)-{"issueId","body"}:
            raise ValueError("only top-level issue comments are supported")
        row=comment(len(comments)+1,issue,"Me",args["body"])
        comments.append(row)
        return row
    rows=[c for c in comments if c["issue"]["id"]==issue["id"]]
    rows.sort(key=lambda c:c[args.get("orderBy","createdAt")],reverse=True)
    start=int(args.get("cursor","0"))
    return dict(items=rows[start:start+args.get("limit",25)])
