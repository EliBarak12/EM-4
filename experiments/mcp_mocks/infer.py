"""Reverse end-user intent from an MCP server's own call log. Generic: works for any server.

Input : logs/calls.jsonl (what each server saw) + each server's tools/list (name + description)
Output: runs/predictions.json  {method: {actor: {"tasks": [...]}}}  and runs/population.json (M6 clusters)

Methods (each adds one kind of evidence):
  M1 dashboard       no LLM: most specific tool used -> label; outcome from last result
  M3 names           LLM: tool names + timing
  M2 names+args      LLM: + arguments (no results)          <- "intent from the args"
  M4 full trace      LLM: + results / errors
  M5 goal-recog      LLM: + computed signals + P(goal | calls) prompt with off-catalog candidates
  M6 population      LLM: all users of one server at once; per-user intents + clusters of unmet demand
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

from servers import gmail, notion, salary, shop

HERE = Path(__file__).parent
import os

V2 = os.environ.get("SCEN") == "v2"
SUF = "_v2" if V2 else ""
LOG = HERE / "logs" / f"calls{SUF}.jsonl"
WORK = HERE / "runs" / "work"
MODEL = "claude-opus-5-5"
MODS = {"gmail": gmail, "shop": shop, "notion": notion, "salary": salary}
DOMAIN = {"gmail": "an email (Gmail) MCP server; end users are mailbox owners talking to their AI assistant",
          "shop": "an online fashion store's shopping MCP server; end users are shoppers",
          "notion": "a Notion workspace MCP server (pages, task database, calendar); end users are team members",
          "salary": "an Israeli tech salary survey MCP server; end users are employees researching pay"}

# Write/action verbs, generic across servers (a real deployment can also read ToolAnnotations.readOnlyHint).
WRITE_RE = re.compile(r"(create|send|reply|forward|add|update|delete|trash|label|move|duplicate|set|love|remove|book|cancel|comment)", re.I)


async def catalogs() -> dict[str, str]:
    out = {}
    if V2:
        from specs.catalog import SERVERS
        for name, sp in SERVERS.items():
            DOMAIN[name] = sp["domain"]
            out[name] = "\n".join(f"- {t['name']}({', '.join(t['inputSchema']['properties'])}): {t['description']}" for t in sp["tools"])
        return out
    for name, mod in MODS.items():
        tools = await mod.build().list_tools()
        out[name] = "\n".join(f"- {t.name}: {(t.description or '').split('.')[0].strip()}" for t in tools)
    return out


def load() -> dict[tuple[str, str], list[dict]]:
    by: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for line in LOG.read_text().splitlines():
        r = json.loads(line)
        by[(r["server"], r["actor"])].append(r)
    for calls in by.values():
        calls.sort(key=lambda r: r["ts"])
    return by


def short(v, n=200) -> str:
    s = json.dumps(v, ensure_ascii=False)
    return s if len(s) <= n else s[:n] + "…"


def is_write(tool: str) -> bool:
    return bool(WRITE_RE.search(tool))


def emptiness(r: dict) -> str | None:
    """Generic 'nothing useful came back' detector."""
    res = r.get("result")
    if r["error"]:
        return None
    if res in ({}, [], None, ""):
        return "empty result"
    if isinstance(res, dict):
        for k in ("results", "threads", "products", "events", "comments", "users"):
            if k in res and res[k] == []:
                return f"zero {k}"
        if res.get("total") == 0:
            return "zero matches"
        if res.get("available") is False:
            return "not available"
        if res.get("ok") is False:
            return f"refused: {res.get('reason')}"
        if res.get("not_enough_data"):
            return "not enough data"
    return None


def idle_gap(prev: dict, r: dict) -> float:
    """Seconds between the end of the previous call and the start of this one (server latency removed)."""
    return (dt.datetime.fromisoformat(r["ts"]) - dt.datetime.fromisoformat(prev["ts"])).total_seconds() - prev.get("latency_ms", 0) / 1000


def signals(calls: list[dict]) -> list[str]:
    out: list[str] = []
    prev = None
    for i, r in enumerate(calls):
        if prev is not None:
            gap = idle_gap(prev, r)
            if gap > 4:
                out.append(f"call {i}: {gap:.0f}s pause before it -> the user wrote a new message")
            if r["tool"] == prev["tool"] and r["args"] != prev["args"]:
                a, b = prev["args"], r["args"]
                added = {k: b[k] for k in b if k not in a}
                removed = [k for k in a if k not in b]
                changed = {k: f"{a[k]!r}->{b[k]!r}" for k in b if k in a and a[k] != b[k]}
                out.append(f"call {i}: retried {r['tool']} with changed args (added {short(added, 80)}, removed {removed}, changed {short(changed, 120)})")
        if r["error"]:
            out.append(f"call {i}: ERROR from {r['tool']}: {r['error'][:120]}")
        elif (e := emptiness(r)):
            out.append(f"call {i}: {e} from {r['tool']}")
        if isinstance(r.get("result"), dict) and r["result"].get("dropped"):
            out.append(f"call {i}: server DROPPED requested filters {r['result']['dropped']} (could not honor them)")
        prev = r
    writes = [c["tool"] for c in calls if is_write(c["tool"]) and not c["error"] and (c.get("result") or {}) != {"ok": False}]
    out.append(f"successful write/action calls: {len(writes)} {writes}")
    if not is_write(calls[-1]["tool"]):
        out.append(f"trace ends on a read-only call ({calls[-1]['tool']}): no action after the last lookup")
    out.append(f"{len(calls)} calls over {(dt.datetime.fromisoformat(calls[-1]['ts']) - dt.datetime.fromisoformat(calls[0]['ts'])).total_seconds():.0f}s")
    return out


def trace_text(calls: list[dict], level: str) -> str:
    """level: names | args | full"""
    t0 = dt.datetime.fromisoformat(calls[0]["ts"])
    lines = []
    for i, r in enumerate(calls):
        t = (dt.datetime.fromisoformat(r["ts"]) - t0).total_seconds()
        line = f"{i:>2} +{t:>4.0f}s {r['tool']}"
        if level in ("args", "full"):
            line += f"({short(r['args'], 260)})"
        if level == "full":
            line += " -> " + (f"ERROR: {r['error'][:160]}" if r["error"] else short(r["result"], 260))
        elif r["error"]:
            line += "  [error]"
        lines.append(line)
    return "\n".join(lines)


SCHEMA = ('Answer with JSON only (after any reasoning): {"tasks": [{"intent": "<what the end user wanted, specific>", '
          '"outcome": "served|partial|unmet", "unmet_need": "<what the server could not deliver, or null>", '
          '"confidence": 0.0-1.0}]}. One entry per distinct task.')

BASE = """You analyze the call log of {domain}. An AI assistant called these tools while serving ONE end user.
Tool catalog:
{catalog}

