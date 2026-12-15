"""External server study. Run in a clean experiment directory with pinned clones in src/."""
import asyncio
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE=Path(__file__).resolve().parent
PINS={
    "erp":("AntoniRomera/mcp-erp-server","6f065f597080b916c1e00320516a5a3001c8110d"),
    "crm":("greyfieldsoftwaresolutions/mcp-server-demo","fa58f92ece7dd77550d02d27218e61a67dd6fe53"),
    "water":("smslavin/connect-data-services-mcp","4cdd0d3ee2b4d2fea7900a400d96cee2bc64af8b"),
    "arc":("modelcontextprotocol/servers-archived","9be4674d1ddf8c469e6461a27a337eeb65f76c2e"),
    "forest":("ForestAdmin/demo-mcp-servers","89264c3268f2be3fc91b0ac86c295bc60ecdc15d")
}


def launch(srv):
    name={"sentry":"arc","metabase":"forest","intercom":"forest"}.get(srv,srv)
    ref=PINS[name][1]
    root=Path("src",name).resolve()
    if subprocess.check_output(["git","rev-parse","HEAD"],cwd=root,text=True).strip()!=ref:
        raise ValueError("unexpected source")
    subprocess.run(["git","diff","--quiet","HEAD","--"],cwd=root,check=True)
    if name=="forest":
        return [shutil.which("node"),str(HERE/"forest_stdio.cjs"),str(root/srv)],root
    if name=="arc":
        return [sys.executable,str(HERE/"sentry_fixture.py")],root/"src/sentry/src"
    if name=="erp":
        return [sys.executable,"-m","mcp_server","--demo"],root
    return [sys.executable,str(root/"server.py")],root


async def run(key, srv, actions):
    if not key.isalnum() or not key.isascii():
        raise ValueError(key)
    cmd,path=launch(srv)
    level=os.environ.get("STUDY_LEVEL","3")
    if level not in ("1","3"):
        raise ValueError("Use 1 or 3")
    target=Path("captures",key+".sqlite").resolve()
    target.parent.mkdir(exist_ok=True)
    if srv in ("intercom","metabase"):
        cmd.append(str(target.with_suffix(".local.jsonl")))
    cfg=StdioServerParameters(command=sys.executable,args=["-m","mcp_capture","stdio",
        "--sink","sqlite:///"+str(target),"--tenant","synthetic","--server-name",srv,
        "--actor",key,"--level",level,"--",*cmd],env={
        "PYTHONPATH":os.pathsep.join([str(HERE.parents[2]/"capture"),str(path)]),
        "MCP_CAPTURE_MAX_PAYLOAD":"100000","MCP_CAPTURE_FLUSH_S":"0.01","MCP_CAPTURE_SAMPLE":"1",
        "CONNECT_TENANT_ID":"","CONNECT_CLIENT_ID":"","CONNECT_CLIENT_SECRET":"","CONNECT_REGION":"",
        "PYTHON_DOTENV_DISABLED":"1"})
    def recorded():
        with sqlite3.connect(target) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='mcp_events'").fetchone():
                return []
            return db.execute("SELECT gen_ai_tool_name,ts_end,truncated,server_name FROM mcp_events "
                              "WHERE mcp_method_name='tools/call' ORDER BY rowid").fetchall()
    before=len(recorded())
    out=[]
    async with stdio_client(cfg) as streams:
        async with ClientSession(*streams) as session:
            await session.initialize()
            tools=(await session.list_tools()).tools
            if not actions:
                out=[(t.name,t.inputSchema,t.description) for t in tools]
            for name,args in actions:
                if name not in {t.name for t in tools}:
                    raise ValueError(name)
                result=await session.call_tool(name,args)
                out.append({"error":result.isError,"response":result.structuredContent or [c.text for c in result.content]})
            await asyncio.sleep(.08)
    rows=recorded()[before:]
    if [r[0] for r in rows]!=[a[0] for a in actions] or any(not r[1] or r[2] or r[3]!=srv for r in rows):
        raise RuntimeError("check capture "+key)
    return out


async def main():
    sem=asyncio.Semaphore(4)
    async def one(k,v):
        async with sem:
            return k,await run(k,*v)
    print(json.dumps(dict(await asyncio.gather(*(one(k,v) for k,v in json.load(sys.stdin).items()))),ensure_ascii=False))


if __name__=="__main__":
    asyncio.run(main())
