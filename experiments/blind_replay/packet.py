"""Blind export of each complete synthetic conversation. No prompt or answer files are opened."""
import hashlib
import json
from pathlib import Path
import sqlite3


def export(folder, mode="full"):
    if mode not in {"full","args","names"}:
        raise ValueError(mode)
    aliases, catalogs, groups = {}, {}, {}
    for path in sorted(folder.glob("q[0-9]*.sqlite")):
        with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as db:
            srv, tools = db.execute("SELECT server_name,tools FROM mcp_tool_catalogs LIMIT 1").fetchone()
            catalog = json.loads(tools)
            if catalogs.setdefault(srv, catalog) != catalog:
                raise ValueError("Catalog drift")
            rows = db.execute("SELECT server_name,gen_ai_tool_name,tool_arguments,tool_result,is_error,"
                              "ts_end,truncated FROM mcp_events WHERE mcp_method_name='tools/call' ORDER BY rowid")
            calls = []
            for server, tool, args, result, error, end, truncated in rows:
                if srv != server or not end or truncated:
                    raise ValueError("Incomplete capture or server mismatch")
                call = {"tool": tool, "error": bool(error)}
                if mode != "names":
                    call["arguments"] = json.loads(args)
                if mode == "full":
                    call["result"] = json.loads(result)
                calls.append(call)
        view = {"server": srv, "calls": calls}
        key = hashlib.sha256(json.dumps(view, sort_keys=True).encode()).hexdigest()[:12]
        if groups.setdefault(key, view) != view:
            raise ValueError("Alias collision")
        aliases[path.stem] = key
    return {"catalogs": catalogs, "traces": dict(sorted(groups.items()))}, aliases


if __name__ == "__main__":
    public, mapping = export(Path("captures"))
    Path("packet.json").write_text(json.dumps(public, ensure_ascii=False, indent=2) + "\n")
    Path("private_map.json").write_text(json.dumps(mapping, indent=2) + "\n")
