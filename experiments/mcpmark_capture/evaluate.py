"""Score the formulas against ground truth the formulas never saw.

Intent truth  = the MCPMark task description (what the user actually asked).
Outcome truth = MCPMark's verify.py on the final server state (pass / fail).

A blind judge (different, stronger model) gets the task description and the six reconstructions in shuffled order,
lists the description's requirements and marks which ones each reconstruction recovered.

  python evaluate.py   -> runs/judged.json, runs/results.md
"""
from __future__ import annotations

import asyncio
import json
import math
import os
import random
from pathlib import Path

from infer import FORMULAS, RUNS, llm

JUDGE = os.environ.get("JUDGE_MODEL", "claude-opus-5-5")

JPROMPT = """You grade reconstructions of a user's request. The TRUE request:
<<<
{truth}
>>>
Reconstructions (made by systems that only saw server logs), in random order:
{cands}

1. List the concrete requirements of the TRUE request (each separately checkable thing asked for: objects, values,
   output names/locations, constraints). At most 12; merge trivial ones.
2. For each reconstruction, list the numbers of the requirements it states correctly (a vague mention of the domain does
   not count; wrong values do not count), and give a score:
   0 = wrong task, 1 = right domain/object only, 2 = right task but key specifics missing or wrong,
   3 = right task with most key specifics.
Return ONLY JSON: {{"result": {{"requirements": ["..."], "scores": {{"A": {{"hit": [1, 3], "score": 2}}, ...}}}}}}"""


async def judge(rec: dict, pred: dict, sem) -> dict:
    keys = list(FORMULAS)
    random.Random(rec["id"]).shuffle(keys)
    labels = {chr(65 + i): f for i, f in enumerate(keys)}
    cands = "\n".join(f"{L}: {pred['formulas'][f].get('intent', '(none)')}" for L, f in labels.items())
    truth = rec["prompt"].split("\n\nThe files are in the directory:")[0]
    async with sem:
        r = await llm(JPROMPT.format(truth=truth[:12000], cands=cands), model=JUDGE)
    res = r.get("result", {})
    k = max(1, len(res.get("requirements", [])))
    out = {}
    for L, f in labels.items():
        s = (res.get("scores") or {}).get(L, {})
        out[f] = {"score": s.get("score"), "recall": len(set(s.get("hit") or [])) / k}
    return {"n_req": k, "by_formula": out}


def auc(scores: list[float], labels: list[bool]) -> float:
    pos = [s for s, l in zip(scores, labels) if l]
    neg = [s for s, l in zip(scores, labels) if not l]
    if not pos or not neg:
        return float("nan")
    return sum((p > n) + 0.5 * (p == n) for p in pos for n in neg) / (len(pos) * len(neg))


def bal_acc(pred: list[bool], labels: list[bool]) -> float:
    tp = sum(p and l for p, l in zip(pred, labels)); tn = sum(not p and not l for p, l in zip(pred, labels))
    P = sum(labels); N = len(labels) - P
    return 0.5 * ((tp / P if P else 0) + (tn / N if N else 0))


def logit_loo(X: list[list[float]], y: list[bool]) -> list[float]:
    """Leave-one-out logistic regression on cheap telemetry features (no LLM)."""
    def fit(Xs, ys):
        w = [0.0] * (len(Xs[0]) + 1)
        for _ in range(3000):
            g = [0.0] * len(w)
            for x, t in zip(Xs, ys):
                z = w[0] + sum(a * b for a, b in zip(w[1:], x)); p = 1 / (1 + math.exp(-max(-30, min(30, z))))
                e = p - t; g[0] += e
                for j, v in enumerate(x): g[j + 1] += e * v
            w = [wi - 0.1 * (gi / len(Xs) + 0.01 * wi * (i > 0)) for i, (wi, gi) in enumerate(zip(w, g))]
        return w
    out = []
    for i in range(len(X)):
        w = fit(X[:i] + X[i + 1:], y[:i] + y[i + 1:])
        z = w[0] + sum(a * b for a, b in zip(w[1:], X[i])); out.append(1 / (1 + math.exp(-z)))
    return out


def feats(f: dict) -> list[float]:
    return [f["err_rate"], float(f["last_error"]), float(f["verified_after_write"]), math.log1p(f["n"]),
            math.log1p(f["writes"]), float(f["retries"] > 0), math.log1p(f["result_tokens"]) / 10]


