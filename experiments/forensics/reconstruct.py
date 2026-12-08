"""Reconstruct the user's side of the conversation from a stateless MCP call stream, and test what helps the model.

Variants (what the reconstructing model is shown):
  R1  calls       tool, arguments, results in order (no timing)
  R2  +time       + time since previous call, parallel-burst markers
  R3  +prov       + provenance of every entity value: NEW (first seen here, must come from the user) or "from #k"
  R2s / R3s       same as R2 / R3 but with a slow agent (within-turn "thinking" gaps log-normal median 8 s), so time
                  is much less decisive, like a real reasoning model with a fast user
The model must say how many messages the user sent, at which call each began, and write each message.
A blind judge (Opus) compares with the real user messages.

  python reconstruct.py -> runs/reconstruct.json, runs/reconstruct.md
"""
from __future__ import annotations

import asyncio
import json
import math
import os
import random
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "mcpmark_capture"))
import segment  # noqa: E402
from infer import llm  # noqa: E402  (claude -p wrapper that parses {"result": ...})

S = segment.S
RAW = segment.attach_results()
MODEL = os.environ.get("RECON_MODEL", "claude-sonnet-5-5")
JUDGE = os.environ.get("JUDGE_MODEL", "claude-opus-5-5")
VARIANTS = ["R1", "R2", "R3", "R2s", "R3s", "R4", "R4s"]
TH = {}  # unsupervised burst-aware mixture thresholds, filled in main()


