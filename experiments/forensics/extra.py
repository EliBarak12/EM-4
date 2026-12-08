"""More facts the capture reveals without being told (Experiment 4 sessions, real MCPMark servers, Postgres capture DB).

A. Which AI model is behind the client?  Same 50 tasks run by Sonnet and by Haiku; can the server tell them apart from
   timing and call style alone? (Fingerprinting from action traces; cf. LLM traffic fingerprinting literature.)
B. Process mining of the call order: directly-follows graph, Heuristics-Miner dependency measure
   (|a>b|-|b>a|)/(|a>b|+|b>a|+1), loops and error->retry chains, and which patterns go with failed tasks (truth=verify.py).

  python extra.py -> runs/extra.md
"""
from __future__ import annotations

import hashlib
import json
import math
import statistics as st
import sys
from collections import Counter, defaultdict
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

HERE = Path(__file__).parent
EXP4 = HERE.parent / "mcpmark_capture"
sys.path.insert(0, str(EXP4))
from infer import actor_of, is_write  # noqa: E402
from segment import logistic, predict  # noqa: E402

DSN = "postgresql://postgres:postgres@localhost/mcp_capture"


def load():
    recs = {p.stem: json.loads(p.read_text()) for p in (EXP4 / "runs/transcripts").glob("*.json")}
    out = {}
    with psycopg.connect(DSN, row_factory=dict_row) as con:
        for tid, r in recs.items():
            calls = con.execute(
                """select gen_ai_tool_name tool, tool_arguments args, is_error, duration_ms, ts_start, ts_end,
                          arguments_tokens, result_tokens from mcp_events
                   where tenant='mcpmark' and actor_id=%s and mcp_method_name='tools/call' order by ts_start""",
                (actor_of(tid),)).fetchall()
            out[tid] = {"rec": r, "calls": calls}
    return out


def session_features(calls):
    gaps, par = [], 0
    for a, b in zip(calls, calls[1:]):
        g = (b["ts_start"] - a["ts_end"]).total_seconds()
        gaps.append(max(0.0, g))
        par += g < 0.3
    n = len(calls)
    dur = (calls[-1]["ts_end"] - calls[0]["ts_start"]).total_seconds() if calls else 0
    tools = Counter(c["tool"] for c in calls)
    return {
        # timing
        "med_gap": math.log1p(st.median(gaps)) if gaps else 0, "p90_gap": math.log1p(sorted(gaps)[int(0.9 * len(gaps))]) if gaps else 0,
        "parallel": par / max(1, n - 1), "dur": math.log1p(dur),
        # style
        "n": math.log1p(n), "arg_tok": math.log1p(st.mean(c["arguments_tokens"] or 0 for c in calls)) if calls else 0,
        "res_tok": math.log1p(sum(c["result_tokens"] or 0 for c in calls)), "err": sum(c["is_error"] for c in calls) / max(1, n),
        "distinct": len(tools) / max(1, n), "multi_read": tools.get("read_multiple_files", 0) / max(1, n),
        "writes": sum(is_write(c) for c in calls) / max(1, n),
    }


TIME = ["med_gap", "p90_gap", "parallel", "dur"]
STYLE = ["n", "arg_tok", "res_tok", "err", "distinct", "multi_read", "writes"]


def model_fingerprint(D):
    tids = sorted(D)
    base = sorted({t.split("~")[0] for t in tids})
    F = {t: session_features(D[t]["calls"]) for t in tids if D[t]["calls"]}
    y = {t: float("~haiku" in t) for t in F}
    rows = []
    for name, cols in (("timing only", TIME), ("call style only", STYLE), ("timing + style", TIME + STYLE)):
        mu = {c: st.mean(F[t][c] for t in F) for c in cols}
        sd = {c: (st.pstdev(F[t][c] for t in F) or 1) for c in cols}
        z = lambda t: [(F[t][c] - mu[c]) / sd[c] for c in cols]
        correct = 0; total = 0; pair_ok = 0; pairs = 0
        for b in base:  # leave-one-TASK-out: both runs of the task are held out together
            test = [t for t in F if t.split("~")[0] == b]
            train = [t for t in F if t.split("~")[0] != b]
            w = logistic([z(t) for t in train], [y[t] for t in train], l2=0.05)
            ps = {t: predict(w, z(t)) for t in test}
            for t, p in ps.items():
                correct += (p >= 0.5) == bool(y[t]); total += 1
            if len(ps) == 2:  # paired: which of the two runs is Haiku?
                h = [t for t in ps if y[t]][0]; s = [t for t in ps if not y[t]][0]
                pair_ok += ps[h] > ps[s]; pairs += 1
        rows.append((name, correct / total, pair_ok / max(1, pairs)))
    means = {c: (st.mean(F[t][c] for t in F if y[t]), st.mean(F[t][c] for t in F if not y[t])) for c in TIME + STYLE}
    return rows, means


