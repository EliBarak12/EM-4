"""Experiment 4: real MCP servers (MCPMark filesystem + postgres) behind mcp-capture, agents solve MCPMark tasks.

Per task: fresh state (copy of the category's files / CREATE DATABASE ... TEMPLATE), the assistant (claude -p) gets the
task description as the user's message and works only through the MCP server, which is wrapped by
`python -m mcp_capture stdio` writing into Postgres. Then MCPMark's verify.py gives the ground-truth outcome.

  python run.py            # all selected tasks (PAR env = concurrency)
"""
import asyncio, json, os, shutil, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).parent
S = Path(os.environ.get("SCRATCH", "/tmp/claude-0/-home-user-EM-4/691930b2-af34-541d-a2a4-0c530952d559/scratchpad"))
MCPMARK = S / "ext/mcpmark/tasks"
FS_TPL = S / "mcpmark_data/fs_tpl"
WORK = S / "mcpmark_work"
CAPTURE = HERE.parent.parent / "capture"
PY = os.environ.get("PY", str(S / "venv/bin/python"))
PGMCP = str(S / "pgmcp/bin/postgres-mcp")
SINK = os.environ.get("SINK", "postgresql://postgres:postgres@localhost/mcp_capture")
PG = "postgresql://postgres:postgres@localhost/"
MODEL = os.environ.get("MODEL", "claude-sonnet-5-5")
COHORT = os.environ.get("COHORT", "")  # e.g. "haiku": same tasks, weaker assistant, ids get "~haiku"
TENANT = "mcpmark"
RUNS = HERE / "runs"
PG_CATS = {"chinook", "dvdrental", "employees", "lego", "sports"}


def select_tasks():
    out = []
    for svc in ("filesystem", "postgres"):
        for level in ("easy", "standard"):
            for cat in sorted(p.name for p in (MCPMARK / svc / level).iterdir() if p.is_dir()):
                if svc == "postgres" and cat not in PG_CATS:
                    continue
                if svc == "filesystem" and not (FS_TPL / cat).exists():
                    continue
                names = sorted(p.name for p in (MCPMARK / svc / level / cat).iterdir() if (p / "verify.py").exists())
                for n in (names if level == "easy" else names[:2]):
                    out.append({"id": f"{svc[:2]}.{level[0]}.{cat}.{n}" + (f"~{COHORT}" if COHORT else ""), "model": MODEL, "svc": svc, "level": level, "cat": cat,
                                "dir": str(MCPMARK / svc / level / cat / n)})
    return out


def psql(db, sql):
    subprocess.run(["psql", PG + db, "-qc", sql], check=True, capture_output=True)


def setup(t):
    tid = t["id"]
    if t["svc"] == "filesystem":
        d = WORK / "fs" / tid
        shutil.rmtree(d, ignore_errors=True)
        shutil.copytree(FS_TPL / t["cat"], d)
        server = ["npx", "-y", "@modelcontextprotocol/server-filesystem@2025.12.18", str(d)]
        env = {}
        verify_env = {"FILESYSTEM_TEST_DIR": str(d)}
        note = f"\n\nThe files are in the directory: {d}"
    else:
        db = "t_" + tid.replace(".", "_").replace("-", "_").replace("~", "_")[-60:]
        psql("postgres", f'drop database if exists "{db}" with (force)')
        psql("postgres", f'create database "{db}" template {t["cat"]}')
        server = [PGMCP, "--access-mode=unrestricted"]
        env = {"DATABASE_URI": PG + db}
        verify_env = {"POSTGRES_HOST": "localhost", "POSTGRES_PORT": "5432", "POSTGRES_DATABASE": db,
                      "POSTGRES_USERNAME": "postgres", "POSTGRES_PASSWORD": "postgres"}
        note = ""
    name = t["svc"]
    cfg = {"mcpServers": {name: {"type": "stdio", "command": PY,
                                 "args": ["-m", "mcp_capture", "stdio", "--sink", SINK, "--tenant", TENANT, "--server-name", name,
                                          "--level", "3", "--actor", tid, "--"] + server,
                                 "env": {"PYTHONPATH": str(CAPTURE), **env}}}}
    return cfg, verify_env, note


async def run_task(t, sem):
    out = RUNS / "transcripts" / f"{t['id']}.json"
    if out.exists():
        return json.loads(out.read_text())
    async with sem:
        cfg, venv, note = setup(t)
        cfg_path = WORK / "cfg" / f"{t['id']}.json"
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        cfg_path.write_text(json.dumps(cfg))
        prompt = (Path(t["dir"]) / "description.md").read_text() + note
        t0 = time.time()
        p = await asyncio.create_subprocess_exec(
            "claude", "-p", prompt, "--model", MODEL, "--output-format", "json", "--tools", "", "--mcp-config", str(cfg_path),
            "--strict-mcp-config", "--allowedTools", f"mcp__{t['svc']}", "--setting-sources", "", "--max-turns", "60",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, cwd=str(WORK))
        try:
            so, se = await asyncio.wait_for(p.communicate(), timeout=1500)
        except asyncio.TimeoutError:
            p.kill(); so, se = b"{}", b"timeout"
        try:
            res = json.loads(so)
        except Exception:
            res = {"raw": so.decode()[-2000:], "stderr": se.decode()[-2000:]}
        v = subprocess.run([sys.executable, "-I", str(Path(t["dir"]) / "verify.py")], env={**os.environ, **venv},
                           capture_output=True, text=True, timeout=600)
        rec = {**t, "prompt": prompt, "answer": res.get("result"), "cost_usd": res.get("total_cost_usd"),
               "num_turns": res.get("num_turns"), "is_error": res.get("is_error"), "wall_s": round(time.time() - t0, 1),
               "verify_pass": v.returncode == 0, "verify_out": (v.stdout + v.stderr)[-3000:]}
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(rec, indent=1))
        print(f"{t['id']:<60} pass={rec['verify_pass']} turns={rec['num_turns']} ${rec['cost_usd']}", flush=True)
        return rec


async def main():
    tasks = select_tasks()
    if len(sys.argv) > 1:
        tasks = [t for t in tasks if any(a in t["id"] for a in sys.argv[1:])]
    print(len(tasks), "tasks", flush=True)
    sem = asyncio.Semaphore(int(os.environ.get("PAR", "6")))
    recs = await asyncio.gather(*(run_task(t, sem) for t in tasks))
    print("pass rate", sum(r["verify_pass"] for r in recs), "/", len(recs), " cost $", round(sum(r.get("cost_usd") or 0 for r in recs), 2))


if __name__ == "__main__":
    asyncio.run(main())