def clip(v, n):
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
    return s if len(s) <= n else s[: n // 2] + f" …[{len(s)} chars]… " + s[-n // 2:]


def result_of(stream, c):
    _, server, actor = stream["stream"].split(":", 2)
    ts = datetime.fromtimestamp(c["t"], tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    return RAW.get((server, actor, c["tool"], json.dumps(c["args"], sort_keys=True), ts))


def slow_times(stream):
    rng = random.Random(hash(stream["stream"]) & 0xFFFF)
    calls, out, shift = stream["calls"], [], 0.0
    for i, c in enumerate(calls):
        if i:
            p = calls[i - 1]
            gap = c["t"] - p["t"] - (p["latency_ms"] or 0) / 1000
            if gap >= 0.5:  # a parallel burst stays a burst
                shift += rng.lognormvariate(math.log(8), 1.2) if c["turn"] == p["turn"] else rng.lognormvariate(math.log(25), 1.0)
        out.append(c["t"] + shift)
    return out


def render(stream, variant: str) -> str:
    server = stream["server"]
    calls = stream["calls"]
    times = slow_times(stream) if variant.endswith("s") else [c["t"] for c in calls]
    lines, seen_text, first_src = [], "", {}
    for i, c in enumerate(calls, 1):
        res = result_of(stream, c)
        head = f"#{i} {c['tool']}({clip(c['args'], 600)})" + (" ERROR" if c["error"] else "")
        if variant != "R1":
            if i == 1:
                head = f"[t=0s] " + head
            else:
                p = calls[i - 2]
                gap = times[i - 1] - times[i - 2] - (p["latency_ms"] or 0) / 1000
                head = (f"[+{gap:.1f}s idle, parallel with previous]" if gap < 0.5 else f"[+{gap:.1f}s idle]") + " " + head
        if variant.startswith("R4"):
            gap = None if i == 1 else times[i - 1] - times[i - 2] - (calls[i - 2]["latency_ms"] or 0) / 1000
            if i == 1 or gap > TH[variant]:
                lines.append("=== NEW USER MESSAGE (detected) ===")
        lines.append(head)
        if variant in ("R3", "R3s"):
            tags = []
            for v in sorted(segment.entity_values(c["args"], server)):
                if v in first_src:
                    tags.append(f"'{clip(v, 40)}' from #{first_src[v]}")
                elif v in seen_text:
                    k = max(j for j, txt in enumerate(seen_text.split("\x00")) if v in txt) + 1
                    tags.append(f"'{clip(v, 40)}' from result of #{k}")
                else:
                    tags.append(f"'{clip(v, 40)}' NEW")
                first_src.setdefault(v, i)
            if tags:
                lines.append("   provenance: " + "; ".join(tags))
        lines.append(f"   -> {clip(res, 700)}")
        seen_text += ("\x00" if i > 1 else "") + json.dumps(c["args"], ensure_ascii=False).lower() + " " + json.dumps(res, ensure_ascii=False).lower()
    return clip("\n".join(lines), 60000)


PROMPT = """Below is everything a {server} MCP server logged for one connection: the tool calls an AI assistant made on
behalf of one user, in order{timing}. The server never sees the chat. The user sent one or more chat messages; after
each one the assistant made zero or more tool calls and replied.
{extra}
Reconstruct the user's side of the conversation: how many messages produced tool calls, at which call each one began,
and what each message said (write it as the user would have, with the specifics the calls reveal).

{trace}

Return ONLY JSON: {{"result": {{"messages": [{{"starts_at_call": <call number>, "text": "<the user's message>"}}],
"reasoning": "<one sentence on how you found the boundaries>"}}}}"""
EXTRA = {
    "R1": "",
    "R2": "Idle time = time between the end of the previous call and the start of this one (assistant thinking, or the user reading and typing).",
    "R4": "A segmentation formula has already marked where each user message began (=== NEW USER MESSAGE ===). Use exactly these boundaries: one message per marked block.",
    "R3": "Idle time = time between the end of the previous call and the start of this one. Provenance marks each entity value: NEW = it appears here for the first time in the whole log, so the assistant most likely got it from the user; 'from #k' = it was already in call k's arguments or result.",
}


async def reconstruct(stream, sem, have=None):
    have = have or {}
    out = {}
    for v in VARIANTS:
        if v in have:
            out[v] = have[v]
            continue
        base = v.rstrip("s")
        async with sem:
            r = await llm(PROMPT.format(server=stream["server"], timing="" if v == "R1" else ", with timing",
                                        extra=EXTRA[base], trace=render(stream, v)), model=MODEL)
        out[v] = r.get("result", {}).get("messages") or []
    return out


JPROMPT = """The REAL messages a user sent to an AI assistant (only the ones that led to tool calls are recoverable):
{truth}

Reconstructions made from server logs only, in random order:
{cands}

For each reconstruction, for each REAL message give a score: 0 = not recovered, 1 = topic only, 2 = the request
with some specifics, 3 = the request with most specifics (entities, values, constraints).
Return ONLY JSON: {{"result": {{"scores": {{"A": [<score for real msg 1>, ...], ...}}}}}}"""


async def judge(stream, recs, sem):
    msgs = [m for k, m in enumerate(stream["user_messages"]) if any(c["turn"] == k for c in stream["calls"])]
    keys = list(VARIANTS)
    random.Random(stream["stream"]).shuffle(keys)
    labels = {chr(65 + i): v for i, v in enumerate(keys)}
    cands = "\n\n".join(f"{L}:\n" + "\n".join(f"  - {m.get('text', '')}" for m in recs[v]) for L, v in labels.items())
    truth = "\n".join(f"{i + 1}. {m[:1500]}" for i, m in enumerate(msgs))
    async with sem:
        r = await llm(JPROMPT.format(truth=truth, cands=cands), model=JUDGE)
    sc = (r.get("result") or {}).get("scores") or {}
    return {v: sc.get(L) for L, v in labels.items()}, len(msgs)


def boundaries(stream, msgs):
    n = len(stream["calls"])
    starts = {int(m.get("starts_at_call", 0)) for m in msgs if str(m.get("starts_at_call", "")).isdigit()}
    return [int(i + 1 in starts) for i in range(1, n)]  # boundary before call i+1 (1-based), i>=1


async def main():
    path = HERE / "runs/reconstruct.json"
    done = json.loads(path.read_text()) if path.exists() else {}
    sem = asyncio.Semaphore(int(os.environ.get("PAR", "8")))
    def gaps(times_fn):
        g = []
        for s in S:
            ts = times_fn(s)
            for i in range(1, len(s["calls"])):
                g.append(ts[i] - ts[i - 1] - (s["calls"][i - 1]["latency_ms"] or 0) / 1000)
        return [x for x in g if x >= 0.5]
    TH["R4"] = segment.gmm_threshold(gaps(lambda s: [c["t"] for c in s["calls"]]))
    TH["R4s"] = segment.gmm_threshold(gaps(slow_times))
    print("thresholds", TH, flush=True)
    todo = [s for s in S if s["stream"] not in done or set(VARIANTS) - set(done[s["stream"]]["scores"])]

    async def one(s):
        recs = await reconstruct(s, sem, (done.get(s["stream"]) or {}).get("recs"))
        scores, n_true = await judge(s, recs, sem)
        return s["stream"], {"recs": recs, "scores": scores, "n_true": n_true}

    for i in range(0, len(todo), 10):
        for k, v in await asyncio.gather(*(one(s) for s in todo[i:i + 10])):
            done[k] = v
        path.write_text(json.dumps(done, ensure_ascii=False, indent=1))
        print(f"{len(done)}/{len(S)}", flush=True)

    rows = []
    for v in VARIANTS:
        pairs, exact, msg_scores, rec3 = [], 0, [], 0
        for s in S:
            d = done.get(s["stream"])
            if not d:
                continue
            ref = [int(b["turn"] != a["turn"]) for a, b in zip(s["calls"], s["calls"][1:])]
            hyp = boundaries(s, d["recs"][v])
            pairs.append((ref, hyp))
            exact += len(d["recs"][v]) == d["n_true"]
            sc = d["scores"].get(v) or []
            sc = [x for x in sc if isinstance(x, (int, float))][: d["n_true"]] + [0] * max(0, d["n_true"] - len(sc))
            msg_scores += sc
        m = segment.seg_metrics(pairs)
        rows.append((v, m, exact / len(pairs), sum(msg_scores) / len(msg_scores), sum(x >= 2 for x in msg_scores) / len(msg_scores),
                     sum(x == 3 for x in msg_scores) / len(msg_scores)))
    names = {"R1": "calls + results", "R2": "+ timing", "R3": "+ timing + provenance",
             "R2s": "+ timing (slow agent)", "R3s": "+ timing + provenance (slow agent)",
             "R4": "boundaries from the time formula, model writes the messages", "R4s": "same, slow agent"}
    L = ["# Reconstructing the user's conversation from MCP server logs\n",
         f"{len(done)} conversations, {sum(d['n_true'] for d in done.values())} real user messages that led to tool calls.\n",
         "| variant | shown to the model | boundary F1 | Pk | exact #messages | message score 0-3 | message recovered (>=2) | specific (3) |",
         "|---|---|---|---|---|---|---|---|"]
    for v, m, ex, ms, m2, m3 in rows:
        L.append(f"| {v} | {names[v]} | {m['F1']:.2f} | {m['Pk']:.2f} | {ex:.0%} | {ms:.2f} | {m2:.0%} | {m3:.0%} |")
    (HERE / "runs/reconstruct.md").write_text("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    asyncio.run(main())
