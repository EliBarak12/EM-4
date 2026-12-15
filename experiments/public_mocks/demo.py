"""Run two published mock servers under EM-4 and verify captured results."""
import asyncio
import json
import shutil
import sqlite3
import sys
import tempfile
from collections import Counter
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

BASE = Path(__file__).resolve().parent
CAPTURE = BASE.parents[1] / "capture"
if not CAPTURE.exists():
    CAPTURE = BASE.parent / "EM-4/capture"
COMMANDS = {
    "backlot": [str(BASE / "env/bin/python"), str(BASE / "isolated.py")],
    "smb": [shutil.which("node"), str(BASE / "node_modules/.bin/sandbox-mcp"),
            "--industry", "home-services", "--seed", "42",
            "--toolsets", "crm,inbox,calendar,invoicing,phone"],
}


def check(name, result):
    try:
        payload = json.loads(result["content"][0]["text"])
    except json.JSONDecodeError:
        # EM-4 can substitute bare redaction markers for numeric Slack timestamps.
        print(name, "invalid JSON inside captured text, checking structuredContent")
        payload = result["structuredContent"]
    if name.startswith("slack_"):
        assert payload["ok"] and (payload.get("channels") or payload["messages"]["matches"])
    elif name == "linear_issue":
        assert payload["data"]["issue"]["identifier"] == "ENG-101"
    elif name == "linear_issues":
        assert payload["data"]["issues"]["nodes"]
    elif name == "notion_search":
        assert payload["results"]
    else:
        assert payload["items"]


async def run(service, jobs):
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "tap.sqlite"
        env = {"PYTHONPATH": str(CAPTURE), "MCP_CAPTURE_MAX_PAYLOAD": "1000000",
               "MCP_CAPTURE_FLUSH_S": "0.02", "DO_NOT_TRACK": "1"}
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "mcp_capture", "stdio", "--sink", "sqlite:///" + str(db),
                  "--server-name", service, "--tenant", "demo", "--actor", "fixture",
                  "--level", "3", "--", *COMMANDS[service]], env=env, cwd=tmp)
        async with stdio_client(params) as pipe:
            async with ClientSession(*pipe) as client:
                await client.initialize()
                tools = []
                cursor = None
                while True:
                    page = await client.list_tools(cursor=cursor)
                    tools.extend(page.tools)
                    cursor = page.nextCursor
                    if not cursor:
                        break
                names = {t.name for t in tools}
                assert len(names) == len(tools)
                if service == "backlot":
                    assert Counter(n.split("_")[0] for n in names) == dict(slack=21, linear=19, notion=12)
                else:
                    assert len(names) == 40
                for name, args in jobs:
                    assert name in names
                    result = await asyncio.wait_for(client.call_tool(name, args), 45)
                    assert not result.isError, name
                await asyncio.sleep(.2)
        with sqlite3.connect(db) as con:
            rows = con.execute("""SELECT gen_ai_tool_name,tool_arguments,tool_result,is_error,truncated
                FROM mcp_events WHERE mcp_method_name='tools/call' ORDER BY rowid""").fetchall()
        assert [[row[0], json.loads(row[1])] for row in rows] == jobs
        trace = []
        for name, args, raw, error, truncated in rows:
            assert not error and not truncated
            check(name, json.loads(raw))
            trace.append(dict(tool=name, args=json.loads(args), result=json.loads(raw)))
        dest = BASE / "output"
        dest.mkdir(exist_ok=True)
        for label, data in [("trace", trace), ("catalog", [
                t.model_dump(exclude_none=True, by_alias=True) for t in tools])]:
            (dest / f"{service}-{label}.json").write_text(json.dumps(data, indent=2))
        print(service, len(names), "tools,", len(trace), "nonempty captured replies")


if __name__ == "__main__":
    for service, jobs in json.loads((BASE / "scenarios.json").read_text()).items():
        asyncio.run(run(service, jobs))
