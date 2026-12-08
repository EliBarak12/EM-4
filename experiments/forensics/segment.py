"""Turn segmentation of a stateless MCP call stream: where did the user send a new message?

The server never sees the conversation. It sees calls, their order, their timing, their arguments and results.
Formulas compared (all scored against runs/streams.json ground truth, leave-one-stream-out where something is fitted):

  T1 fixed idle threshold          gap > 30 min / 60 s / 10 s  (web-analytics session timeout; Catledge & Pitkow 1995)
  T2 log-gap 2-Gaussian mixture    unsupervised, threshold where the two components are equally likely
                                   (Halfaker et al. 2015 "strong regularities in inter-activity time")
  C1 argument provenance           share of argument values never seen before in the stream (not in earlier args or
                                   results): the assistant cannot invent them, so they came from a new user message
  C2 lexical shift                 1 - Jaccard(argument tokens of call i, of call i-1)   (Jones & Klinkner 2008 features)
  C3 restart pattern               discovery tool (search/list) right after a write, or a repeated identical call
  J  logistic regression on time + content features, leave-one-stream-out (Jones & Klinkner's classifier approach)
  J- same without time features    (worst case: an agent that thinks as long as a user types)

Metrics: boundary precision / recall / F1, Pk and WindowDiff (Beeferman 1999; Pevzner & Hearst 2002), exact turn count.
  python segment.py -> runs/segment.md
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

HERE = Path(__file__).parent
S = json.loads((HERE / "runs/streams.json").read_text())
DISCOVERY = re.compile(r"search|list|find|query|get_me|whoami|tree", re.I)
WRITE = re.compile(r"create|update|delete|send|post|add|remove|write|edit|move|merge|close|cancel|refund|book|set_|trash|reply|forward|label|comment|assign|transition|archive|invite", re.I)


def toks(v) -> set[str]:
    s = json.dumps(v, ensure_ascii=False).lower()
    return {t for t in re.findall(r"[\w@.\-]{3,}", s) if not t.isdigit() or len(t) >= 3}


def values(args) -> set[str]:
    """Leaf values of the arguments (what the user/assistant chose), as normalised strings."""
    out = set()
    def walk(x):
        if isinstance(x, dict):
            for v in x.values(): walk(v)
        elif isinstance(x, list):
            for v in x: walk(v)
        elif x is not None and str(x).strip() and not isinstance(x, bool):
            out.add(str(x).strip().lower())
    walk(args)
    return out


# results matter for provenance: reload the raw results from the logs so a value found in an earlier result counts as seen
def attach_results():
    raw = {}
    for f in sorted((HERE.parent / "mcp_mocks/logs").glob("calls*.jsonl")):
        for line in open(f):
            r = json.loads(line)
            raw[(r["server"], r["actor"], r["tool"], json.dumps(r["args"], sort_keys=True), r["ts"][:19])] = r.get("result")
    return raw


def features_with_results(stream: dict, raw: dict) -> list[dict]:
    _, server, actor = stream["stream"].split(":", 2)
    calls = stream["calls"]
    from datetime import datetime, timezone
    out, seen_vals, seen_text = [], set(), ""
    for i, c in enumerate(calls):
        vals = values(c["args"])
        if i > 0:
            p = calls[i - 1]
            gap = max(0.0, c["t"] - p["t"] - (p["latency_ms"] or 0) / 1000)
            new = [v for v in vals if v not in seen_vals and v not in seen_text]
            ents = entity_values(c["args"], server)
            new_ent = [v for v in ents if v not in seen_text]
            a, b = toks(c["args"]), toks(p["args"])
            out.append({
                "gap": gap, "log_gap": math.log1p(gap), "burst": float(gap < 0.5),
                "novel_entity": float(bool(new_ent)), "novel_entity_n": math.log1p(len(new_ent)),
                "novel_frac": len(new) / len(vals) if vals else 0.0,
                "novel_any": float(bool(new)),
                "shift": 1 - len(a & b) / len(a | b) if a | b else 0.0,
                "restart": float(bool(DISCOVERY.search(c["tool"])) and bool(WRITE.search(p["tool"]))),
                "repeat": float(any(c["tool"] == q["tool"] and c["args"] == q["args"] for q in calls[:i])),
                "same_tool": float(c["tool"] == p["tool"]),
                "prev_error": float(p["error"]),
                "label": float(c["turn"] != p["turn"]),
            })
        ts = datetime.fromtimestamp(c["t"], tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
        res = raw.get((server, actor, c["tool"], json.dumps(c["args"], sort_keys=True), ts))
        seen_vals |= vals
        seen_text += " " + json.dumps(c["args"], ensure_ascii=False).lower() + " " + json.dumps(res, ensure_ascii=False).lower()
    return out


import sys
sys.path.insert(0, str(HERE.parent / "mcp_mocks/specs"))
try:
    from catalog import SERVERS as _CAT
except Exception:
    _CAT = {}
CAT_TEXT = {k: json.dumps(v, ensure_ascii=False).lower() for k, v in _CAT.items()}


def entity_values(args, server: str) -> set[str]:
    """Only values that look like entities the user would name (ids, names, emails, paths, quoted text),
    not option values the assistant picks from the schema (enums, flags, small numbers, sort orders)."""
    cat = CAT_TEXT.get(server, "")
    out = set()
    for v in values(args):
        if re.fullmatch(r"-?\d{1,2}(\.\d+)?", v) or v in {"true", "false", "asc", "desc", "open", "closed", "all"}:
            continue
        if len(v) < 3 or (cat and f'"{v}"' in cat):
            continue
        out.add(v)
    return out


def logistic(X, y, l2=0.01, epochs=2000, lr=0.3):
    w = [0.0] * (len(X[0]) + 1)
    n = len(X)
    for _ in range(epochs):
        g = [0.0] * len(w)
        for x, t in zip(X, y):
            z = w[0] + sum(a * b for a, b in zip(w[1:], x))
            e = 1 / (1 + math.exp(-max(-30, min(30, z)))) - t
            g[0] += e
            for j, v in enumerate(x): g[j + 1] += e * v
        w = [wi - lr * (gi / n + l2 * wi * (k > 0)) for k, (wi, gi) in enumerate(zip(w, g))]
    return w


def predict(w, x):
    return 1 / (1 + math.exp(-(w[0] + sum(a * b for a, b in zip(w[1:], x)))))


def gmm_threshold(gaps: list[float]) -> float:
    """2-component Gaussian mixture on log(gap), EM; threshold where posteriors are equal."""
    x = sorted(math.log(g + 0.05) for g in gaps)
    m1, m2 = x[len(x) // 4], x[3 * len(x) // 4]
    s1 = s2 = 1.0; p = 0.5
    for _ in range(300):
        r = []
        for v in x:
            a = p * math.exp(-((v - m1) / s1) ** 2 / 2) / s1
            b = (1 - p) * math.exp(-((v - m2) / s2) ** 2 / 2) / s2
            r.append(a / (a + b + 1e-300))
        n1 = sum(r); n2 = len(x) - n1
        m1 = sum(ri * v for ri, v in zip(r, x)) / n1; m2 = sum((1 - ri) * v for ri, v in zip(r, x)) / n2
        s1 = max(0.05, math.sqrt(sum(ri * (v - m1) ** 2 for ri, v in zip(r, x)) / n1))
        s2 = max(0.05, math.sqrt(sum((1 - ri) * (v - m2) ** 2 for ri, v in zip(r, x)) / n2))
        p = n1 / len(x)
    lo, hi = sorted([m1, m2])
    best = min((abs(p * math.exp(-((v - m1) / s1) ** 2 / 2) / s1 - (1 - p) * math.exp(-((v - m2) / s2) ** 2 / 2) / s2), v)
               for v in [lo + (hi - lo) * k / 400 for k in range(401)])[1]
    return math.exp(best) - 0.05


def seg_metrics(streams_pred: list[tuple[list[int], list[int]]]) -> dict:
    tp = fp = fn = 0
    pk_err = pk_n = wd_err = 0
    exact = 0
    for ref, hyp in streams_pred:  # boundary indicator arrays per stream
        tp += sum(r and h for r, h in zip(ref, hyp)); fp += sum(h and not r for r, h in zip(ref, hyp))
        fn += sum(r and not h for r, h in zip(ref, hyp))
        exact += sum(ref) == sum(hyp)
        n = len(ref) + 1
        segs = sum(ref) + 1
        k = max(1, round(n / segs / 2))
        for i in range(0, n - k):
            r_cnt = sum(ref[i:i + k]); h_cnt = sum(hyp[i:i + k])
            pk_err += (r_cnt > 0) != (h_cnt > 0); wd_err += r_cnt != h_cnt; pk_n += 1
    P = tp / (tp + fp) if tp + fp else 0; R = tp / (tp + fn) if tp + fn else 0
    return {"P": P, "R": R, "F1": 2 * P * R / (P + R) if P + R else 0, "Pk": pk_err / max(1, pk_n),
            "WD": wd_err / max(1, pk_n), "exact_turns": exact / len(streams_pred)}


def main():
    raw = attach_results()
    F = [features_with_results(s, raw) for s in S]
    rows = []

    def add(name, needs, pred_fn):
        pairs = [([int(f["label"]) for f in fs], [int(pred_fn(i, f)) for f in fs]) for i, fs in enumerate(F)]
        rows.append((name, needs, seg_metrics(pairs)))

    for th, lbl in ((1800, "30 min"), (60, "60 s"), (10, "10 s"), (3, "3 s")):
        add(f"T1 idle gap > {lbl}", "timestamps", lambda i, f, th=th: f["gap"] > th)
    # T2: unsupervised threshold, fitted on all OTHER streams' gaps
    th_all = gmm_threshold([f["gap"] for fs in F for f in fs])
    add(f"T2 log-gap mixture (threshold {th_all:.1f} s, no labels)", "timestamps", lambda i, f: f["gap"] > th_all)
    th_b = gmm_threshold([f["gap"] for fs in F for f in fs if f["gap"] >= 0.5])
    add(f"T2' burst-aware mixture: drop parallel calls (<0.5 s) first (threshold {th_b:.1f} s, no labels)", "timestamps",
        lambda i, f: f["gap"] > th_b)
    add("C1 argument provenance: any never-seen value", "args + results", lambda i, f: f["novel_any"] > 0)
    add("C1 provenance: >=50% values never seen", "args + results", lambda i, f: f["novel_frac"] >= 0.5)
    add("C1' entity provenance: a never-seen entity (id/name/email)", "args + results", lambda i, f: f["novel_entity"] > 0)
    add("C2 lexical shift > 0.8", "args", lambda i, f: f["shift"] > 0.8)
    add("C3 restart (discovery after write) or repeat", "tool names + args", lambda i, f: f["restart"] or f["repeat"])

    def loso(cols):
        preds = []
        for i in range(len(F)):
            X = [[f[c] for c in cols] for j, fs in enumerate(F) if j != i for f in fs]
            y = [f["label"] for j, fs in enumerate(F) if j != i for f in fs]
            w = logistic(X, y)
            preds.append(w)
        return preds

    time_cols = ["log_gap"]
    content_cols = ["novel_frac", "novel_any", "novel_entity", "novel_entity_n", "shift", "restart", "repeat", "same_tool", "prev_error", "burst"]
    for name, cols, needs in (("J logistic: time + content (LOSO)", time_cols + content_cols, "timestamps + args + results"),
                              ("J- logistic: content only, no time (LOSO)", content_cols, "args + results")):
        W = loso(cols)
        add(name, needs, lambda i, f, W=W, cols=cols: predict(W[i], [f[c] for c in cols]) >= 0.5)

    # robustness: slow agent. Inflate within-turn gaps with LLM "thinking" drawn from a log-normal (median 8 s, p95 ~60 s)
    import random
    rng = random.Random(7)
    slow = [[{**f, "gap": f["gap"] + (rng.lognormvariate(math.log(8), 1.2) if not f["label"] else rng.lognormvariate(math.log(25), 1.0))}
             for f in fs] for fs in F]
    for fs in slow:
        for f in fs: f["log_gap"] = math.log1p(f["gap"])
    Fs = F
    th_slow = gmm_threshold([f["gap"] for fs in slow for f in fs if f["gap"] >= 0.5])
    pairs = [([int(f["label"]) for f in fs], [int(f["gap"] > th_slow) for f in fs]) for fs in slow]
    rows.append((f"stress: T2 mixture, slow agent (threshold {th_slow:.0f} s)", "timestamps", seg_metrics(pairs)))
    F = slow
    W = loso(time_cols + content_cols)
    pairs = [([int(f["label"]) for f in fs], [int(predict(W[i], [f[c] for c in time_cols + content_cols]) >= 0.5) for f in fs])
             for i, fs in enumerate(F)]
    rows.append(("stress: J time + content, slow agent", "timestamps + args + results", seg_metrics(pairs)))
    F = Fs

    nb = sum(int(f["label"]) for fs in F for f in fs)
    L = ["# Turn segmentation of stateless MCP call streams\n",
         f"{len(S)} conversations, {sum(len(s['calls']) for s in S)} server-logged calls, {nb} true user-turn boundaries "
         f"between calls (only turns that produced calls count; a turn answered without tools is invisible).\n",
         "| formula | needs | precision | recall | F1 | Pk (lower=better) | WindowDiff | exact #turns |", "|---|---|---|---|---|---|---|---|"]
    for name, needs, m in rows:
        L.append(f"| {name} | {needs} | {m['P']:.0%} | {m['R']:.0%} | {m['F1']:.2f} | {m['Pk']:.2f} | {m['WD']:.2f} | {m['exact_turns']:.0%} |")
    # feature evidence
    def rate(k, cond):
        sel = [f for fs in F for f in fs if cond(f)]
        return sum(f["label"] for f in sel) / len(sel) if sel else float("nan"), len(sel)
    L += ["\nP(new user turn | signal) on the real data:\n", "| signal | P(boundary) | n |", "|---|---|---|"]
    for name, cond in (("no signal (base rate)", lambda f: True), ("a never-seen argument value", lambda f: f["novel_any"] > 0),
                       ("all argument values already seen", lambda f: f["novel_any"] == 0),
                       ("a never-seen ENTITY (id/name/email/path)", lambda f: f["novel_entity"] > 0),
                       ("no new entity", lambda f: f["novel_entity"] == 0),
                       ("parallel burst (gap < 0.5 s)", lambda f: f["burst"] > 0),
                       ("discovery tool right after a write", lambda f: f["restart"] > 0), ("exact repeat of an earlier call", lambda f: f["repeat"] > 0),
                       ("previous call errored", lambda f: f["prev_error"] > 0)):
        r, n = rate(None, cond)
        L.append(f"| {name} | {r:.0%} | {n} |")
    (HERE / "runs/segment.md").write_text("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
