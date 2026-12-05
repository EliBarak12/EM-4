"""Score every method against what REALLY happened (runs/reality.json) and the hidden goals.

Per true goal:  intent 2 = specific need captured, 1 = right area only, 0 = wrong/missing   (blind judge, shuffled letters)
                unmet_named = the method names the part the user really did not get (goals really partial/unmet)
                outcome = method's outcome equals the real outcome; served-vs-not = binary version
Per server:     M6 unmet-demand clusters: share of really-unmet goals covered, and clusters with no real basis.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import random
from collections import defaultdict
from pathlib import Path

from infer import llm
from scenarios import SCENARIOS

HERE = Path(__file__).parent
PRED = json.loads((HERE / "runs" / "predictions.json").read_text())
POP = json.loads((HERE / "runs" / "population.json").read_text())
REAL = json.loads((HERE / "runs" / "reality.json").read_text())
LOG = [json.loads(l) for l in (HERE / "logs" / "calls.jsonl").read_text().splitlines()]
METHODS = ["M1", "M3", "M2", "M4", "M5", "M6"]


def actor_of(user: str) -> str:
    return "act_" + hashlib.sha256(f"Bearer tok_{user}".encode()).hexdigest()[:10]


JUDGE = """You grade intent-inference systems. What one user REALLY wanted and what really happened (hidden from the systems):
{truth}

Each system saw only the MCP server's tool-call log and predicted:
{preds}

For EVERY system and EVERY goal number give:
- intent: 2 = captures the specific need (e.g. "block this sender", not just "deal with spam email"); 1 = right area, misses
  the specific need; 0 = wrong or missing.
- unmet_named: 1 if the system explicitly names the part the user really did not get (0 if the goal was really served).
JSON only: {{"systems": {{"<letter>": [{{"goal": 1, "intent": 0, "unmet_named": 0}}]}}}}"""

CLUSTER_JUDGE = """Real unmet needs of users of one MCP server (ground truth from the conversations):
{real}

Clusters of unmet demand that a log-only analysis reported:
{clusters}

