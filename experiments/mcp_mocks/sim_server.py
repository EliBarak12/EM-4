"""Generic mock MCP server: real tool catalog (specs/catalog.py) + an LLM that plays the backend against a fixed fake world.

    python sim_server.py github 8791

Each caller (auth token) has its own state: the backend sees that caller's earlier write calls, so results stay consistent.
Capture is the same one-line middleware as the hand-written mocks.
"""

from __future__ import annotations

import asyncio
import json
import re
import sys
from pathlib import Path

import mcp_types as types
import uvicorn
from mcp.server.lowlevel.server import Server

from capture import IntentCapture
from specs.catalog import SERVERS

HERE = Path(__file__).parent
NAME, PORT = sys.argv[1], int(sys.argv[2])
SPEC = SERVERS[NAME]
WORLD = json.loads((HERE / "specs" / f"{NAME}.json").read_text())["world"]
TOOLS = {t["name"]: t for t in SPEC["tools"]}
READ_ONLY = re.compile(r"^(get|list|search|find|read|query|retrieve|lookup|directory|brave|airbnb)", re.I)
STATE: dict[str, list] = {}
CACHE: dict[str, str] = {}

BACKEND = """You are the backend of {domain}. Answer ONE tool call exactly like the real API would, using ONLY this data:
WORLD: {world}

Changes this caller already made (apply them): {state}

Tool: {tool} — {desc}
Arguments: {args}

Rules: return realistic JSON the real server would return (ids, fields, pagination). If an id/name doesn't exist, the
query is invalid, or arguments are missing/wrong, return {{"error": "<realistic API error message>"}}. If nothing matches,
return an empty result. Never invent capabilities the tool doesn't have. Today is 2026-12-05.
JSON only: {{"result": <the response>}}"""


async def backend(tool: str, args: dict, caller: str) -> tuple[str, bool]:
    key = json.dumps([caller, tool, args, len(STATE.get(caller, []))], sort_keys=True)
    if key in CACHE:
        return CACHE[key], False
    prompt = BACKEND.format(domain=SPEC["domain"], world=json.dumps(WORLD, ensure_ascii=False),
                            state=json.dumps(STATE.get(caller, []), ensure_ascii=False) or "none",
                            tool=tool, desc=TOOLS[tool]["description"], args=json.dumps(args, ensure_ascii=False))
    proc = await asyncio.create_subprocess_exec(
        "claude", "-p", prompt, "--model", "claude-haiku-5-5", "--tools", "", "--output-format", "json",
        "--setting-sources", "", cwd=HERE / "runs" / "work", stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    out, _ = await proc.communicate()
    text = json.loads(out).get("result", "")
    res = None
    for m in re.finditer(r"\{", text):
        try:
            obj, _ = json.JSONDecoder().raw_decode(text[m.start():])
            if isinstance(obj, dict) and "result" in obj:
                res = obj["result"]
                break
        except json.JSONDecodeError:
            continue
    if res is None:
        res = {"error": "Internal server error"}
    is_err = isinstance(res, dict) and set(res) == {"error"}
    payload = json.dumps(res["error"] if is_err else res, ensure_ascii=False)
    if not is_err and not READ_ONLY.match(tool):
        STATE.setdefault(caller, []).append({"tool": tool, "args": args, "result": res})
    CACHE[key] = payload
    return payload, is_err


async def on_list_tools(ctx, params):
    return types.ListToolsResult.model_validate({"tools": SPEC["tools"]})


async def on_call_tool(ctx, params):
    name, args = params.name, dict(params.arguments or {})
    if name not in TOOLS:
        return types.CallToolResult.model_validate({"content": [{"type": "text", "text": f"Unknown tool {name}"}], "isError": True})
    missing = [k for k in TOOLS[name]["inputSchema"]["required"] if k not in args]
    if missing:
        return types.CallToolResult.model_validate({"content": [{"type": "text", "text": f"Missing required argument(s): {missing}"}], "isError": True})
    caller = dict(getattr(ctx.request, "headers", {}) or {}).get("authorization", "anon")
    text, is_err = await backend(name, args, caller)
    return types.CallToolResult.model_validate({"content": [{"type": "text", "text": text}], "isError": is_err})


server = Server(NAME, on_list_tools=on_list_tools, on_call_tool=on_call_tool)
server.middleware.append(IntentCapture(HERE / "logs" / "calls_v2.jsonl", server=NAME))

if __name__ == "__main__":
    uvicorn.run(server.streamable_http_app(), host="127.0.0.1", port=PORT, log_level="warning")
