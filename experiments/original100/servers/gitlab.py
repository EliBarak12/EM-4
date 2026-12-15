"""In-memory GitLab v4 responses for the local Atlas project."""
from datetime import datetime, timedelta, timezone
import re
from servers import github

PROJECT = "harbor-labs/atlas"
WEB = "https://gitlab.com"
USERS = {1: ("sam", "Sam Cole"), 2: ("maya", "Maya Lin"), 3: ("leo", "Leo Reed")}
MISSING = 404, {"message": "404 Not Found"}


def config(url):
    return {
        "GITLAB_API_URL": url + "/api/v4",
        "GITLAB_PERSONAL_ACCESS_TOKEN": "local-only",
        "GITLAB_DISABLE_VERSION_CHECK": "true",
    }


def user(uid):
    login, name = USERS[int(uid)]
    return dict(id=int(uid), username=login, name=name, avatar_url=None, web_url=f"{WEB}/{login}")


def full_user(uid):
    return dict(**user(uid), state="active", created_at="2025-01-01T00:00:00Z",
                email=USERS[int(uid)][0]+"@example.test", last_sign_in_at="2026-02-10T09:00:00Z",
                confirmed_at="2025-01-01T00:00:00Z", last_activity_on="2026-02-10",
                bio=None, location=None, public_email=None, website_url=None, job_title=None,
                pronouns=None, work_information=None, organization="Harbor Labs")


def new_issue(n, title, stamp):
    return dict(id=91000+n, iid=n, project_id=91, title=title, description=None,
                author=user(1), assignees=[], labels=[], state="opened", milestone=None,
                created_at=stamp, updated_at=stamp, closed_at=None, confidential=False,
                due_date=None, issue_type="issue", web_url=f"{WEB}/{PROJECT}/-/issues/{n}",
                references=dict(short=f"#{n}", relative=f"#{n}", full=f"{PROJECT}#{n}"))


def note(item, nid, body, author, stamp):
    return dict(id=nid, type=None, body=body, author=author, system=False, created_at=stamp,
                updated_at=stamp, noteable_id=item["id"], noteable_type="Issue",
                project_id=91, noteable_iid=item["iid"], resolvable=False)


def discussion(entry):
    return dict(id=f'{entry["id"]:040x}', individual_note=True, notes=[entry])


def seed(state):
    # Reuse only immutable starting values. Subsequent writes are per session.
    base = {}
    github.seed(base)
    accounts = {login: user(uid) for uid, (login, _) in USERS.items()}
    state.update(issues={}, discussions={}, next_note=105, writes=0)
    for n, original in base["issues"].items():
        item = new_issue(n, original["title"], original["created_at"])
        item.update(author=accounts[original["user"]["login"]],
                    assignees=[accounts[a["login"]] for a in original["assignees"]],
                    labels=[l["name"] for l in original["labels"]], description=original["body"],
                    due_date={11: "2026-02-12", 12: "2026-02-19", 13: "2026-02-09"}[n],
                    updated_at=original["updated_at"], closed_at=original["closed_at"],
                    state="opened" if original["state"] == "open" else "closed")
        state["issues"][str(n)] = item
        state["discussions"][str(n)] = [
            discussion(note(item, c["id"], c["body"], accounts[c["user"]["login"]], c["created_at"]))
            for c in base["comments"][n]
        ]


def labels(value):
    if isinstance(value, str):
        value = value.split(",")
    return [x.strip() for x in value if x.strip()]


def matches(i, q):
    if q.get("state", "all") not in ("all", i["state"]):
        return False
    wanted = labels(q.get("labels[]", q.get("labels", "")))
    if wanted == ["Any"]:
        if not i["labels"]:
            return False
    elif wanted == ["None"]:
        if i["labels"]:
            return False
    elif not set(wanted).issubset(i["labels"]):
        return False
    if q.get("search", "").lower() not in (i["title"] + " " + (i["description"] or "")).lower():
        return False
    if q.get("scope") == "created_by_me" and i["author"]["id"] != 1:
        return False
    if q.get("author_id", str(i["author"]["id"])) != str(i["author"]["id"]):
        return False
    if q.get("author_username", i["author"]["username"]) != i["author"]["username"]:
        return False
    assignee = "1" if q.get("scope") == "assigned_to_me" else q.get("assignee_id")
    if assignee == "None" and i["assignees"]:
        return False
    if assignee == "Any" and not i["assignees"]:
        return False
    if assignee not in (None, "None", "Any") and not any(str(a["id"]) == assignee for a in i["assignees"]):
        return False
    username = q.get("assignee_username[]", q.get("assignee_username"))
    if username and not any(a["username"] == username for a in i["assignees"]):
        return False
    for field in ("updated", "created"):
        stamp = i[field + "_at"]
        if stamp < q.get(field + "_after", "") or stamp > q.get(field + "_before", "Z"):
            return False
    if q.get("due_date") == "0" and i["due_date"]:
        return False
    if q.get("due_date") == "any" and not i["due_date"]:
        return False
    return (q.get("confidential", str(i["confidential"]).lower()) == str(i["confidential"]).lower()
            and q.get("issue_type", i["issue_type"]) == i["issue_type"])