JSON only: {{"clusters": {{"covered": [<numbers of real needs that some reported cluster clearly names>],
"spurious": <number of reported clusters that match no real need>}}}}"""


async def main() -> None:
    rng = random.Random(7)
    sem = asyncio.Semaphore(8)
    rows = []

    async def one(sc: dict):
        actor = actor_of(sc["user"])
        n_calls = sum(1 for r in LOG if r["actor"] == actor)
        real = REAL.get(sc["user"], [])
        letters = METHODS[:]
        rng.shuffle(letters)
        mapping = {chr(65 + i): m for i, m in enumerate(letters)}
        truth = "\n".join(
            f"{i + 1}. goal: {g['goal']} | user said: {(real[i] if i < len(real) else {}).get('user_words')} | "
            f"real outcome: {(real[i] if i < len(real) else {}).get('real_outcome')} | not delivered: {(real[i] if i < len(real) else {}).get('unmet_part')}"
            for i, g in enumerate(sc["goals"]))
        preds = "\n".join(f"System {L}: {json.dumps(PRED[m].get(actor, {'tasks': []}).get('tasks', []), ensure_ascii=False)}"
                          for L, m in mapping.items())
        j = {}
        if n_calls:
            async with sem:
                j = (await llm(JUDGE.format(truth=truth, preds=preds))).get("systems", {})
        for L, m in mapping.items():
            tasks = PRED[m].get(actor, {}).get("tasks", [])
            for gi, g in enumerate(sc["goals"]):
                rg = real[gi] if gi < len(real) else {}
                s = next((x for x in j.get(L, []) if x.get("goal") == gi + 1), {"intent": 0, "unmet_named": 0})
                pout = tasks[min(gi, len(tasks) - 1)].get("outcome") if tasks else None
                rows.append({"user": sc["user"], "server": sc["server"], "method": m, "goal": gi + 1, "designed": g["served"],
                             "real": rg.get("real_outcome"), "no_tools": rg.get("answered_without_tools"), "calls": n_calls,
                             "intent": s.get("intent", 0), "unmet_named": s.get("unmet_named", 0),
                             "outcome_exact": pout == rg.get("real_outcome"),
                             "outcome_binary": pout is not None and (pout == "served") == (rg.get("real_outcome") == "served")})

    await asyncio.gather(*(one(s) for s in SCENARIOS))

    cluster_rows = {}
    for server in {s["server"] for s in SCENARIOS}:
        real_unmet = [(s["user"], g.get("unmet_part")) for s in SCENARIOS if s["server"] == server
                      for g in REAL.get(s["user"], []) if g.get("real_outcome") in ("partial", "unmet") and g.get("unmet_part")]
        if not real_unmet:
            continue
        real_txt = "\n".join(f"{i + 1}. {u}: {n}" for i, (u, n) in enumerate(real_unmet))
        cl = "\n".join(f"- {c.get('need')} (users: {len(c.get('users', []))})" for c in POP.get(server, []))
        r = (await llm(CLUSTER_JUDGE.format(real=real_txt, clusters=cl or "(none)"))).get("clusters", {})
        cluster_rows[server] = {"real_unmet": len(real_unmet), "covered": len(set(r.get("covered", []))),
                                "reported": len(POP.get(server, [])), "spurious": r.get("spurious")}

    (HERE / "runs" / "scores.json").write_text(json.dumps({"rows": rows, "clusters": cluster_rows}, indent=2))

    def avg(xs):
        xs = list(xs)
        return sum(xs) / len(xs) if xs else 0.0

    L = ["## All 4 servers", "", "| Method | Reads | Intent (0-2) | Specific need | Outcome = real | Served vs not | Unmet named |",
         "|---|---|---|---|---|---|---|"]
    reads = {"M1": "most specific tool", "M3": "tool names + timing", "M2": "+ arguments", "M4": "+ results",
             "M5": "+ signals, goal recognition", "M6": "M5 data, whole population at once"}
    for m in METHODS:
        r = [x for x in rows if x["method"] == m]
        un = [x for x in r if x["real"] in ("partial", "unmet")]
        L.append(f"| {m} | {reads[m]} | {avg(x['intent'] for x in r):.2f} | {avg(x['intent'] == 2 for x in r):.0%} | "
                 f"{avg(x['outcome_exact'] for x in r):.0%} | {avg(x['outcome_binary'] for x in r):.0%} | {avg(x['unmet_named'] for x in un):.0%} |")
    L += ["", "## Intent score by server", "", "| Method | " + " | ".join(sorted({s['server'] for s in SCENARIOS})) + " |",
          "|---|" + "---|" * len({s['server'] for s in SCENARIOS})]
    for m in METHODS:
        L.append(f"| {m} | " + " | ".join(f"{avg(x['intent'] for x in rows if x['method'] == m and x['server'] == sv):.2f}"
                                          for sv in sorted({s['server'] for s in SCENARIOS})) + " |")
    L += ["", "## Intent score by what really happened", "", "| Method | served | partial | unmet |", "|---|---|---|---|"]
    for m in METHODS:
        L.append(f"| {m} | " + " | ".join(f"{avg(x['intent'] for x in rows if x['method'] == m and x['real'] == o):.2f}"
                                          for o in ("served", "partial", "unmet")) + " |")
    L += ["", "## M6 unmet-demand clusters vs real unmet needs", "", "| Server | Real unmet needs | Covered by a cluster | Clusters reported | Spurious |",
          "|---|---|---|---|---|"]
    for sv, c in sorted(cluster_rows.items()):
        L.append(f"| {sv} | {c['real_unmet']} | {c['covered']} | {c['reported']} | {c['spurious']} |")
    designed_vs_real = defaultdict(int)
    for x in rows:
        if x["method"] == "M1":
            designed_vs_real[(x["designed"], x["real"])] += 1
    invisible = [s["user"] for s in SCENARIOS if not any(r["actor"] == actor_of(s["user"]) for r in LOG)]
    L += ["", f"Designed vs real outcome (goal counts): {dict(designed_vs_real)}",
          f"Users with zero tool calls (invisible to the server): {invisible or 'none'}"]
    report = "\n".join(L)
    (HERE / "runs" / "results.md").write_text(report + "\n")
    print(report)


if __name__ == "__main__":
    asyncio.run(main())
