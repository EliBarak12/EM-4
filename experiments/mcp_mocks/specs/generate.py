"""For each server in catalog.py, generate (once) a fake world and 6 hidden-goal users. Output: specs/<server>.json"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from infer import llm  # noqa: E402
from specs.catalog import SERVERS  # noqa: E402

HERE = Path(__file__).parent
PROMPT = """You design a test world for {domain}.
Tools the server exposes:
{tools}

Produce JSON with:
1. "world": realistic fake data the tools would read (entities with ids, names, dates around 2026-12-05, amounts, statuses,
   enough for the users below plus distractors). 25-60 entities. Compact.
2. "users": 6 end users of an AI assistant that has ONLY these tools. Each: {{"persona": "...", "goals": [{{"goal": "...",
   "served": "full|partial|none"}}]}}. Make them like real users of this product:
   - 2 users with goals the tools fully serve (one of them with TWO goals in sequence),
   - 2 users whose goal the tools serve only partly (the main need is just outside the tools),
   - 2 users whose goal no tool serves but which real users of this product commonly want.
   Goals refer to entities in the world. Don't mention tools in goals.
JSON only: {{"world": {{...}}, "users": [...]}}"""


async def one(name: str, spec: dict):
    out = HERE / f"{name}.json"
    if out.exists():
        return
    tools = "\n".join(f"- {t['name']}({', '.join(t['inputSchema']['properties'])}): {t['description']}" for t in spec["tools"])
    r = await llm(PROMPT.format(domain=spec["domain"], tools=tools))
    if "users" not in r:
        print(name, "FAILED", str(r)[:300])
        return
    out.write_text(json.dumps(r, indent=1, ensure_ascii=False))
    print(name, len(r["users"]), "users", len(json.dumps(r["world"])), "chars world")


async def main():
    sem = asyncio.Semaphore(6)

    async def go(n, s):
        async with sem:
            await one(n, s)
    await asyncio.gather(*(go(n, s) for n, s in SERVERS.items()))


asyncio.run(main())
