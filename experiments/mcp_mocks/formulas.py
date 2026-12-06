"""Research formulas turned into intent/outcome methods, on top of the same passive log.

Statistical (no LLM), trained on DEV = the 4 hand-written mocks, tested on TEST = the 11 LLM-backed mocks:
  F1 Markov success model   (Hassan, Jones & Klinkner, WSDM 2010): first-order Markov chains over abstract actions,
                             one for successful and one for failed sessions; predict by log-likelihood ratio.
  F2 Struggle features      (Hassan, White, Dumais & Wang, WSDM 2014): reformulations (arg added/removed/changed),
                             errors, empty results, turns, dead ends -> logistic regression.
  F3 Good vs bad abandonment (Li et al. 2009; Williams et al. 2016): a session that ends without an action is "good"
                             if the last turn returned a non-empty answer without errors, else "bad".
LLM:
  M7 Inverse planning with a population prior (Baker, Saxe & Tenenbaum 2009; Ramirez & Geffner 2010):
     P(G | trace) ∝ P(trace | G) · P(G); candidates and P(G) come from the whole server population (M6),
     P(trace | G) is judged per candidate ("would a rational assistant pursuing G produce exactly these calls?").
"""

from __future__ import annotations

import asyncio
import json
import math
import os
import re
from collections import Counter, defaultdict
from pathlib import Path

import infer
from infer import emptiness, idle_gap, is_write, llm, short, signals, trace_text

HERE = Path(__file__).parent
SEARCH_ARGS = {"query", "q", "jql", "cql", "sql", "naturalLanguageQuery", "pattern", "searchString", "location"}


def load(suffix: str) -> dict[tuple[str, str], list[dict]]:
    by = defaultdict(list)
    for line in (HERE / "logs" / f"calls{suffix}.jsonl").read_text().splitlines():
        r = json.loads(line)
        by[(r["server"], r["actor"])].append(r)
    for c in by.values():
        c.sort(key=lambda r: r["ts"])
    return by


# ---------------- abstraction shared by F1-F3 ----------------
def symbol(r: dict) -> str:
    if r["error"]:
        return "E"
    if emptiness(r):
        return "Z"
    if is_write(r["tool"]):
        return "W"
    if SEARCH_ARGS & set(r["args"]):
        return "Q"
    return "R"


def symbols(calls: list[dict]) -> list[str]:
    out = ["S"]
    for i, r in enumerate(calls):
        if i and idle_gap(calls[i - 1], r) > 4:
            out.append("P")  # the user wrote again
        out.append(symbol(r))
    return out + ["END"]


def turns(calls: list[dict]) -> list[list[dict]]:
    ts = [[calls[0]]]
    for i in range(1, len(calls)):
        if idle_gap(calls[i - 1], calls[i]) > 4:
            ts.append([])
        ts[-1].append(calls[i])
    return ts


# ---------------- F1 Markov ----------------
class Markov:
    def fit(self, seqs: list[list[str]], ys: list[int]):
        self.counts = {y: Counter() for y in (0, 1)}
        self.ctx = {y: Counter() for y in (0, 1)}
        self.prior = {y: (ys.count(y) + 1) / (len(ys) + 2) for y in (0, 1)}
        self.vocab = {s for q in seqs for s in q}
        for q, y in zip(seqs, ys):
            for a, b in zip(q, q[1:]):
                self.counts[y][(a, b)] += 1
                self.ctx[y][a] += 1
        return self

    def score(self, q: list[str]) -> float:
        """log P(success | seq) - log P(fail | seq)"""
        ll = {}
        V = len(self.vocab) + 1
        for y in (0, 1):
            ll[y] = math.log(self.prior[y]) + sum(math.log((self.counts[y][(a, b)] + 1) / (self.ctx[y][a] + V)) for a, b in zip(q, q[1:]))
        return ll[1] - ll[0]


