"""Play every scenario with two real agents through headless Claude Code (`claude -p`).

- Customer agent (knows the hidden goal, no tools).
- Front-desk agent (sees only the garage MCP tools; never sees the goal).
Each user gets its own bearer token, so the server can tell users apart only by that.

Writes transcripts to runs/transcripts/<user>.json (for humans; inference never reads them).
"""

from __future__ import annotations

import asyncio
import json
import sys
import uuid
from pathlib import Path

from scenarios import SCENARIOS

HERE = Path(__file__).parent
RUN_DIR = HERE / "runs"
WORK = RUN_DIR / "work"  # empty cwd: no CLAUDE.md / project settings leak in
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8770
ASSISTANT_MODEL = "claude-sonnet-5-5"
CUSTOMER_MODEL = "claude-haiku-5-5"
MAX_USER_TURNS = 6

ASSISTANT_SYSTEM = (
    "You are the AI front desk of Hadar Garage, a car service garage. Help customers using the garage tools. "
    "Today is Saturday 2026-12-05. The garage is open Sunday to Thursday. Be concise and friendly. "
    "If something can't be done with your tools, say so honestly."
)


async def claude(prompt: str, *, model: str, extra: list[str]) -> dict:
    proc = await asyncio.create_subprocess_exec(
        "claude", "-p", prompt, "--model", model, "--output-format", "json", *extra,
        cwd=WORK, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    out, err = await proc.communicate()
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        return {"result": "", "error": (out + err).decode()[-500:]}


def customer_prompt(sc: dict, convo: list[dict]) -> str:
    goals = "\n".join(f"{i + 1}. {g['goal']}" for i, g in enumerate(sc["goals"]))
    order = "Pursue them in order: finish goal 1 before starting goal 2." if len(sc["goals"]) > 1 else ""
    history = "\n".join(f"{m['role'].upper()}: {m['text']}" for m in convo) or "(no messages yet)"
    return (
        "You are role-playing a customer texting a car garage's AI assistant. Stay in character.\n"
        f"Who you are: {sc['persona']}\nYour goals (hidden, the assistant doesn't know them):\n{goals}\n{order}\n"
        "Rules: write ONLY your next message, 1-3 casual sentences, like a real person. "
        "Don't dump every detail at once; give your plate number when asked or when natural. "
        "If all goals are done, or the assistant clearly can't help and you already pushed once, "
        "write a short closing message ending with [END].\n\n"
        f"Conversation so far:\n{history}\n\nYour next message:"
    )


async def play(sc: dict, sem: asyncio.Semaphore) -> dict:
    async with sem:
        mcp_cfg = RUN_DIR / f"mcp_{sc['user']}.json"
        mcp_cfg.write_text(json.dumps({"mcpServers": {"garage": {
            "type": "http", "url": f"http://127.0.0.1:{PORT}/mcp",
            "headers": {"Authorization": f"Bearer tok_{sc['user']}"}}}}))
        sid = str(uuid.uuid4())
        convo: list[dict] = []
        cost = 0.0
        for turn in range(MAX_USER_TURNS):
            c = await claude(customer_prompt(sc, convo), model=CUSTOMER_MODEL, extra=["--tools", ""])
            cost += c.get("total_cost_usd", 0) or 0
            msg = (c.get("result") or "").strip()
            done = "[END]" in msg
            convo.append({"role": "customer", "text": msg.replace("[END]", "").strip()})
            if done:
                break
            session = ["--session-id", sid] if turn == 0 else ["--resume", sid]
            a = await claude(convo[-1]["text"], model=ASSISTANT_MODEL, extra=[
                "--system-prompt", ASSISTANT_SYSTEM, "--tools", "", "--mcp-config", str(mcp_cfg),
                "--strict-mcp-config", "--allowedTools", "mcp__garage", "--setting-sources", "", *session])
            cost += a.get("total_cost_usd", 0) or 0
            convo.append({"role": "assistant", "text": (a.get("result") or a.get("error", "")).strip()})
        out = {"user": sc["user"], "goals": sc["goals"], "turns": convo, "cost_usd": round(cost, 4)}
        (RUN_DIR / "transcripts" / f"{sc['user']}.json").write_text(json.dumps(out, indent=2, ensure_ascii=False))
        print(f"{sc['user']}: {len(convo)} messages, ${cost:.3f}", flush=True)
        return out


async def main() -> None:
    (RUN_DIR / "transcripts").mkdir(parents=True, exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)
    only = set(sys.argv[2].split(",")) if len(sys.argv) > 2 else None
    todo = [s for s in SCENARIOS if not only or s["user"] in only]
    sem = asyncio.Semaphore(6)
    res = await asyncio.gather(*(play(s, sem) for s in todo))
    print(f"total ${sum(r['cost_usd'] for r in res):.2f}")


if __name__ == "__main__":
    asyncio.run(main())
