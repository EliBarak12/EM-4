"""Run the assistant on every task against the real server, wrapped by mcp-capture (tenant 'many').
  PAR=6 python run.py [filter...]"""
import asyncio, json, os, sys, time
from pathlib import Path

import servers as SV

HERE = Path(__file__).parent
S = Path(os.environ.get("SCRATCH", "/tmp/claude-0/-home-user-EM-4/691930b2-af34-541d-a2a4-0c530952d559/scratchpad"))
TPL, WORK = S / "many_tpl", S / "many_work"
CAP = HERE.parent.parent / "capture"
PY = str(S / "venv/bin/python")
SINK = os.environ.get("SINK", "postgresql://postgres:postgres@localhost/mcp_capture")
MODEL = os.environ.get("MODEL", "claude-sonnet-5-5")
RUNS = HERE / "runs"


async def run_task(t, sem):
    out = RUNS / "transcripts" / f"{t['id']}.json"
    if out.exists():
        return json.loads(out.read_text())
    async with sem:
        work = WORK / t["id"]
        cmd, env, note, cleanup = SV.prepare(t["server"], TPL, work)
        try:
            cfg = {"mcpServers": {t["server"]: {"type": "stdio", "command": PY, "args": [
                "-m", "mcp_capture", "stdio", "--sink", SINK, "--tenant", "many", "--server-name", t["server"], "--level", "3",
                "--actor", t["id"], "--"] + cmd, "env": {"PYTHONPATH": str(CAP), **env}}}}
            cp = WORK / "cfg" / f"{t['id']}.json"
            cp.parent.mkdir(parents=True, exist_ok=True)
            cp.write_text(json.dumps(cfg))
            t0 = time.time()
            p = await asyncio.create_subprocess_exec(
                "claude", "-p", t["text"] + note, "--model", MODEL, "--output-format", "json", "--tools", "", "--mcp-config", str(cp),
                "--strict-mcp-config", "--allowedTools", f"mcp__{t['server']}", "--setting-sources", "", "--max-turns", "40",
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, cwd=str(work),
                env={**os.environ, "MCP_TIMEOUT": "180000"})
            try:
                so, se = await asyncio.wait_for(p.communicate(), timeout=900)
            except asyncio.TimeoutError:
                p.kill(); so = b"{}"
            try:
                res = json.loads(so)
            except Exception:
                res = {}
        finally:
            cleanup()
        rec = {"id": t["id"], "svc": t["server"], "prompt": t["text"], "note": note, "answer": res.get("result"),
               "cost_usd": res.get("total_cost_usd"), "num_turns": res.get("num_turns"), "wall_s": round(time.time() - t0, 1), "verify_pass": None}
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(rec, indent=1, ensure_ascii=False))
        print(f"{t['id']:<14} turns={rec['num_turns']} ${rec['cost_usd']} {rec['wall_s']}s", flush=True)
        return rec


async def main():
    tasks = json.loads((HERE / "tasks.json").read_text())
    if len(sys.argv) > 1:
        tasks = [t for t in tasks if any(a in t["id"] for a in sys.argv[1:])]
    site = SV.start_site(TPL)
    sem = asyncio.Semaphore(int(os.environ.get("PAR", "6")))
    recs = await asyncio.gather(*(run_task(t, sem) for t in tasks))
    print(len(recs), "done, cost $", round(sum(r.get("cost_usd") or 0 for r in recs), 2))
    if site:
        site.terminate()


if __name__ == "__main__":
    asyncio.run(main())
