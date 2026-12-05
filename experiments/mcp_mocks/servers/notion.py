"""Mock of the Notion MCP server (subset): same tool names (notion-*) and main parameters, fake team workspace."""

from __future__ import annotations

import copy
from typing import Any

from mcp.server.mcpserver import Context, MCPServer

PAGES: dict[str, dict[str, Any]] = {
    "pg-roadmap": {"title": "Q1 2027 Roadmap", "parent": "pg-product", "last_edited_by": "Dana Kaplan",
                   "content": "## Themes\n- Billing v2\n- Self-serve onboarding\n- EU data residency\n## Milestones\n- Jan 20: billing beta\n- Mar 1: onboarding GA"},
    "pg-okr": {"title": "OKRs 2027", "parent": "pg-product", "last_edited_by": "Lior Ben",
               "content": "O1: Grow self-serve revenue\n- KR1: 400 paying teams (was 500 before last edit)\n- KR2: churn < 2%"},
    "pg-launch-sync": {"title": "Launch sync - 2026-11-30", "parent": "pg-meetings", "last_edited_by": "Shir Amar",
                       "content": "Attendees: Dana, Dan, Shir\nDecisions: launch date moved to Jan 20.\nAction items:\n- [ ] Dan: finish billing migration by Dec 12\n- [ ] Shir: draft launch email\n- [x] Dana: brief sales"},
    "pg-weekly": {"title": "Weekly team sync - 2026-12-02", "parent": "pg-meetings", "last_edited_by": "Dana Kaplan",
                  "content": "Updates only. No action items."},
    "pg-retro-tpl": {"title": "Retro template", "parent": "pg-templates", "last_edited_by": "Dana Kaplan",
                     "content": "## What went well\n## What didn't\n## Action items"},
    "pg-product": {"title": "Product", "parent": "workspace", "last_edited_by": "Dana Kaplan", "content": "Product team home"},
    "pg-meetings": {"title": "Meeting notes", "parent": "workspace", "last_edited_by": "Dana Kaplan", "content": ""},
    "pg-templates": {"title": "Templates", "parent": "workspace", "last_edited_by": "Dana Kaplan", "content": ""},
}
TASKS = {  # data source "ds-tasks"
    "row-1": {"Name": "Billing migration", "Status": "In progress", "Owner": "Dan Levi", "Due": "2026-12-12"},
    "row-2": {"Name": "Onboarding emails", "Status": "Not started", "Owner": "Shir Amar", "Due": "2026-12-20"},
    "row-3": {"Name": "Pricing page", "Status": "Done", "Owner": "Dana Kaplan", "Due": "2026-11-28"},
    "row-4": {"Name": "EU data residency spike", "Status": "In progress", "Owner": "Lior Ben", "Due": "2027-01-10"},
}
USERS = [{"id": "u-dana", "name": "Dana Kaplan", "email": "dana@acme.example"}, {"id": "u-dan", "name": "Dan Levi", "email": "dan@acme.example"},
         {"id": "u-lior", "name": "Lior Ben", "email": "lior@acme.example"}, {"id": "u-shir", "name": "Shir Amar", "email": "shir@acme.example"}]
EVENTS = [{"id": "ev-1", "title": "Weekly team sync", "start": "2026-12-09T10:00", "end": "2026-12-09T10:30", "attendees": ["dana@acme.example"]},
          {"id": "ev-2", "title": "Billing review", "start": "2026-12-08T14:00", "end": "2026-12-08T15:00", "attendees": ["dan@acme.example"]}]
_WS: dict[str, dict] = {}


def _ws(ctx: Context) -> dict:
    key = dict(ctx.headers or {}).get("authorization", "anon")
    return _WS.setdefault(key, {"pages": copy.deepcopy(PAGES), "tasks": copy.deepcopy(TASKS), "events": copy.deepcopy(EVENTS),
                                "comments": {}, "n": 0})


def _nid(w: dict, p: str) -> str:
    w["n"] += 1
    return f"{p}-new{w['n']}"