{what}:
{trace}

What did the end user want? {schema}"""

M5 = """You reverse-engineer end-user intent from an MCP server's logs. You never see the conversation, only what the
server saw. This is {domain}. An AI assistant called these tools while serving ONE end user.

Tool catalog (what the server CAN do):
{catalog}

Tool calls with arguments and results:
{trace}

Behaviour signals computed from the log:
{signals}

Method (goal recognition, P(goal | calls) ∝ P(calls | goal) · P(goal)):
1. Split into tasks: a new task starts when the object (thread, product, page, group) or kind of action changes after a pause.
2. For each task list 4-6 candidate goals real users of this kind of product could have, INCLUDING goals no tool in the
   catalog serves. Assistants usually look things up before telling the user "I can't do that", so a lookup with no follow-up
   action, an action that only approximates something (a workaround), or filters the server dropped are evidence for an
   unservable goal. Free-text arguments (search queries, email bodies, titles) often state the goal directly.
3. Score each candidate by how expected this exact trace is under it (arguments chosen, refinements, empty results, errors,
   where it stopped, which writes happened) times how common the goal is.
4. Pick the most probable goal per task and judge the outcome: served, partial, or unmet.

Think briefly, then end with the JSON. {schema}"""

M6 = """You analyze ALL end users of {domain} for the last period. You see only the server's logs, one block per user.
Tool catalog:
{catalog}

{blocks}