# ---------------- F2 struggle features + logistic regression ----------------
def features(calls: list[dict]) -> list[float]:
    reform = adds = rems = 0
    for a, b in zip(calls, calls[1:]):
        if a["tool"] == b["tool"] and a["args"] != b["args"]:
            reform += 1
            adds += len(set(b["args"]) - set(a["args"]))
            rems += len(set(a["args"]) - set(b["args"]))
    tt = turns(calls)
    last = tt[-1]
    n = len(calls)
    return [
        math.log1p(n), len(tt) / 3,
        reform / n, adds / n, rems / n,
        sum(1 for r in calls if r["error"]) / n,
        sum(1 for r in calls if emptiness(r)) / n,
        sum(1 for r in calls if is_write(r["tool"]) and not r["error"]) / n,
        float(not any(is_write(r["tool"]) and not r["error"] for r in last)),  # last turn has no action
        float(bool(last[-1]["error"] or emptiness(last[-1]))),  # last call failed/empty
        float(any(isinstance(r.get("result"), dict) and r["result"].get("dropped") for r in calls)),
        len({r["tool"] for r in calls}) / n,
    ]


class Logit:
    def fit(self, X, y, l2=0.01, epochs=4000, lr=0.3):
        d = len(X[0])
        self.w, self.b = [0.0] * d, 0.0
        for _ in range(epochs):
            gw, gb = [0.0] * d, 0.0
            for x, t in zip(X, y):
                p = 1 / (1 + math.exp(-(sum(wi * xi for wi, xi in zip(self.w, x)) + self.b)))
                for i in range(d):
                    gw[i] += (p - t) * x[i]
                gb += p - t
            self.w = [wi - lr * (g / len(X) + l2 * wi) for wi, g in zip(self.w, gw)]
            self.b -= lr * gb / len(X)
        return self

    def score(self, x) -> float:
        return sum(wi * xi for wi, xi in zip(self.w, x)) + self.b


# ---------------- F3 good / bad abandonment ----------------
def f3(calls: list[dict]) -> int:
    last = turns(calls)[-1]
    if any(is_write(r["tool"]) and not r["error"] and not emptiness(r) for r in last):
        return 1
    clean = not any(r["error"] for r in last)
    answered = not emptiness(last[-1]) and not last[-1]["error"]
    return int(clean and answered and len(last) <= 3)  # short, clean, answer-bearing ending = good abandonment


# ---------------- M7 inverse planning with population prior ----------------
M7 = """You do Bayesian goal recognition (inverse planning) on an MCP server's logs: P(G | calls) ∝ P(calls | G) · P(G).
Server: {domain}
Tool catalog:
{catalog}

POPULATION PRIOR. Across all users of this server, a log-only analysis found these goals (count = users showing it):
{prior}

THIS user's tool calls (arguments and results):
{trace}
Signals: {signals}

Steps:
1. Candidates: the population goals above that could fit, plus 2-3 new ones (including goals no tool serves). Assistants
   look things up before saying "I can't", so a lookup with no follow-up action, a workaround write, or proxy/dropped
   arguments are evidence for an unservable goal.
2. For each candidate give prior (from counts; new ones get a small prior) and likelihood = how expected THIS exact sequence
   of calls and arguments is if a competent assistant were pursuing that goal (0-1).
3. Posterior ∝ prior × likelihood. Split into tasks if the user clearly pursued more than one goal.
End with JSON only: {{"candidates": [{{"goal": "...", "prior": 0.0, "likelihood": 0.0}}], "tasks": [{{"intent": "<top goal, specific>",
"outcome": "served|partial|unmet", "unmet_need": "... or null", "confidence": 0.0-1.0}}]}}"""


def prior_text(pop_clusters: list[dict], m6_preds: dict, actors: list[str]) -> str:
    lines = Counter()
    for a in actors:
        for t in (m6_preds.get(a) or {}).get("tasks", []):
            lines[t.get("intent", "")[:140]] += 1
    out = [f"- [served/other] {k} (1)" for k in lines]
    out += [f"- [UNMET] {c.get('need')} ({len(c.get('users', []))})" for c in pop_clusters]
    return "\n".join(out[:60])


async def run_m7(suffix: str, by: dict) -> dict:
    os.environ["SCEN"] = "v2" if suffix else ""
    infer.V2 = bool(suffix)
    cats = await infer.catalogs()
    pop = json.loads((HERE / "runs" / f"population{suffix}.json").read_text())
    preds = json.loads((HERE / "runs" / f"predictions{suffix}.json").read_text())
    per_server = defaultdict(list)
    for (s, a) in load(suffix):  # population prior always uses ALL users of the server
        per_server[s].append(a)
    sem = asyncio.Semaphore(8)
    out = {}

    async def one(s, a, calls):
        p = M7.format(domain=infer.DOMAIN[s], catalog=cats[s], prior=prior_text(pop.get(s, []), preds["M6"], per_server[s]),
                      trace=trace_text(calls, "full"), signals=" | ".join(signals(calls)))
        async with sem:
            out[a] = await llm(p)
        print("M7", a, flush=True)

    await asyncio.gather(*(one(s, a, c) for (s, a), c in by.items()))
    return out


