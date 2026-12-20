"""Categories describe observed operations. They do not assert a user's goal."""

import re

GROUPS = {
    "Delete": {"delete", "remove", "drop", "trash", "archive"},
    "Communicate": {"send", "reply", "comment", "post", "share"},
    "Create": {"create", "open", "insert", "add", "upload", "write"},
    "Update": {"update", "edit", "rename", "move", "set", "patch", "merge", "replace"},
    "Search": {"search", "find", "query", "lookup", "filter", "grep"},
    "Read": {"get", "read", "fetch", "list", "show", "describe", "view", "info"},
}


def activity(calls):
    names = [c.tool for c in calls]
    words = set(re.split("[^a-z]+", re.sub("([a-z])([A-Z])", r"\1_\2", " ".join(names)).lower()))
    category = next((label for label, tokens in GROUPS.items() if tokens & words), "Other")
    if category=="Other":
        category=next((c.domain for c in calls if getattr(c,"domain",None)),category)
    return dict(category=category, tool_names=names)
