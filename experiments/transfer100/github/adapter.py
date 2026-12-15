TOOLS = ["issue_read", "list_issues", "issue_write", "get_label", "add_issue_comment"]
LABELS = {
    "bug": ("d73a4a", "Unexpected behavior"),
    "docs": ("0075ca", "Guides and examples"),
    "triage": ("fbca04", "Needs an initial review"),
    "mobile": ("7057ff", "Phone and tablet layouts"),
    "a11y": ("0e8a16", "Accessibility improvements"),
}

def label(name):
    if name not in LABELS:
        raise ValueError("Unknown label")
    color, description = LABELS[name]
    return dict(name=name, color=color, description=description)

def initial():
    rows = [
        (41, "Legend overlaps map", "Rotate a tablet to landscape.", "open", "bug mobile", "fern", [("jun", "Confirmed in Safari."), ("fern", "A 16 px inset fixes this on iPad.")]),
        (42, "Explain offline maps", "Add a setup walkthrough.", "closed", "docs", "jun", [("jun", "Guide published.")]),
        (43, "Missing keyboard focus ring", "Tab through the layers menu.", "open", "bug a11y", "kai", []),
        (44, "Map tiles flicker", "Zoom rapidly on a phone.", "closed", "bug mobile", "fern", []),
        (45, "Document layer shortcuts", "Expand the reference table.", "open", "docs a11y", "jun", []),
        (46, "Scale bar disappears", "Switch map units twice.", "open", "bug mobile", "", [("kai", "Reproduced on Android 14.")]),
    ]
    data = {}
    for n, title, body, status, tags, owner, notes in rows:
        data[str(n)] = dict(number=n, title=title, body=body, state=status,
            labels=tags.split(), assignees=[owner] if owner else [],
            thread=[dict(id=n*100+i, user=u, body=b) for i,(u,b) in enumerate(notes,1)])
    return data

def present(row):
    return dict({k:v for k,v in row.items() if k != "thread"}, comments=len(row["thread"]))

def handle(name, args, state):
    a = args.copy()
    if (a.pop("owner", ""), a.pop("repo", "")) != ("grove-maps", "viewer"):
        raise ValueError("Repository not found")
    items = state.setdefault("issues", initial())
    if name == "get_label":
        return label(a["name"])
    if name == "list_issues":
        if set(a) - {"state","labels","perPage","fields","direction","orderBy"} or a.get("orderBy","CREATED_AT") not in ("CREATED_AT","COMMENTS"):
            raise ValueError("Unsupported list option")
        hits = [present(x) for x in items.values() if ("state" not in a or a["state"].lower()==x["state"]) and set(a.get("labels",[])) <= set(x["labels"])]
        key = "comments" if a.get("orderBy") == "COMMENTS" else "number"
        hits.sort(key=lambda x: x[key], reverse=a.get("direction","DESC")=="DESC")
        fields=a.get("fields",["number","title","state","labels","assignees","comments"])
        if set(fields)-{"number","title","body","state","labels","assignees","comments"}:
            raise ValueError("Unsupported fields")
        return dict(totalCount=len(hits), issues=[{k:x[k] for k in fields} for x in hits[:int(a.get("perPage",30))]])
    method = a.pop("method", None)
    n = a.pop("issue_number", None)
    create = name == "issue_write" and method == "create"
    if create:
        if n is not None or not a.get("title"):
            raise ValueError("Provide a title and omit issue_number")
        n = max(map(int,items)) + 1
        row = dict(number=n, body="", state="open", labels=[], assignees=[], thread=[])
    else:
        if str(n) not in items:
            raise ValueError("Issue not found")
        row = items[str(n)]
    if name == "issue_read":
        if method == "get":
            return present(row)
        if method in ("get_comments","get_labels"):
            values = row["thread"] if method == "get_comments" else [label(k) for k in row["labels"]]
            size = int(a.get("perPage",30))
            first = (int(a.get("page",1))-1)*size
            return values[first:first+size]
    if name == "issue_write" and method in ("create","update"):
        if not a or set(a) - {"title","body","assignees","labels","state"}:
            raise ValueError("Unsupported issue fields")
        for tag in a.get("labels",[]):
            label(tag)
        row.update(a)
        items[str(n)] = row
        return present(row)
    if name == "add_issue_comment" and set(a)=={"body"}:
        note = dict(id=n*100+len(row["thread"])+1,user="demo-editor",body=a["body"])
        row["thread"].append(note)
        return note
    raise ValueError("Unsupported request")
