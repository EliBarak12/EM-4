"""Run isolated synthetic MCP sessions with the SDK client and EM-4 capture proxy."""
import sys, json, asyncio, sqlite3
from pathlib import Path

BASE=Path(__file__).resolve().parent
HERE=Path.cwd()
SERVICE=HERE.name
CAPTURE=BASE.parents[1]/"capture"

def adapter():
    sys.path.insert(0,str(HERE))
    import adapter
    return adapter

def catalog():
    selected=adapter().TOOLS
    path=HERE/"tools.json"
    entries=json.loads(path.read_text())
    tools={t['name']:{k:t[k] for k in ['name','description','inputSchema'] if k in t} for t in entries if t["name"] in selected}
    assert set(tools)==set(selected), set(selected)-set(tools)
    return tools

def validate(work):
    from jsonschema.validators import validator_for
    tools=catalog()
    problems=[]
    for key,batch in work.items():
        assert key in [str(i) for i in range(1,11)] and batch,key
        for tool,args in batch:
            if tool not in tools:
                problems.append(f"{key}: invalid tool {tool}")
                continue
            schema=tools[tool]["inputSchema"]
            for err in validator_for(schema)(schema).iter_errors(args):
                problems.append(f"{key} {tool} {err.json_path}: {err.message[:350]}")
    if problems:raise ValueError("\n".join(problems))

def serve(key):
    path=HERE/"state"/(key+".json")
    state=json.loads(path.read_text()) if path.exists() else {}
    tools=catalog()
    backend=adapter()
    for line in sys.stdin:
        req=json.loads(line)
        if "id" not in req: continue
        method=req["method"]
        if method=="initialize":
            result={"protocolVersion":"2025-06-18","capabilities":{"tools":{}},
                    "serverInfo":{"name":SERVICE,"version":"0.1.0-mock"}}
        elif method=="tools/list":
            result={"tools":list(tools.values())}
        elif method=="tools/call":
            p=req['params']
            try:
                if p["name"] not in tools: raise ValueError("unknown tool")
                value=backend.handle(p['name'],p.get("arguments",{}),state)
                text=json.dumps(value,ensure_ascii=False,allow_nan=False)
                path.write_text(json.dumps(state,ensure_ascii=False))
                result={"content":[{"type":"text","text":text}],"isError":False}
            except Exception as e:
                result={"content":[{"type":"text","text":f"{type(e).__name__}: {e}"}],"isError":True}
        elif method=="ping": result={}
        else:
            print(json.dumps({"jsonrpc":"2.0","id":req["id"],"error":{"code":-32601,"message":"Unknown method"}}),flush=True)
            continue
        print(json.dumps({"jsonrpc":"2.0","id":req["id"],"result":result}),flush=True)

async def run(work):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    for d in ["captures","state"]: Path(d).mkdir(exist_ok=True)
    sem=asyncio.Semaphore(3)
    async def one(key,batch):
        async with sem:
            db=HERE/"captures"/("q"+key+".sqlite")
            def recorded():
                if not db.exists():return []
                with sqlite3.connect(db) as con:
                    return con.execute("SELECT gen_ai_tool_name,ts_end,truncated FROM mcp_events WHERE mcp_method_name='tools/call' ORDER BY rowid").fetchall()
            before=len(recorded())
            cfg=StdioServerParameters(command=sys.executable,args=["-m","mcp_capture","stdio",
                "--sink","sqlite:///"+str(db),"--tenant","demo","--server-name",SERVICE,"--actor",key,
                "--level","3","--",sys.executable,str(BASE/"run.py"),"serve",key],env={
                "PYTHONPATH":str(CAPTURE),"MCP_CAPTURE_MAX_PAYLOAD":"100000","MCP_CAPTURE_FLUSH_S":"0.01"})
            results=[]
            async with stdio_client(cfg) as pipe:
                async with ClientSession(*pipe) as session:
                    await session.initialize()
                    names={t.name for t in (await session.list_tools()).tools}
                    for tool,args in batch:
                        assert tool in names
                        r=await session.call_tool(tool,args)
                        txt=r.content[0].text
                        results.append({"error":txt} if r.isError else json.loads(txt))
                    await asyncio.sleep(.07)
            rows=recorded()[before:]
            assert [r[0] for r in rows]==[a[0] for a in batch] and all(r[1] and not r[2] for r in rows)
            return key,results
    return dict(await asyncio.gather(*(one(k,b) for k,b in work.items())))

if __name__=="__main__":
    if len(sys.argv)>1 and sys.argv[1]=="serve":
        serve(sys.argv[2])
    else:
        work=json.load(sys.stdin)
        validate(work)
        print(json.dumps(asyncio.run(run(work)),ensure_ascii=False,indent=1))