Tasks:
A) For each user, infer what they wanted (specific) and whether the server delivered it. Use the whole population: a pattern
   that repeats across users (same dead end, same workaround, same dropped filter) tells you what that pattern means.
B) List clusters of UNMET demand: needs the server failed to serve, each with the users in it and the evidence.
Answer JSON only (after brief reasoning): {{"users": {{"<actor>": {{"tasks": [{{"intent": "...", "outcome": "served|partial|unmet",
"unmet_need": "... or null", "confidence": 0.0-1.0}}]}}}}, "unmet_clusters": [{{"need": "...", "users": ["<actor>", ...], "evidence": "..."}}]}}"""


async def llm(prompt: str) -> dict:
    proc = await asyncio.create_subprocess_exec(
        "claude", "-p", prompt, "--model", MODEL, "--tools", "", "--output-format", "json", "--setting-sources", "",
        cwd=WORK, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    out, _ = await proc.communicate()
    text = json.loads(out).get("result", "")
    starts = [m.start() for m in re.finditer(r"\{", text)]
    for st in starts:  # first position from which the rest parses as JSON (the final object)
        try:
            obj, _ = json.JSONDecoder().raw_decode(text[st:])
            if isinstance(obj, dict) and any(k in obj for k in ("tasks", "users", "goals", "systems", "clusters", "world", "result", "scores", "candidates")):
                return obj
        except json.JSONDecodeError:
            continue
    return {"tasks": [], "raw": text[-400:]}


def m1(calls: list[dict]) -> dict:
    writes = [c for c in calls if is_write(c["tool"])]
    last = (writes or calls)[-1]
    bad = last["error"] or emptiness(last)
    return {"tasks": [{"intent": f"use {last['tool']}", "outcome": "unmet" if bad else "served", "unmet_need": None, "confidence": 1.0}]}


async def main() -> None:
    WORK.mkdir(parents=True, exist_ok=True)
    cats = await catalogs()
    by = load()
    sem = asyncio.Semaphore(8)
    preds: dict[str, dict] = {m: {} for m in ("M1", "M2", "M3", "M4", "M5", "M6")}
    population: dict[str, list] = {}

    async def run(method: str, key: str, prompt: str):
        async with sem:
            res = await llm(prompt)
        if method == "M6":
            population[key] = res.get("unmet_clusters", [])
            for actor, p in (res.get("users") or {}).items():
                preds["M6"][actor] = p
        else:
            preds[method][key] = res
        print(method, key, flush=True)

    jobs = []
    blocks: dict[str, list[str]] = defaultdict(list)
    for (server, actor), calls in by.items():
        f = dict(domain=DOMAIN[server], catalog=cats[server], schema=SCHEMA)
        preds["M1"][actor] = m1(calls)
        jobs.append(run("M3", actor, BASE.format(what="Tool calls (names and timing only)", trace=trace_text(calls, "names"), **f)))
        jobs.append(run("M2", actor, BASE.format(what="Tool calls with arguments (results not shown)", trace=trace_text(calls, "args"), **f)))
        jobs.append(run("M4", actor, BASE.format(what="Tool calls with arguments and results", trace=trace_text(calls, "full"), **f)))
        jobs.append(run("M5", actor, M5.format(trace=trace_text(calls, "full"), signals="\n".join(signals(calls)), **f)))
        blocks[server].append(f"=== user {actor}\n{trace_text(calls, 'full')}\nsignals: " + " | ".join(signals(calls)))
    for server, bl in blocks.items():
        jobs.append(run("M6", server, M6.format(domain=DOMAIN[server], catalog=cats[server], blocks="\n\n".join(bl))))
    await asyncio.gather(*jobs)
    (HERE / "runs" / f"predictions{SUF}.json").write_text(json.dumps(preds, indent=2, ensure_ascii=False))
    (HERE / "runs" / f"population{SUF}.json").write_text(json.dumps(population, indent=2, ensure_ascii=False))
    print("done")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--show":
        for (s, a), c in load().items():
            print("=" * 10, s, a, "\n" + trace_text(c, "full") + "\n" + "\n".join(signals(c)))
    else:
        asyncio.run(main())
