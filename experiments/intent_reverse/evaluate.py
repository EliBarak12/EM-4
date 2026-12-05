"""Score each method's predictions against the hidden goals (blind LLM judge + exact checks).

Per true goal:  intent 2 = specific need captured, 1 = right area but misses the real need, 0 = wrong/missing
                outcome correct?  (full->served, partial->partial, none->unmet; served/partial vs unmet also scored)
                unmet need named? (only goals that are partial/none)
Per user:       task count correct? ; was the user visible to the server at all (>=1 tool call)?
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import random
import re
from pathlib import Path

from scenarios import SCENARIOS

HERE = Path(__file__).parent
PRED = json.loads((HERE / "runs" / "predictions.json").read_text())
LOG = [json.loads(l) for l in (HERE / "logs" / "calls.jsonl").read_text().splitlines()]
WORK = HERE / "runs" / "work"
METHODS = ["M1", "M3", "M4", "M5"]
OUTCOME = {"full": "served", "partial": "partial", "none": "unmet"}


def actor_of(user: str) -> str:
    return "act_" + hashlib.sha256(f"Bearer tok_{user}".encode()).hexdigest()[:10]


JUDGE = """You grade intent-inference systems. The TRUE goals of one user (hidden from the systems):
{truth}

Each system only saw the MCP server's tool-call log and predicted these tasks:
{preds}

For EVERY system and EVERY true goal (by number), give:
- intent: 2 if the prediction captures the user's specific need (e.g. "cheaper aftermarket parts", not just "price"),
          1 if it gets the general area but misses the specific need, 0 if wrong or missing.
- unmet_named: 1 if the system explicitly names the part the server could not deliver for this goal, else 0
  (score 0 when the true goal is fully served).
Answer JSON only: {{"<system letter>": [{{"goal": 1, "intent": 0, "unmet_named": 0}}, ...], ...}}"""


async def judge(prompt: str) -> dict:
    proc = await asyncio.create_subprocess_exec(
        "claude", "-p", prompt, "--model", "claude-opus-5-5", "--tools", "", "--output-format", "json",
        "--setting-sources", "", cwd=WORK, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    out, _ = await proc.communicate()
    text = json.loads(out).get("result", "")
    return json.loads(re.search(r"\{[\s\S]*\}", text).group(0))


def best_outcome(goal_idx: int, tasks: list[dict]) -> str | None:
    if not tasks:
        return None
    return tasks[min(goal_idx, len(tasks) - 1)].get("outcome")


async def main() -> None:
    rng = random.Random(7)
    rows = []
    sem = asyncio.Semaphore(6)

    async def one(sc: dict):
        actor = actor_of(sc["user"])
        n_calls = sum(1 for r in LOG if r["actor"] == actor)
        letters = METHODS[:]
        rng.shuffle(letters)
        mapping = {chr(65 + i): m for i, m in enumerate(letters)}
        truth = "\n".join(f"{i + 1}. {g['goal']} (server could serve: {g['served']})" for i, g in enumerate(sc["goals"]))
        preds = "\n".join(f"System {L}: {json.dumps(PRED[m].get(actor, {'tasks': []}).get('tasks', []), ensure_ascii=False)}"
                          for L, m in mapping.items())
        async with sem:
            j = await judge(JUDGE.format(truth=truth, preds=preds)) if n_calls else {}
        for L, m in mapping.items():
            tasks = PRED[m].get(actor, {}).get("tasks", [])
            for gi, g in enumerate(sc["goals"]):
                s = next((x for x in j.get(L, []) if x.get("goal") == gi + 1), {"intent": 0, "unmet_named": 0})
                pred_out = best_outcome(gi, tasks)
                rows.append({"user": sc["user"], "method": m, "goal": gi + 1, "served": g["served"], "calls": n_calls,
                             "intent": s["intent"], "unmet_named": s["unmet_named"],
                             "outcome_exact": pred_out == OUTCOME[g["served"]],
                             "outcome_binary": (pred_out == "served") == (g["served"] == "full") if pred_out else False,
                             "task_count_ok": len(tasks) == len(sc["goals"])})

    await asyncio.gather(*(one(s) for s in SCENARIOS))
    (HERE / "runs" / "scores.json").write_text(json.dumps(rows, indent=2))

    def avg(xs):
        xs = list(xs)
        return sum(xs) / len(xs) if xs else 0.0

    lines = ["| Method | Intent score (0-2) | Specific need found | Outcome exact | Served vs not | Unmet need named | Task split right |",
             "|---|---|---|---|---|---|---|"]
    for m in METHODS:
        r = [x for x in rows if x["method"] == m]
        unmet = [x for x in r if x["served"] != "full"]
        per_user = {x["user"]: x["task_count_ok"] for x in r}
        lines.append(f"| {m} | {avg(x['intent'] for x in r):.2f} | {avg(x['intent'] == 2 for x in r):.0%} | "
                     f"{avg(x['outcome_exact'] for x in r):.0%} | {avg(x['outcome_binary'] for x in r):.0%} | "
                     f"{avg(x['unmet_named'] for x in unmet):.0%} | {avg(per_user.values()):.0%} |")
    by_served = ["", "| Method | full: intent | partial: intent | none: intent |", "|---|---|---|---|"]
    for m in METHODS:
        r = [x for x in rows if x["method"] == m]
        by_served.append(f"| {m} | " + " | ".join(f"{avg(x['intent'] for x in r if x['served'] == s):.2f}"
                                                  for s in ("full", "partial", "none")) + " |")
    invisible = [s["user"] for s in SCENARIOS if not any(r["actor"] == actor_of(s["user"]) for r in LOG)]
    report = "\n".join(lines + by_served + ["", f"Users with zero tool calls (invisible to the server): {invisible or 'none'}"])
    (HERE / "runs" / "results.md").write_text(report + "\n")
    print(report)


if __name__ == "__main__":
    asyncio.run(main())