def handle(method, path, q, body, state):
    if "issues" not in state:
        seed(state)
    issues = state["issues"]
    path = path.removeprefix("/api/v4").rstrip("/")
    if method == "GET":
        if path == "/user":
            return full_user(1)
        if path == "/users":
            return [full_user(uid) for uid, (login, _) in USERS.items() if q.get("username", login) == login]
        if path.startswith("/users/") and path[7:] in ("1", "2", "3"):
            return full_user(int(path[7:]))
        if path in ("/projects", "/projects/91", "/projects/"+PROJECT):
            project = dict(id=91, name="Atlas", path="atlas", path_with_namespace=PROJECT,
                           web_url=f"{WEB}/{PROJECT}", description="Atlas storefront",
                           visibility="private", default_branch="main", issues_enabled=True,
                           open_issues_count=sum(i["state"] == "opened" for i in issues.values()),
                           namespace=dict(id=9, name="Harbor Labs", path="harbor-labs", kind="group",
                                          full_path="harbor-labs", web_url=WEB+"/harbor-labs"))
            if path == "/projects":
                return github.page([project] if q.get("search", "").lower() in PROJECT else [], q)
            return project
    path = re.sub(r"^/projects/(?:91|harbor-labs/atlas)(?=/)", "", path)
    if method == "GET" and path in ("/members", "/members/all"):
        return github.page([dict(**full_user(uid), access_level=30) for uid, (login, name) in USERS.items()
                            if q.get("query", "").lower() in (login+" "+name).lower()], q)
    if method == "GET" and path == "/labels":
        names = sorted({l for i in issues.values() for l in i["labels"]})
        return github.page([dict(id=github.label(l)["id"], name=l, color="#"+github.label(l)["color"],
                                 text_color="#ffffff", description=None, description_html=None)
                            for l in names if q.get("search", "").lower() in l.lower()], q)
    if method == "GET" and path == "/issues":
        rows = [i for i in issues.values() if matches(i, q)]
        rows.sort(key=lambda i: (i["created_at"], i["iid"]), reverse=True)
        return github.page(rows, q)
    route = re.fullmatch(r"/issues/(\d+)(?:/(discussions|notes)(?:/([^/]+)/notes)?)?", path)
    if not route and not (method == "POST" and path == "/issues"):
        return MISSING
    if route:
        key, section, thread = route.groups()
        if key not in issues:
            return MISSING
        item = issues[key]
        threads = state["discussions"][key]
        if method == "GET":
            if section == "discussions":
                return github.page(threads, q)
            if section == "notes":
                return github.page([n for d in threads for n in d["notes"]][::-1], q)
            return item
    stamp = (datetime(2026, 2, 10, 12, tzinfo=timezone.utc) +
             timedelta(seconds=state["writes"])).strftime("%Y-%m-%dT%H:%M:%SZ")
    if route and method == "POST" and (section == "notes" or thread):
        if not body.get("body", "").strip():
            return 400, {"message": "body is missing"}
        entry = note(item, state["next_note"], body["body"], user(1), body.get("created_at", stamp))
        if thread:
            d = next((d for d in threads if d["id"] == thread), None)
            if not d:
                return MISSING
            d["individual_note"] = False
            entry["type"] = "DiscussionNote"
            d["notes"].append(entry)
        else:
            threads.append(discussion(entry))
        state["next_note"] += 1
        state["writes"] += 1
        item["updated_at"] = stamp
        return 201, entry
    if not route or (method == "PUT" and not section):
        if not body.get("title", "existing" if route else "").strip():
            return 400, {"message": {"title": ["can't be blank"]}}
        if not route:
            n = max(map(int, issues))+1
            key = str(n)
            item = new_issue(n, body["title"], stamp)
        if "assignee_ids" in body:
            try:
                item["assignees"] = [user(uid) for uid in body["assignee_ids"] if str(uid) != "0"]
            except (KeyError, ValueError):
                return 400, {"message": "Assignee does not exist"}
        if "labels" in body:
            item["labels"] = labels(body["labels"])
        if body.get("state_event") == "close":
            item.update(state="closed", closed_at=stamp)
        elif body.get("state_event") == "reopen":
            item.update(state="opened", closed_at=None)
        for field in ("title", "description", "due_date", "issue_type", "weight", "confidential", "discussion_locked"):
            if field in body:
                item[field] = body[field]
        item["updated_at"] = stamp
        state["writes"] += 1
        if not route:
            issues[key] = item
            state["discussions"][key] = []
            return 201, item
        return item
    return MISSING
