"""In-memory GitHub REST responses for the local Atlas repository."""
from datetime import datetime, timedelta, timezone
import re
import shlex
from urllib.parse import quote
from zlib import crc32

REPO = "harbor-labs/atlas"
PATH = "/repos/" + REPO
API = "https://api.github.com"
WEB = "https://github.com"
MISSING = 404, {"message": "Not Found"}
INVALID = 422, {"message": "Validation Failed"}


def config(url):
    # The GitHub server uses a fixed base URL redirected by the runner.
    return {"GITHUB_PERSONAL_ACCESS_TOKEN": "local-only"}


def user(login):
    uid = crc32(login.lower().encode())
    return dict(login=login, id=uid, node_id=f"U_{uid}",
                avatar_url=f"https://avatars.githubusercontent.com/u/{uid}",
                url=f"{API}/users/{login}", html_url=f"{WEB}/{login}", type="User")


def label(name):
    color = {"bug": "d73a4a", "enhancement": "a2eeef", "urgent": "b60205"}
    return dict(name=name, id=crc32(name.encode()), color=color.get(name, "0366d6"),
                url=f"{API}{PATH}/labels/{quote(name, safe='')}")


def issue(n, title, body, labels, assignees, created, author):
    url = f"{API}{PATH}/issues/{n}"
    owners = [user(login) for login in assignees]
    return dict(number=n, id=91000+n, title=title, body=body,
                labels=[label(x) for x in labels], state="open", user=user(author),
                assignees=owners, assignee=owners[0] if owners else None,
                comments=0, created_at=created, updated_at=created, closed_at=None,
                url=url, html_url=f"{WEB}/{REPO}/issues/{n}", comments_url=url+"/comments",
                repository_url=API+PATH, milestone=None, locked=False)


def comment(item, cid, text, login, stamp):
    item["comments"] += 1
    item["updated_at"] = stamp
    return dict(id=cid, body=text, user=user(login), created_at=stamp, updated_at=stamp,
                issue_url=item["url"], url=f"{API}{PATH}/issues/comments/{cid}",
                html_url=item["html_url"]+f"#issuecomment-{cid}")


def seed(state):
    items = {
        11: issue(11, "Checkout times out after applying a coupon",
                  "Apply a valid coupon and submit the order. Checkout hangs until the request times out.",
                  ["bug", "checkout", "urgent"], ["maya"], "2026-02-02T09:20:00Z", "sam"),
        12: issue(12, "Keep search filters when navigating back",
                  "Returning from a product page clears the selected search filters. Restore them from the URL.",
                  ["enhancement", "search"], ["leo"], "2026-02-04T10:00:00Z", "maya"),
        13: issue(13, "Billing invoice shows the wrong tax total",
                  "Downloaded invoices round tax for each item separately, so the invoice total can be off by a cent.",
                  ["bug", "billing"], ["sam"], "2026-02-06T11:30:00Z", "leo"),
    }
    state["issues"] = items
    state["comments"] = {
        11: [comment(items[11], 101, "Reproduced in staging with a percentage coupon.", "maya", "2026-02-03T15:10:00Z"),
             comment(items[11], 102, "The timeout also affects fixed discounts.", "sam", "2026-02-07T11:00:00Z")],
        12: [comment(items[12], 103, "I'll cover browser back and forward navigation.", "leo", "2026-02-05T17:40:00Z")],
        13: [comment(items[13], 104, "Verified the corrected totals on three invoices.", "sam", "2026-02-08T12:00:00Z")],
    }
    items[13].update(state="closed", closed_at="2026-02-08T12:03:00Z", updated_at="2026-02-08T12:03:00Z")


def page(rows, q):
    size = min(100, max(1, int(q.get("per_page", 30))))
    start = (max(1, int(q.get("page", 1)))-1)*size
    return rows[start:start+size]


def search(rows, q):
    return dict(items=page(rows, q), total_count=len(rows), incomplete_results=False)


def match(item, comments, terms):
    selectors = {
        "repo": [REPO], "org": ["harbor-labs"], "user": ["harbor-labs"],
        "type": ["issue"], "is": ["issue", item["state"]], "state": [item["state"]],
        "label": [l["name"].lower() for l in item["labels"]],
        "assignee": [a["login"].lower() for a in item["assignees"]],
        "author": [item["user"]["login"].lower()], "number": [str(item["number"])],
        "no": [k for k in ("assignee", "labels", "milestone") if not item.get(k)]
    }
    fields = next((t[3:].split(",") for t in terms if t.startswith("in:")), ["title", "body", "comments"])
    text = " ".join(str(item[f] or "") for f in fields if f in ("title", "body"))
    if "comments" in fields:
        text += " " + " ".join(c["body"] for c in comments)
    for term in terms:
        key, sep, value = term.lstrip("-").partition(":")
        if sep and key in ("in", "sort"):
            continue
        if sep and key in selectors:
            found = any(v in selectors[key] for v in value.split(","))
        elif key.lstrip("#").isdigit():
            found = key.lstrip("#") == str(item["number"])
        else:
            found = term.lstrip("-") in text.lower()
        if found == term.startswith("-"):
            return False
    return True


