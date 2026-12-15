import json

TOOLS = ["API-post-search", "API-retrieve-a-page", "API-retrieve-page-markdown",
         "API-retrieve-a-comment", "API-create-a-comment", "API-patch-page"]

def initial():
    records = [
        ("Willow Workshop", "11", "🎨",
         "Room: Loft. Capacity: 32 seats. Public start: 10:00. Volunteers arrive at 09:15 via the courtyard entrance. Rain plan: move the welcome table into the lobby.",
         ["Masks and paint are packed.", "We still need six brushes and a roll of masking tape."]),
        ("Juniper Workshop", "13", "🪴",
         "Room: Garden Studio. Capacity: 24 seats. Public start: 09:30. Volunteers arrive at 09:00 via the main gate. Rain plan: use the greenhouse.",
         ["The plant labels are sorted.", "Do we need a second watering can?", "Yes, please bring one."]),
        ("Cedar Workshop", "04", "🌲",
         "Room: North Hall. Capacity: 40 seats. Public start: 11:00. Volunteers arrive at 10:00 via the east door.",
         []),
        ("Willow Fundraiser", "15", "🎟️",
         "Room: Main Hall. Capacity: 80 seats. Public start: 09:00. Rain plan: cancel the garden tour.", [])
    ]
    return {f"7f8c7e2b-a487-421b-8924-{n:012d}": dict(title=title, icon={"emoji":icon},
             last_edited_time=f"2026-04-{day}T12:00:00Z", markdown=body, comments=comments)
            for n,(title,day,icon,body,comments) in enumerate(records,1)}

def page(pid, record):
    return {"id":pid, "object":"page", "title":record["title"],
            "icon":record["icon"], "last_edited_time":record["last_edited_time"]}

def listing(rows,args):
    try:
        start = int(args.get("start_cursor","0"))
    except (ValueError,TypeError):
        raise ValueError("Invalid cursor")
    size = args.get("page_size",100)
    if not 1 <= size <= 100 or start < 0:
        raise ValueError("Invalid page range")
    end = start+size
    more = end < len(rows)
    return {"object":"list","results":rows[start:end],"has_more":more,
            "next_cursor":str(end) if more else None}

def comment(pid,index,content):
    return {"object":"comment","id":pid+"-"+str(index),
            "parent":{"page_id":pid},"rich_text":[{"plain_text":content}]}

def obj(v):
    if isinstance(v,str):
        v=json.loads(v)
    if not isinstance(v,dict):
        raise ValueError("Expected an object")
    return v

def handle(name,args,state):
    if name not in TOOLS:
        raise ValueError("Unsupported tool")
    pages=state.setdefault("pages",initial())
    if name=="API-post-search":
        q=args.get("query","").casefold()
        kind=obj(args.get("filter",{})).get("value","page")
        direction=obj(args.get("sort",{})).get("direction","descending")
        rows=[page(pid,p) for pid,p in pages.items() if kind=="page" and q in p["title"].casefold()]
        rows.sort(key=lambda p:p["last_edited_time"],reverse=direction=="descending")
        return listing(rows,args)
    pid=args.get("page_id") or args.get("block_id") or obj(args.get("parent",{})).get("page_id")
    if pid not in pages:
        raise ValueError("Page not found")
    p=pages[pid]
    if name=="API-retrieve-a-page":
        if "filter_properties" in args:
            raise ValueError("No database properties")
        return page(pid,p)
    if name=="API-retrieve-page-markdown":
        return {"object":"page_markdown","id":pid,"markdown":"# "+p["title"]+"\n"+p["markdown"],"truncated":False}
    if name=="API-retrieve-a-comment":
        return listing([comment(pid,i,t) for i,t in enumerate(p["comments"],1)],args)
    if name=="API-create-a-comment":
        try:
            body="".join(r if isinstance(r,str) else r["text"]["content"] for r in args["rich_text"])
        except (TypeError,KeyError):
            raise ValueError("Use plain text")
        if not body.strip():
            raise ValueError("Empty comment")
        p["comments"].append(body)
        return comment(pid,len(p["comments"]),body)
    if set(args)!={"page_id","icon"} or not obj(args["icon"]).get("emoji"):
        raise ValueError("Only emoji updates supported")
    p["icon"]=obj(args["icon"])
    p["last_edited_time"]="2026-04-16T14:00:00Z"
    return page(pid,p)
