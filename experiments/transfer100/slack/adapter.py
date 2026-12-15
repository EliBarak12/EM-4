from decimal import Decimal

TOOLS = ["slack_search_channels", "slack_read_channel", "slack_read_thread",
         "slack_add_reaction", "slack_get_reactions", "slack_send_message_draft"]

CHANNELS = [
    dict(id="C7A", name="dock-ops", topic="Ferry logistics", is_archived=False),
    dict(id="C7B", name="market-day", topic="Saturday vendors", is_archived=False),
    dict(id="C7C", name="dock-2024", topic="Old rosters", is_archived=True),
    dict(id="C7D", name="quay", topic="Dock repairs", is_archived=False)
]

def messages():
    def post(n, user, text, reactions=None, replies=()):
        return dict(ts=f"{1783152000+n*60}.000001", user=user, text=text,
                    reactions=reactions or {}, replies=list(replies))
    return {
        "C7A": [
            post(10, "Nora", "Ferry signup cutoff is 14:30 UTC.",
                 {"eyes": ["Bo", "Drew", "Kai"], "thumbsup": ["Kai","Ira"]},
                 [post(11,"Drew","I'll own the passenger list."),
                  post(12,"Drew","Confirmed 28 passengers.")]),
            post(6, "Bo", "Updated pier map is on the east noticeboard.",
                 {"white_check_mark": ["Nora", "Kai"], "eyes": ["Drew"]})],
        "C7B": [
            post(30,"Ira","Bring reusable cups for the tasting table."),
            post(23,"Kai","Rain plan: which venue can host us?",replies=[
                post(24,"Bo","Try Bay Hall?"),post(25,"Nora","Bay Hall is booked."),
                post(26,"Kai","Confirmed. We booked Gull Pavilion.")]),
            post(18,"Nora","Booth layout is ready for review.",replies=[
                post(22,"Bo","I'll mark the exits.")])],
        "C7C": [], "C7D": []
    }

def page(rows, args, cap):
    start = int(args.get("cursor") or 0)
    count = args.get("limit", min(cap,100))
    if start < 0 or not 1 <= count <= cap:
        raise ValueError("invalid pagination")
    end = start + count
    return dict(items=rows[start:end], next_cursor=str(end) if end < len(rows) else "")

def reactions(post):
    return [dict(name=k,count=len(v),users=v) for k,v in post["reactions"].items()]

def handle(name, args, state):
    if name not in TOOLS:
        raise ValueError("unknown tool")
    concise = args.get("response_format") == "concise"
    if name == "slack_search_channels":
        terms = [w.strip('"').casefold() for w in args.get("keywords",[])]
        matches = [c for c in CHANNELS if (args.get("include_archived") or not c["is_archived"])
                   and "public_channel" in args.get("channel_types","public_channel").split(",")
                   and all(w in (c["name"]+" "+c["topic"]).casefold() for w in terms)]
        if concise:
            matches = [dict(id=c["id"],name=c["name"]) for c in matches]
        return page(matches,args,20)
    cid = args["channel_id"]
    channels = state.setdefault("channels", messages())
    if cid not in channels:
        raise ValueError("unknown channel")
    roots = channels[cid]
    ts = args.get("message_ts") or args.get("thread_ts")
    target = next((p for p in roots if p["ts"] == ts),None)
    if ts and not target:
        raise ValueError("unknown parent")
    if name == "slack_send_message_draft":
        drafts = state.setdefault("drafts",[])
        draft = dict(id=f"D{len(drafts)+1}",sent=False,**args)
        drafts.append(draft)
        return draft
    if name in ("slack_read_channel","slack_read_thread"):
        rows = []
        for p in roots if not target else [target]+target["replies"]:
            if not Decimal(args.get("oldest","0")) <= Decimal(p["ts"]) <= Decimal(args.get("latest","Infinity")):
                continue
            row = {k:p[k] for k in ("ts","user","text")}
            if not concise:
                row.update(reply_count=len(p["replies"]), reactions=reactions(p))
            rows.append(row)
        return page(rows,args,1000 if target else 100)
    if name == "slack_add_reaction":
        users = target["reactions"].setdefault(args["emoji"],[])
        if "You" not in users:
            users.append("You")
    return dict(ok=True,channel_id=cid,ts=ts,reactions=reactions(target))
