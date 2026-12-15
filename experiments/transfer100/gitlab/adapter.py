TOOLS = ["get_project", "list_projects", "list_issues", "get_issue", "list_milestones", "create_issue", "update_issue"]

PROJECTS = [
    dict(id=301, name="Orchard Web", path_with_namespace="orchard/web", visibility="internal", archived=False, default_branch="main"),
    dict(id=302, name="Orchard Sync", path_with_namespace="orchard/sync", visibility="private", archived=False, default_branch="trunk"),
    dict(id=303, name="Orchard Legacy", path_with_namespace="orchard/legacy", visibility="private", archived=True, default_branch="master"),
]
MILESTONES = [
    dict(id=510, project_id=301, iid=1, title="Seed", state="closed", due_date="2026-03-31"),
    dict(id=511, project_id=301, iid=2, title="Bloom", state="active", due_date="2026-05-15"),
    dict(id=512, project_id=301, iid=3, title="Harvest", state="active", due_date="2026-06-30"),
    dict(id=601, project_id=302, iid=1, title="Oriole", state="active", due_date="2026-06-01"),
]

def initial():
    rows = [
        (301,11,"Export drops accents","closed","bug",510,2,"2026-03-30"),
        (301,12,"Export skips hidden rows","opened","export bug",511,3,"2026-05-08"),
        (301,13,"Sort crop names","opened","feature",511,5,"2026-05-11"),
        (301,14,"Reset export dialog","closed","export bug",511,2,"2026-05-04"),
        (301,15,"Add export presets","opened","export feature",512,5,None),
        (302,11,"Retry stalled imports","opened","bug",601,8,"2026-05-25"),
        (302,12,"Merge duplicate tags","opened","bug",601,1,"2026-05-17"),
        (302,13,"Track partial imports","opened","feature",601,2,None),
    ]
    return [dict(project_id=p,iid=i,title=t,state=s,labels=l.split(),milestone_id=m,weight=w,due_date=d,issue_type="issue") for p,i,t,s,l,m,w,d in rows]

def public(x):
    out=x.copy()
    mid=out.pop("milestone_id",None)
    out["milestone"]=next(({"id":m["id"],"title":m["title"]} for m in MILESTONES if m["id"]==mid),None)
    return out

def check(a, fields):
    if set(a)-set(fields.split()):
        raise ValueError("Unsupported parameters")

def handle(name,args,state):
    a=args.copy()
    rows=state.setdefault("issues",initial())
    if name in ("list_projects","list_milestones","list_issues"):
        size=int(a.pop("per_page",20))
        start=(int(a.pop("page",1))-1)*size
        if size<1 or start<0:
            raise ValueError("Invalid page")
        query=a.pop("search","").casefold()
    if name=="list_projects":
        check(a,"archived visibility")
        return [p for p in PROJECTS if query in p["name"].casefold() and all(p[k]==v for k,v in a.items())][start:start+size]
    key=a.pop("project_id",None)
    proj=next((p for p in PROJECTS if key in (str(p["id"]),p["path_with_namespace"])),None)
    if not proj and not (name=="list_issues" and key is None):
        raise ValueError("Project not found")
    pid=proj["id"] if proj else None
    if name=="get_project":
        check(a,"")
        return proj.copy()
    milestones=[m for m in MILESTONES if m["project_id"]==pid]
    if name=="list_milestones":
        check(a,"state title iids")
        ids=a.pop("iids",None)
        return [m for m in milestones if (ids is None or m["iid"] in ids) and query in m["title"].casefold() and all(m[k]==v for k,v in a.items())][start:start+size]
    matches=[x for x in rows if pid is None or x["project_id"]==pid]
    if name=="list_issues":
        check(a,"labels milestone state issue_type")
        tags=set(a.pop("labels",[]))
        milestone=a.pop("milestone",None)
        if a.get("state")=="all":
            a.pop("state")
        hits=[public(x) for x in matches if query in (x["title"]+" "+x.get("description","")).casefold() and tags<=set(x["labels"]) and all(x[k]==v for k,v in a.items())]
        if milestone is not None:
            hits=[x for x in hits if x["milestone"] and x["milestone"]["title"]==milestone]
        return hits[start:start+size]
    if name in ("get_issue","update_issue"):
        iid=int(a.pop("issue_iid"))
        issue=next((x for x in matches if x["iid"]==iid),None)
        if not issue:
            raise ValueError("Issue not found")
        if name=="get_issue":
            check(a,"")
            return public(issue)
    elif name=="create_issue" and a.get("title"):
        iid=max((x["iid"] for x in matches),default=0)+1
        issue=dict(iid=iid, project_id=pid, state="opened", issue_type="issue", labels=[], weight=None, due_date=None, milestone_id=None)
    else:
        raise ValueError("Unsupported request")
    if proj["archived"]:
        raise ValueError("Project is archived")
    if name=="update_issue" and "state_event" in a:
        a["state"]={"close":"closed","reopen":"opened"}[a.pop("state_event")]
    check(a, "title description labels weight issue_type milestone_id assignee_ids" + (" due_date state" if name=="update_issue" else ""))
    if "milestone_id" in a:
        a["milestone_id"]=int(a["milestone_id"])
        if a["milestone_id"] not in [m["id"] for m in milestones]:
            raise ValueError("Milestone not found in this project")
    issue.update(a)
    if name=="create_issue":
        rows.append(issue)
    return public(issue)