def build() -> MCPServer:
    s = MCPServer("notion")

    @s.tool(name="notion-search")
    def search(ctx: Context, query: str, query_type: str = "internal", filters: dict | None = None) -> dict:
        """Search the Notion workspace (pages, databases) by keywords. Returns ids, titles and snippets; use notion-fetch to read."""
        w = _ws(ctx)
        words = [x for x in query.lower().split() if len(x) > 2]
        res = [{"id": pid, "title": p["title"], "type": "page", "snippet": p["content"][:80]} for pid, p in w["pages"].items()
               if any(x in (p["title"] + " " + p["content"]).lower() for x in words)]
        if any(x in ("task", "tasks", "billing", "onboarding", "pricing") for x in words):
            res.append({"id": "ds-tasks", "title": "Tasks", "type": "database", "snippet": "Team task tracker"})
        return {"results": res}

    @s.tool(name="notion-fetch")
    def fetch(ctx: Context, id: str) -> dict:
        """Fetch a page or database by id or URL: content, properties, last editor. For a database, returns its schema."""
        w = _ws(ctx)
        pid = id.rstrip("/").split("/")[-1]
        if pid == "ds-tasks":
            return {"id": "ds-tasks", "type": "database", "title": "Tasks", "data_source_url": "collection://ds-tasks",
                    "schema": {"Name": "title", "Status": ["Not started", "In progress", "Done"], "Owner": "person", "Due": "date"}}
        if pid in w["tasks"]:
            return {"id": pid, "type": "page", "parent": "ds-tasks", "properties": w["tasks"][pid]}
        p = w["pages"].get(pid)
        if not p:
            raise ValueError(f"Could not find page or database with id {id}")
        return {"id": pid, "type": "page", "title": p["title"], "parent": p["parent"], "last_edited_by": p["last_edited_by"], "content": p["content"]}

    @s.tool(name="notion-create-pages")
    def create_pages(ctx: Context, pages: list[dict], parent: dict | None = None) -> dict:
        """Create one or more pages (title + markdown content, or properties for a database row) under a parent."""
        w = _ws(ctx)
        made = []
        for pg in pages:
            title = pg.get("title") or (pg.get("properties") or {}).get("title") or (pg.get("properties") or {}).get("Name") or "Untitled"
            if parent and "ds-tasks" in str(parent):
                rid = _nid(w, "row")
                w["tasks"][rid] = {"Name": title, "Status": "Not started", **{k: v for k, v in (pg.get("properties") or {}).items() if k != "Name"}}
                made.append({"id": rid, "url": f"https://notion.example/{rid}"})
            else:
                pid = _nid(w, "pg")
                w["pages"][pid] = {"title": title, "parent": (parent or {}).get("page_id", "workspace"), "last_edited_by": "you",
                                   "content": pg.get("content", "")}
                made.append({"id": pid, "url": f"https://notion.example/{pid}"})
        return {"pages": made}

    @s.tool(name="notion-update-page")
    def update_page(ctx: Context, page_id: str, command: str, properties: dict | None = None, new_str: str | None = None,
                    old_str: str | None = None) -> dict:
        """Update a page: command 'update_properties' (properties), 'replace_content' (new_str),
        'insert_content_after' / 'replace_content_range' (old_str -> new_str)."""
        w = _ws(ctx)
        if page_id in w["tasks"]:
            if command != "update_properties" or not properties:
                raise ValueError("Database rows support command update_properties with properties")
            bad = {k: v for k, v in properties.items() if k == "Status" and v not in ("Not started", "In progress", "Done")}
            if bad:
                raise ValueError(f"Invalid select option {bad}; options: Not started, In progress, Done")
            unknown = [k for k in properties if k not in ("Name", "Status", "Owner", "Due")]
            if unknown:
                raise ValueError(f"Property {unknown} does not exist on this database")
            w["tasks"][page_id].update(properties)
            return {"id": page_id, "properties": w["tasks"][page_id]}
        p = w["pages"].get(page_id)
        if not p:
            raise ValueError(f"Could not find page {page_id}")
        if command == "replace_content":
            p["content"] = new_str or ""
        elif command in ("insert_content_after", "replace_content_range"):
            if old_str and old_str not in p["content"]:
                raise ValueError("old_str not found in page")
            p["content"] = p["content"].replace(old_str, (old_str + new_str) if command == "insert_content_after" else new_str) if old_str else p["content"] + (new_str or "")
        elif command == "update_properties" and properties and "title" in properties:
            p["title"] = properties["title"]
        else:
            raise ValueError(f"Unsupported command {command}")
        return {"id": page_id, "ok": True}

    @s.tool(name="notion-query-data-sources")
    def query_ds(ctx: Context, data_source_url: str, filter: dict | None = None, sorts: list[dict] | None = None) -> dict:
        """Query a database's data source; filter by property equality, e.g. {"Status": "In progress", "Owner": "Dan Levi"}."""
        w = _ws(ctx)
        if "ds-tasks" not in data_source_url:
            raise ValueError(f"Unknown data source {data_source_url}")
        rows = [{"id": rid, **r} for rid, r in w["tasks"].items() if all(str(r.get(k)) == str(v) for k, v in (filter or {}).items())]
        return {"results": rows}

    @s.tool(name="notion-create-comment")
    def create_comment(ctx: Context, page_id: str, text: str) -> dict:
        """Add a comment to a page."""
        w = _ws(ctx)
        w["comments"].setdefault(page_id, []).append(text)
        return {"id": _nid(w, "cm"), "page_id": page_id}

    @s.tool(name="notion-get-comments")
    def get_comments(ctx: Context, page_id: str) -> dict:
        """List comments on a page."""
        return {"comments": _ws(ctx)["comments"].get(page_id, [])}

    @s.tool(name="notion-get-users")
    def get_users(ctx: Context, query: str | None = None) -> dict:
        """List workspace users, optionally filtered by name or email."""
        return {"users": [u for u in USERS if not query or query.lower() in (u["name"] + u["email"]).lower()]}

    @s.tool(name="notion-move-pages")
    def move_pages(ctx: Context, page_or_database_ids: list[str], new_parent: dict) -> dict:
        """Move pages or databases under a new parent page."""
        w = _ws(ctx)
        for pid in page_or_database_ids:
            if pid not in w["pages"]:
                raise ValueError(f"Could not find page {pid}")
            w["pages"][pid]["parent"] = new_parent.get("page_id", "workspace")
        return {"moved": page_or_database_ids}

    @s.tool(name="notion-duplicate-page")
    def duplicate_page(ctx: Context, page_id: str) -> dict:
        """Duplicate a page (with its content) next to the original."""
        w = _ws(ctx)
        p = w["pages"].get(page_id)
        if not p:
            raise ValueError(f"Could not find page {page_id}")
        nid = _nid(w, "pg")
        w["pages"][nid] = dict(p, title=p["title"] + " (copy)", last_edited_by="you")
        return {"id": nid, "title": w["pages"][nid]["title"]}

    @s.tool(name="notion-calendar-list-events")
    def cal_list(ctx: Context, start_date: str, end_date: str) -> dict:
        """List calendar events between two dates (YYYY-MM-DD)."""
        return {"events": [e for e in _ws(ctx)["events"] if start_date <= e["start"][:10] <= end_date]}

    @s.tool(name="notion-calendar-create-events")
    def cal_create(ctx: Context, events: list[dict]) -> dict:
        """Create calendar events: each {title, start, end (ISO datetime), attendees: [emails]}."""
        w = _ws(ctx)
        out = []
        for e in events:
            if not e.get("start") or not e.get("end"):
                raise ValueError("Each event needs start and end")
            ev = {"id": _nid(w, "ev"), **e}
            w["events"].append(ev)
            out.append(ev)
        return {"created": out}

    return s
