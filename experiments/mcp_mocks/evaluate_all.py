"""Evaluate all methods on DEV (4 hand-written mocks) and TEST (11 LLM-backed mocks of real servers).

Intent: blind LLM judge (methods shuffled) vs what really happened.  Outcome: user-level "everything served" vs not,
accuracy and balanced accuracy (classes are unbalanced).  Unmet: does the method name the part the user didn't get.
"""

from __future__ import annotations

import asyncio
import json
import random
from collections import defaultdict
from pathlib import Path

from formulas import actor_of
from infer import llm
from scenarios import SCENARIOS as S1
from scenarios_v2 import SCENARIOS as S2

HERE = Path(__file__).parent
REAL = json.loads((HERE / "runs" / "reality.json").read_text())
FORM = json.loads((HERE / "runs" / "formulas.json").read_text())
PRED = {"": json.loads((HERE / "runs" / "predictions.json").read_text()),
        "_v2": json.loads((HERE / "runs" / "predictions_v2.json").read_text())}
for suf in PRED:
    PRED[suf]["M7"] = {a: v for a, v in FORM["m7"].items()}
LLM_METHODS = ["M2", "M4", "M5", "M6", "M7"]
JUDGE = """You grade intent-inference systems. What one user REALLY wanted and what really happened (hidden from the systems):
{truth}

Each system saw only the MCP server's tool-call log and predicted:
{preds}

For EVERY system and EVERY goal number give:
- intent: 2 = captures the specific need; 1 = right area, misses the specific need; 0 = wrong or missing.
- unmet_named: 1 if the system explicitly names the part the user really did not get (0 if the goal was really served).
JSON only: {{"systems": {{"<letter>": [{{"goal": 1, "intent": 0, "unmet_named": 0}}]}}}}"""


def all_served(tasks):
    return int(bool(tasks) and all(t.get("outcome") == "served" for t in tasks))


async def main():
    rng = random.Random(11)
    sem = asyncio.Semaphore(8)
    rows, outc = [], []

    async def one(sc, suf, split):
        a = actor_of(sc["user"])
        real = REAL.get(sc["user"], [])
        if not real or a not in FORM["labels"]:
            return
        letters = LLM_METHODS[:]
        rng.shuffle(letters)
        mp = {chr(65 + i): m for i, m in enumerate(letters)}
        truth = "\n".join(f"{i + 1}. goal: {g['goal']} | user said: {(real[i] if i < len(real) else {}).get('user_words')} | real outcome: "
                          f"{(real[i] if i < len(real) else {}).get('real_outcome')} | not delivered: {(real[i] if i < len(real) else {}).get('unmet_part')}"
                          for i, g in enumerate(sc["goals"]))
        preds = "\n".join(f"System {L}: {json.dumps(PRED[suf][m].get(a, {}).get('tasks', []), ensure_ascii=False)}" for L, m in mp.items())
        async with sem:
            j = (await llm(JUDGE.format(truth=truth, preds=preds))).get("systems", {})
        for L, m in mp.items():
            for gi, g in enumerate(sc["goals"]):
                rg = real[gi] if gi < len(real) else {}
                s = next((x for x in j.get(L, []) if x.get("goal") == gi + 1), {})
                rows.append({"split": split, "server": sc["server"], "user": sc["user"], "method": m, "real": rg.get("real_outcome"),
                             "intent": s.get("intent", 0), "unmet_named": s.get("unmet_named", 0)})
        y = FORM["labels"][a]
        o = {"split": split, "server": sc["server"], "user": sc["user"], "y": y}
        for m in ["M1"] + LLM_METHODS:
            o[m] = all_served(PRED[suf][m].get(a, {}).get("tasks", []))
        o.update(FORM["stat"].get(a, {}))
        outc.append(o)

    await asyncio.gather(*[one(s, "", "dev") for s in S1] + [one(s, "_v2", "test") for s in S2])
    (HERE / "runs" / "scores_all.json").write_text(json.dumps({"intent": rows, "outcome": outc}, indent=1))

    avg = lambda xs: (sum(xs) / len(xs)) if xs else float("nan")
    L = ["## Intent (LLM methods), blind judge vs what really happened", "",
         "| Method | DEV intent | DEV specific | TEST intent | TEST specific | TEST unmet named |", "|---|---|---|---|---|---|"]
    for m in LLM_METHODS:
        d = [r for r in rows if r["method"] == m and r["split"] == "dev"]
        t = [r for r in rows if r["method"] == m and r["split"] == "test"]
        tu = [r for r in t if r["real"] in ("partial", "unmet")]
        L.append(f"| {m} | {avg([r['intent'] for r in d]):.2f} | {avg([r['intent'] == 2 for r in d]):.0%} | "
                 f"{avg([r['intent'] for r in t]):.2f} | {avg([r['intent'] == 2 for r in t]):.0%} | {avg([r['unmet_named'] for r in tu]):.0%} |")
    L += ["", "## Outcome: was the user fully served? (user level)", "",
          "| Method | DEV acc | DEV bal.acc | TEST acc | TEST bal.acc |", "|---|---|---|---|---|"]

    def bal(rs, m):
        pos = [r for r in rs if r["y"] == 1 and m in r]
        neg = [r for r in rs if r["y"] == 0 and m in r]
        tpr = avg([r[m] == 1 for r in pos]) if pos else 0
        tnr = avg([r[m] == 0 for r in neg]) if neg else 0
        return (tpr + tnr) / 2

    for m in ["M1", "M2", "M4", "M5", "M6", "M7", "F1", "F2", "F3", "F1_loso", "F2_loso"]:
        d = [r for r in outc if r["split"] == "dev" and m in r]
        t = [r for r in outc if r["split"] == "test" and m in r]
        L.append(f"| {m} | {avg([r[m] == r['y'] for r in d]):.0%} | {bal(d, m):.0%} | {avg([r[m] == r['y'] for r in t]):.0%} | {bal(t, m):.0%} |")
    base = [r for r in outc if r["split"] == "test"]
    L += [f"", f"Test users: {len(base)}, fully served: {sum(r['y'] for r in base)} (always-'not served' baseline acc "
          f"{1 - avg([r['y'] for r in base]):.0%}, bal.acc 50%)"]
    L += ["", "## TEST intent by server (M7)", "", "| server | M5 | M7 |", "|---|---|---|"]
    for sv in sorted({r["server"] for r in rows if r["split"] == "test"}):
        L.append(f"| {sv} | " + " | ".join(f"{avg([r['intent'] for r in rows if r['server'] == sv and r['method'] == m]):.2f}" for m in ("M5", "M7")) + " |")
    L += ["", "Markov top transitions (dev):", *[f"- {x}" for x in FORM["markov_top_transitions"]],
          "", "Logistic weights (dev): " + ", ".join(f"{n} {w:+.2f}" for n, w in FORM["logit_weights"])]
    rep = "\n".join(L)
    (HERE / "runs" / "results_all.md").write_text(rep + "\n")
    print(rep)


if __name__ == "__main__":
    asyncio.run(main())