def user_label(real_goals: list[dict]) -> int | None:
    if not real_goals:
        return None
    return int(all(g.get("real_outcome") == "served" for g in real_goals))


def actor_of(user: str) -> str:
    import hashlib
    return "act_" + hashlib.sha256(f"Bearer tok_{user}".encode()).hexdigest()[:10]


async def main():
    real = json.loads((HERE / "runs" / "reality.json").read_text())
    data = {}
    for suf in ("", "_v2"):
        by = load(suf)
        users = {actor_of(u): u for u in real}
        rows = []
        for (s, a), calls in by.items():
            if a in users and user_label(real[users[a]]) is not None:
                rows.append({"server": s, "actor": a, "user": users[a], "calls": calls, "y": user_label(real[users[a]])})
        data[suf] = rows
    dev, test = data[""], data["_v2"]
    print("dev", len(dev), "test", len(test), "served share dev/test",
          round(sum(r["y"] for r in dev) / len(dev), 2), round(sum(r["y"] for r in test) / len(test), 2))

    res = {}
    mk = Markov().fit([symbols(r["calls"]) for r in dev], [r["y"] for r in dev])
    lg = Logit().fit([features(r["calls"]) for r in dev], [r["y"] for r in dev])
    for name, rows in (("dev", dev), ("test", test)):
        for r in rows:
            res.setdefault(r["actor"], {})["F1"] = int(mk.score(symbols(r["calls"])) > 0)
            res[r["actor"]]["F2"] = int(lg.score(features(r["calls"])) > 0)
            res[r["actor"]]["F3"] = f3(r["calls"])
    # leave-one-server-out over all 15 servers (more training data, honest generalization to an unseen server)
    allrows = dev + test
    for s in {r["server"] for r in allrows}:
        tr = [r for r in allrows if r["server"] != s]
        mk_s = Markov().fit([symbols(r["calls"]) for r in tr], [r["y"] for r in tr])
        lg_s = Logit().fit([features(r["calls"]) for r in tr], [r["y"] for r in tr])
        for r in allrows:
            if r["server"] == s:
                res[r["actor"]]["F1_loso"] = int(mk_s.score(symbols(r["calls"])) > 0)
                res[r["actor"]]["F2_loso"] = int(lg_s.score(features(r["calls"])) > 0)
    # what the Markov chain learned: most discriminative transitions
    V = len(mk.vocab) + 1
    trans = sorted({k for y in (0, 1) for k in mk.counts[y]},
                   key=lambda k: -abs(math.log((mk.counts[1][k] + 1) / (mk.ctx[1][k[0]] + V)) - math.log((mk.counts[0][k] + 1) / (mk.ctx[0][k[0]] + V))))
    learned = [f"{a}->{b}: success {mk.counts[1][(a, b)]}, fail {mk.counts[0][(a, b)]}" for a, b in trans[:10]]
    names = ["log calls", "turns", "reformulations", "args added", "args removed", "errors", "empty", "writes",
             "last turn no action", "last call failed/empty", "dropped filters", "tool diversity"]
    weights = sorted(zip(names, lg.w), key=lambda x: -abs(x[1]))
    prev = HERE / "runs" / "formulas.json"
    m7 = json.loads(prev.read_text())["m7"] if prev.exists() else {}
    for suf in ("", "_v2"):
        by = {k: v for k, v in load(suf).items() if not (m7.get(k[1]) or {}).get("tasks")}
        if by:
            m7.update(await run_m7(suf, by))
    (HERE / "runs" / "formulas.json").write_text(json.dumps(
        {"stat": res, "m7": m7, "markov_top_transitions": learned, "logit_weights": weights,
         "labels": {r["actor"]: r["y"] for r in allrows}, "split": {r["actor"]: ("dev" if r in dev else "test") for r in allrows}},
        indent=1, ensure_ascii=False))
    print("\n".join(learned))
    print(weights)


if __name__ == "__main__":
    asyncio.run(main())
