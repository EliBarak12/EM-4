"""Local Linear GraphQL responses for the Atlas team."""
import re
from uuid import NAMESPACE_URL, uuid5

ARGS = []


def config(url):
    return {"LINEAR_API_KEY": "lin_api_local_atlas_fixture"}


def uid(label):
    return str(uuid5(NAMESPACE_URL, "https://linear.app/atlas/" + label))


def timestamp(day):
    return f"2026-05-{day:02}T09:00:00.000Z"


def entity(kind, label, **attrs):
    return dict(__typename=kind, id=uid(kind + "/" + label), createdAt=timestamp(1),
                updatedAt=timestamp(1), **attrs)


TEAM = entity("Team", "ATL", name="Atlas", key="ATL", description="Atlas product team")
ORG = entity("Organization", "atlas", name="Atlas", urlKey="atlas")
STATES = [entity("WorkflowState", name, name=name, type=kind, color=color, position=i,
                 team={"id": TEAM["id"]})
          for i, (name, kind, color) in enumerate([
              ("Todo", "unstarted", "#e2e2e2"),
              ("In Progress", "started", "#f2c94c"),
              ("Done", "completed", "#5e6ad2")])]
USERS = [entity("User", name, name=name, displayName=name, active=True,
                email=name.lower().replace(" ", ".") + "@atlas.example")
         for name in ("Maya Chen", "Ben Patel", "Clara Shaw", "Sam Ortiz")]
PRIORITIES = ["No priority", "Urgent", "High", "Medium", "Low"]


def seed():
    issues = {}
    for number, title, description, status, priority, due, note in [
        (11, "Fix checkout timeout", "Checkout stalls when applying a discount code.",
         1, 2, "2026-05-18", "Reproduced with a discount code on mobile."),
        (12, "Improve search ranking", "Search should rank exact product names first.",
         0, 3, "2026-05-22", "The relevance samples are ready for review."),
        (13, "Correct billing totals", "Billing summaries round tax twice.",
         2, 1, "2026-05-15", "Verified the corrected totals on three invoices."),
    ]:
        key = f"ATL-{number}"
        issue = entity("Issue", key, identifier=key, number=number, title=title,
                       sharedAccess={"isShared": False, "sharedWithUsers": []}, reactions=[],
                       description=description, state=STATES[status], priority=priority,
                       priorityLabel=PRIORITIES[priority], dueDate=due, team=TEAM,
                       assignee=USERS[number-11], sortOrder=number,
                       url="https://linear.app/atlas/issue/" + key)
        issue["createdAt"] = timestamp(number-10)
        issue["updatedAt"] = timestamp(number-5)
        issue["comments"] = [comment(issue, note, USERS[number-11], 1)]
        issues[key] = issue
    return issues


def comment(issue, text, user, n):
    item = entity("Comment", f"{issue['identifier']}/{n}", issueId=issue["id"],
                  issue={"id": issue["id"]}, user=user, body=text, reactions=[])
    item["url"] = issue["url"] + "#comment-" + item["id"]
    item["createdAt"] = item["updatedAt"] = issue["updatedAt"]
    return item


def lookup(rows, value):
    return next((r for r in rows if value in (r["id"], r.get("identifier")) and value), None)


def matches(item, criteria):
    for key, value in criteria.items():
        if key == "or":
            if not any(matches(item, c) for c in value):
                return False
        elif key == "and":
            if not all(matches(item, c) for c in value):
                return False
        elif isinstance(value, dict):
            if not isinstance(item, dict) or not matches(item.get(key), value):
                return False
        elif key == "eq" and item != value:
            return False
        elif key == "in" and item not in value:
            return False
        elif key == "contains" and value.casefold() not in str(item or "").casefold():
            return False
        elif key in ("gt", "gte", "lt", "lte"):
            if item is None:
                return False
            if len(str(item)) == 10:
                value = str(value)[:10]
            if not {"gt": item > value, "gte": item >= value,
                    "lt": item < value, "lte": item <= value}[key]:
                return False
    return True


def connection(rows, variables):
    selected = [x for x in rows if matches(x, variables.get("filter") or {})]
    first = variables.get("first") or 50
    return dict(nodes=selected[:first], pageInfo=dict(hasNextPage=len(selected) > first,
                hasPreviousPage=False, startCursor=None, endCursor=None))


def issue_view(issue):
    return {k: v for k, v in issue.items() if k != "comments"}


def error(message):
    return {"errors": [{"message": message, "extensions": {"code": "BAD_USER_INPUT"}}]}


def handle(method, path, q, body, state):
    if method != "POST" or not path.rstrip("/").endswith("/graphql"):
        return 404, {"message": "Unknown Linear endpoint"}
    root = re.search(r"\b(?:query|mutation)\b[^\{]*\{\s*(\w+)", body.get("query", ""))
    if not root:
        return error("Invalid GraphQL operation")
    field = root[1]
    v = body.get("variables") or {}
    data = v.get("input") or {}
    target = v.get("id") or data.get("issueId")
    if "issues" not in state:
        state["issues"] = seed()
    issues = list(state["issues"].values())
    comments = [c for item in issues for c in item["comments"]]
    collections = {"users": USERS, "teams": [TEAM], "workflowStates": STATES,
                   "issueLabels": [], "projects": [], "comments": comments,
                   "issues": [issue_view(x) for x in issues]}
    if field in collections:
        result = connection(collections[field], v)
    elif field == "viewer":
        result = USERS[-1]
    elif field == "organization":
        result = ORG
    elif field in ("workflowState", "user", "comment"):
        result = lookup(collections[field + "s"], target)
    elif field == "team":
        if target not in (TEAM["id"], "ATL", "Atlas"):
            return error("Team not found")
        result = dict(TEAM, states=connection(STATES, v), members=connection(USERS, v),
                      labels=connection([], v))
    elif field in ("issue", "issueUpdate", "commentCreate"):
        parent = lookup(comments, data.get("parentId"))
        issue = lookup(issues, target or (parent and parent["issueId"]))
        if not issue:
            return error("Issue not found")
        if field == "issue":
            result = dict(issue_view(issue), labels=connection([], v),
                          comments=connection(issue["comments"], v))
        elif field == "issueUpdate":
            p = data.get("priority")
            if set(data) != {"priority"} or type(p) is not int or p not in range(5):
                return error("Expected a priority from 0 to 4")
            issue.update(priority=p, priorityLabel=PRIORITIES[p])
            issue["updatedAt"] = timestamp(14)
            result = {"success": True, "issue": issue_view(issue)}
        else:
            text = data.get("body")
            if not isinstance(text, str) or not text.strip():
                return error("A comment body is required")
            issue["updatedAt"] = timestamp(14)
            item = comment(issue, text, USERS[-1], len(issue["comments"]) + 1)
            if parent:
                item.update(parentId=parent["id"], parent={"id": parent["id"]})
            issue["comments"].insert(0, item)
            result = {"success": True, "comment": item}
    else:
        return error(f"Unsupported field {field}")
    return {"data": {field: result}}
