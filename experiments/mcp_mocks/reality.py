"""What REALLY happened: read each full conversation transcript (which the server never sees) and record, per hidden goal,
what the user actually asked, the real outcome, and what was left unmet. This is the ground truth for evaluate.py."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from infer import llm

HERE = Path(__file__).parent
PROMPT = """Read this conversation between a user and an AI assistant that has access to {server} tools.
The user's hidden goals were:
{goals}

Conversation:
{convo}

For each goal (by number) report what really happened. JSON only:
{{"goals": [{{"goal": 1, "asked": true, "user_words": "<how the user actually phrased the need, short>",
"real_outcome": "served|partial|unmet", "unmet_part": "<what the user did not get, or null>",
"answered_without_tools": true|false}}]}}
- served: the user got what they wanted; partial: got some of it or a workaround; unmet: did not get it.
- answered_without_tools: the assistant answered/refused from its own knowledge without needing the server for this goal."""


async def main() -> None:
    sem = asyncio.Semaphore(8)
    path = HERE / "runs" / "reality.json"
    out = json.loads(path.read_text()) if path.exists() else {}

    async def one(p: Path):
        t = json.loads(p.read_text())
        goals = "\n".join(f"{i + 1}. {g['goal']}" for i, g in enumerate(t["goals"]))
        convo = "\n".join(f"{m['role'].upper()}: {m['text']}" for m in t["turns"])
        async with sem:
            r = await llm(PROMPT.format(server=t["server"], goals=goals, convo=convo))
        out[t["user"]] = r.get("goals", [])
        print(t["user"], [g.get("real_outcome") for g in out[t["user"]]], flush=True)

    todo = [p for p in sorted((HERE / "runs" / "transcripts").glob("*.json")) if p.stem not in out]
    await asyncio.gather(*(one(p) for p in todo))
    (HERE / "runs" / "reality.json").write_text(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
