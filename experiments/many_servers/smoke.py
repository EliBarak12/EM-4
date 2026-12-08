"""List each server's tools through mcp-capture (also saves catalogs/<server>.json for task writing)."""
import asyncio, json, os, sys
from pathlib import Path
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
import servers as SV
S = Path(os.environ.get("SCRATCH", "/tmp/claude-0/-home-user-EM-4/691930b2-af34-541d-a2a4-0c530952d559/scratchpad"))
TPL, CAP = S / "many_tpl", Path(__file__).parent.parent.parent / "capture"
OUT = Path(__file__).parent / "catalogs"
async def one(name):
    cmd, env, note, cleanup = SV.prepare(name, TPL, S / "many_work" / f"smoke_{name}")
    p = StdioServerParameters(command=sys.executable, args=["-m", "mcp_capture", "stdio", "--sink", "jsonl://" + str(S / "smoke.jsonl"), "--server-name", name, "--"] + cmd,
                              env={**os.environ, "PYTHONPATH": str(CAP), **env})
    try:
        async with stdio_client(p) as (r, w):
            async with ClientSession(r, w) as s:
                await asyncio.wait_for(s.initialize(), 240)
                t = await s.list_tools()
                OUT.mkdir(exist_ok=True)
                (OUT / f"{name}.json").write_text(json.dumps([x.model_dump(mode="json", exclude_none=True) for x in t.tools], indent=1))
                return name, len(t.tools), [x.name for x in t.tools][:8]
    except Exception as e:
        return name, "FAIL", repr(e)[:300]
    finally:
        cleanup()
async def main():
    SV.start_site(TPL)
    for n in (sys.argv[1:] or list(SV.DATA_NOTE)):
        print(*(await one(n)), flush=True)
asyncio.run(main())