def handle(method, path, q, body, state):
    if "issues" not in state:
        seed(state)
    elif "11" in state["issues"]:
        for bucket in ("issues", "comments"):
            state[bucket] = {int(n): row for n, row in state[bucket].items()}
    issues, comments = state["issues"], state["comments"]
    path = path.rstrip("/").lower()
    if method == "GET" and path in ("/search/repositories", PATH):
        latest = max(i["updated_at"] for i in issues.values())
        repo = dict(id=91, node_id="R_91", name="atlas", full_name=REPO,
                    owner={**user("harbor-labs"), "type": "Organization"},
                    private=True, fork=False, default_branch="main", description="Atlas storefront",
                    created_at="2025-01-01T00:00:00Z", updated_at=latest, pushed_at="2026-02-08T11:00:00Z",
                    url=API+PATH, html_url=f"{WEB}/{REPO}", clone_url=f"{WEB}/{REPO}.git",
                    git_url=f"git://github.com/{REPO}.git", ssh_url=f"git@github.com:{REPO}.git")
        if path == PATH:
            return repo
        terms = q.get("q", "").lower().split()
        ok = all(t.startswith("in:") or t.split(":")[-1] in REPO for t in terms)
        return search([repo] if ok else [], q)
    if method == "GET" and path == "/search/users":
        login = q.get("q", "").lower().split(" ")[0]
        return search([user(u) for u in ("maya", "sam", "leo") if login in u], q)
    if method == "GET" and path in (PATH+"/issues", "/search/issues"):
        is_search = path == "/search/issues"
        try:
            terms = shlex.split(q.get("q", "").lower())
        except ValueError:
            return INVALID
        wanted = set(filter(None, q.get("labels", "").lower().split(",")))
        result = [i for n, i in issues.items()
                  if q.get("state", "all" if is_search else "open") in ("all", i["state"])
                  and i["updated_at"] >= q.get("since", "")
                  and wanted.issubset(l["name"].lower() for l in i["labels"])
                  and match(i, comments[n], terms)]
        order = q.get("direction", q.get("order", "desc"))
        field = {"comments": "comments", "updated": "updated_at"}.get(q.get("sort"), "created_at")
        result.sort(key=lambda i: (i[field], i["number"]), reverse=order != "asc")
        return search(result, q) if is_search else page(result, q)
    body = body if isinstance(body, dict) else {}
    stamp = (datetime(2026, 2, 10, 12, tzinfo=timezone.utc) +
             timedelta(seconds=state.get("writes", 0))).strftime("%Y-%m-%dT%H:%M:%SZ")
    if method in ("POST", "PATCH"):
        state["writes"] = state.get("writes", 0) + 1
    if method == "POST" and path == PATH+"/issues":
        if not body.get("title", "").strip():
            return INVALID
        n = max(issues)+1
        issues[n] = issue(n, body["title"], body.get("body"), body.get("labels", []),
                          body.get("assignees", []), stamp, "sam")
        comments[n] = []
        return 201, issues[n]
    route = re.fullmatch(PATH+r"/issues/(\d+)(/comments)?", path)
    if not route or int(route[1]) not in issues:
        return MISSING
    n = int(route[1])
    item = issues[n]
    if method == "GET":
        return page(comments[n], q) if route[2] else item
    if method == "POST" and route[2]:
        if not body.get("body", "").strip():
            return INVALID
        cid = max(c["id"] for group in comments.values() for c in group)+1
        entry = comment(item, cid, body["body"], "sam", stamp)
        comments[n].append(entry)
        return 201, entry
    if method == "PATCH" and not route[2]:
        if "title" in body and not body["title"].strip():
            return INVALID
        for key in ("title", "body", "state"):
            if key in body:
                item[key] = body[key]
        if "state" in body:
            item["closed_at"] = stamp if item["state"] == "closed" else None
        if "labels" in body:
            item["labels"] = [label(x) for x in body["labels"]]
        if "assignees" in body:
            owners = [user(login) for login in body["assignees"]]
            item.update(assignees=owners, assignee=owners[0] if owners else None)
        item["updated_at"] = stamp
        return item
    return MISSING