async def main():
    recs = {p.stem: json.loads(p.read_text()) for p in (RUNS / "transcripts").glob("*.json")}
    preds = json.loads((RUNS / "predictions.json").read_text())
    jpath = RUNS / "judged.json"
    judged = json.loads(jpath.read_text()) if jpath.exists() else {}
    sem = asyncio.Semaphore(int(os.environ.get("PAR", "8")))
    todo = [t for t in preds if t not in judged]
    for t, j in zip(todo, await asyncio.gather(*(judge(recs[t], preds[t], sem) for t in todo))):
        judged[t] = j
    jpath.write_text(json.dumps(judged, indent=1))

    tids = sorted(t for t in preds if t in recs and preds[t]["n_calls"] > 0)
    y = [recs[t]["verify_pass"] for t in tids]
    L = [f"# Experiment 4 results: real MCP servers (MCPMark) behind mcp-capture\n",
         f"Tasks: {len(tids)} ({sum(t.startswith('fi') for t in tids)} filesystem, {sum(t.startswith('po') for t in tids)} postgres). "
         f"verify.py pass: {sum(y)}/{len(y)}. Tool calls captured: {sum(preds[t]['n_calls'] for t in tids)}.\n",
         "## Intent: how much of the real request each formula recovers (blind judge vs task description)\n",
         "| formula | captured fields used | requirement recall | score 0-3 | score>=2 (right task) | score=3 (specific) | infer cost/session |",
         "|---|---|---|---|---|---|---|"]
    fields = {"I1_names": "tool names", "I2_args": "names+args", "I3_full": "names+args+results",
              "I4_effects": "writes full, reads brief", "I5_steps": "names+args+results", "I6_goalrec": "+ tool catalog", "I7_goalrec_effects": "catalog + writes full, reads brief"}
    for f in FORMULAS:
        rs = [judged[t]["by_formula"][f] for t in tids if t in judged]
        sc = [r["score"] for r in rs if isinstance(r["score"], (int, float))]
        cost = [preds[t]["formulas"][f].get("_cost") or 0 for t in tids]
        L.append(f"| {f} | {fields[f]} | {sum(r['recall'] for r in rs) / len(rs):.0%} | {sum(sc) / len(sc):.2f} | "
                 f"{sum(s >= 2 for s in sc) / len(sc):.0%} | {sum(s == 3 for s in sc) / len(sc):.0%} | ${sum(cost) / len(cost):.3f} |")
    groups = {"filesystem": lambda t: t.startswith("fi"), "postgres": lambda t: t.startswith("po"),
              "assistant Sonnet": lambda t: "~" not in t, "assistant Haiku": lambda t: "~haiku" in t,
              "task passed": lambda t: recs[t]["verify_pass"], "task failed": lambda t: not recs[t]["verify_pass"]}
    L += ["\nRequirement recall by slice:\n", "| slice | n | " + " | ".join(FORMULAS) + " |", "|---|---" + "|---" * len(FORMULAS) + "|"]
    for g, fn in groups.items():
        sub = [t for t in tids if fn(t) and t in judged]
        L.append(f"| {g} | {len(sub)} | " + " | ".join(
            f"{sum(judged[t]['by_formula'][f]['recall'] for t in sub) / len(sub):.0%}" for f in FORMULAS) + " |")

    L += ["\n## Outcome: did the session achieve the request? (truth = verify.py)\n",
          "| predictor | balanced acc | AUC | needs |", "|---|---|---|---|"]
    rows = []
    for f in FORMULAS:
        p = [float(preds[t]["formulas"][f].get("p_success") or 0.5) for t in tids]
        rows.append((f"{f} (LLM)", bal_acc([x >= 0.5 for x in p], y), auc(p, y), "LLM over captured rows"))
    F = [preds[t]["features"] for t in tids]
    rows.append(("no error in session", bal_acc([f["err_rate"] == 0 for f in F], y), auc([-f["err_rate"] for f in F], y), "is_error"))
    rows.append(("read-after-last-write (self-check)", bal_acc([f["verified_after_write"] for f in F], y),
                 auc([float(f["verified_after_write"]) for f in F], y), "tool names + write classification"))
    rows.append(("fewer calls", bal_acc([f["n"] <= sorted(x["n"] for x in F)[len(F) // 2] for f in F], y), auc([-f["n"] for f in F], y), "count"))
    lo = logit_loo([feats(f) for f in F], y)
    rows.append(("logistic on 7 cheap features (LOO)", bal_acc([x >= 0.5 for x in lo], y), auc(lo, y), "no LLM"))
    best_llm = max(FORMULAS, key=lambda f: auc([float(preds[t]["formulas"][f].get("p_success") or 0.5) for t in tids], y))
    ens = [0.5 * float(preds[t]["formulas"][best_llm].get("p_success") or 0.5) + 0.5 * q for t, q in zip(tids, lo)]
    rows.append((f"ensemble {best_llm} + logistic", bal_acc([x >= 0.5 for x in ens], y), auc(ens, y), "both"))
    for name, ba, a, need in rows:
        L.append(f"| {name} | {ba:.0%} | {a:.2f} | {need} |")
    (RUNS / "results.md").write_text("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    asyncio.run(main())
