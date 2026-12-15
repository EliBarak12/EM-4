"""Run researcher-approved synthetic tool calls through EM-4 and independent stdio servers.

Run from an empty work area containing upstream/{sqlite,time}_server.py.
Pass a JSON object on stdin, e.g. {"d0":["sqlite",[["list_tables",{}]]]}.
No natural-language prompts, assistant answers, or turn labels enter the capture.
"""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "many_servers"))
from setup_data import sqlite_db

BLOBS = {"sqlite": "44913c817f6456b20db780f7cabba91795637328",
         "time": "67c9024b52f0949f0525e21cc7e6118131122f18"}
ALLOWED = {"sqlite": {"list_tables", "describe_table", "read_query"},
           "time": {"convert_time", "get_current_time"}}


async def run(key, server, actions):
    if not key.isalnum() or not key.isascii() or server not in BLOBS:
        raise ValueError("bad case or server")
    src = Path("upstream", server + "_server.py").resolve()
    data = src.read_bytes()
    if hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest() != BLOBS[server]:
        raise ValueError("upstream server source differs from experiment")
    path = Path("captures", key + ".sqlite").resolve()
    path.parent.mkdir(exist_ok=True)
    shop = Path("shop.sqlite").resolve()
    if not shop.exists():
        sqlite_db(shop)
    cmd = ("import asyncio,sqlite_server,sys;asyncio.run(sqlite_server.main(sys.argv[1]))"
           if server == "sqlite" else "import asyncio,time_server;asyncio.run(time_server.serve('Asia/Jerusalem'))")
    cfg = StdioServerParameters(command=sys.executable, args=[
        "-m", "mcp_capture", "stdio", "--sink", "sqlite:///" + str(path),
        "--tenant", "synthetic", "--server-name", server, "--level", "3", "--actor", key,
        "--", sys.executable, "-c", cmd, str(shop)],
        env={"PYTHONPATH": os.pathsep.join([str(HERE.parents[1] / "capture"), str(src.parent)]),
             "MCP_CAPTURE_SAMPLE": "1", "MCP_CAPTURE_FLUSH_S": "0.02"})
    with sqlite3.connect(path) as db:
        exists = db.execute("SELECT 1 FROM sqlite_master WHERE name='mcp_events'").fetchone()
        before = db.execute("SELECT count(*) FROM mcp_events WHERE mcp_method_name='tools/call'").fetchone()[0] if exists else 0
    out = []
    async with stdio_client(cfg) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            if not actions:
                out = [(t.name, t.inputSchema) for t in tools]
            for name, args in actions:
                if name not in ALLOWED[server] or name not in {t.name for t in tools}:
                    raise ValueError(name)
                if name == "read_query" and not args["query"].strip().upper().startswith("SELECT "):
                    raise ValueError("experiment uses select only")
                result = await session.call_tool(name, args)
                out.append({"error": result.isError, "text": [c.text for c in result.content]})
            await asyncio.sleep(.09)
    with sqlite3.connect(path) as db:
        recorded = db.execute("SELECT gen_ai_tool_name,ts_end,tool_result FROM mcp_events "
                              "WHERE mcp_method_name='tools/call' ORDER BY rowid").fetchall()[before:]
        if [r[0] for r in recorded] != [a[0] for a in actions] or any(not r[1] or not r[2] for r in recorded):
            raise RuntimeError(f"Incomplete capture for {key}. Inspect database before retry.")
    return out


async def main():
    work = json.load(sys.stdin)
    sem = asyncio.Semaphore(4)

    async def one(k):
        async with sem:
            return k, await run(k, *work[k])
    results = dict(await asyncio.gather(*(one(k) for k in work)))
    print(json.dumps(results, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