def process_mining(D):
    dfg, starts = Counter(), Counter()
    sym = lambda c: c["tool"] + ("!" if c["is_error"] else "")
    traces = {t: [sym(c) for c in d["calls"]] for t, d in D.items() if d["calls"]}
    for tr in traces.values():
        starts[tr[0]] += 1
        for a, b in zip(tr, tr[1:]):
            dfg[(a, b)] += 1
    dep = {(a, b): (n - dfg.get((b, a), 0)) / (n + dfg.get((b, a), 0) + 1) for (a, b), n in dfg.items() if a != b}
    loops = {a: n / (n + 1) for (a, b), n in dfg.items() if a == b}  # length-1 loop measure |a>a|/(|a>a|+1)
    # patterns vs outcome
    passed = {t for t in traces if D[t]["rec"]["verify_pass"]}
    def has(tr, pat):
        return any(tuple(tr[i:i + len(pat)]) == pat for i in range(len(tr) - len(pat) + 1))
    pats = Counter()
    for tr in traces.values():
        seen = set()
        for k in (1, 2):
            for i in range(len(tr) - k + 1):
                seen.add(tuple(tr[i:i + k]))
        pats.update(seen)
    base_fail = 1 - len(passed) / len(traces)
    lift = []
    for p, n in pats.items():
        if n < 5:
            continue
        with_p = [t for t in traces if has(traces[t], p)]
        fail = sum(t not in passed for t in with_p) / len(with_p)
        lift.append((fail / base_fail if base_fail else 0, fail, n, p))
    lift.sort(reverse=True)
    # error -> retry chains
    retry = Counter()
    for tr in traces.values():
        for a, b in zip(tr, tr[1:]):
            if a.endswith("!"):
                retry["same tool again" if b.rstrip("!") == a.rstrip("!") else "different tool"] += 1
    return dfg, dep, loops, lift, base_fail, retry, traces, passed


def main():
    D = load()
    rows, means = model_fingerprint(D)
    L = ["# What else the capture reveals (Experiment 4: 100 real MCPMark sessions)\n",
         "## A. Which model is the client running? (Sonnet vs Haiku, same 50 tasks, leave-one-task-out)\n",
         "| features | accuracy per session | paired: picks the Haiku run of the two |", "|---|---|---|"]
    for name, acc, pair in rows:
        L.append(f"| {name} | {acc:.0%} | {pair:.0%} |")
    L += ["\nMeans (Haiku vs Sonnet), log-scaled where noted:\n", "| feature | Haiku | Sonnet |", "|---|---|---|"]
    for c, (h, s) in means.items():
        L.append(f"| {c} | {h:.2f} | {s:.2f} |")
    dfg, dep, loops, lift, base_fail, retry, traces, passed = process_mining(D)
    L += ["\n## B. Process mining of call order\n", "Strongest dependencies (Heuristics Miner, count >= 5):\n",
          "| a -> b | count | dependency |", "|---|---|---|"]
    for (a, b), d in sorted(dep.items(), key=lambda x: (-x[1], -dfg[x[0]]))[:40]:
        if dfg[(a, b)] >= 5 and len(L) < 60:
            L.append(f"| {a} -> {b} | {dfg[(a, b)]} | {d:.2f} |")
    L += ["\nSelf-loops (same tool repeatedly):\n", "| tool | a->a count | loop measure |", "|---|---|---|"]
    for a, m in sorted(loops.items(), key=lambda x: -dfg[(x[0], x[0])])[:8]:
        L.append(f"| {a} | {dfg[(a, a)]} | {m:.2f} |")
    L += [f"\nAfter an error the assistant called: {dict(retry)}\n",
          f"\nPatterns that go with FAILED tasks (base failure rate {base_fail:.0%}; '!' = call returned an error):\n",
          "| pattern | sessions | failure rate | lift |", "|---|---|---|---|"]
    for lf, fail, n, p in lift[:10]:
        L.append(f"| {' -> '.join(p)} | {n} | {fail:.0%} | {lf:.1f}x |")
    (HERE / "runs/extra.md").write_text("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
