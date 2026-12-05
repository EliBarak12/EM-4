"""Reverse user intent from the MCP server's own log only (no schema fields, no feedback tool).

Input : logs/calls.jsonl  (what the server saw) + the tool catalog (what the server owner knows)
Output: runs/predictions.json  {method: {actor: {"tasks": [...]}}}

Methods
  M1 tool-dashboard  - no LLM: most specific tool used -> intent label (what usage dashboards show)
  M3 names-only      - LLM reads the sequence of tool names + timing
  M4 full-trace      - LLM reads tool names + arguments + results, asked plainly "what did they want"
  M5 goal-recognition- M4's trace + computed behaviour signals + Bayesian goal-recognition prompt
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).parent
LOG = HERE / "logs" / "calls.jsonl"
OUT = HERE / "runs" / "predictions.json"
WORK = HERE / "runs" / "work"
MODEL = "claude-opus-5-5"

CATALOG = {  # name -> description, exactly as tools/list exposes them
    "search_customers": "Find customers by name, phone or license plate.",
    "get_vehicle": "Vehicle details (model, year, km, owner) by license plate.",
    "get_vehicle_history": "Past service jobs for a vehicle.",
    "list_services": "Service catalog with base prices in ILS.",
    "quote_repair": "Price quote for a service on a vehicle.",
    "check_part_stock": "Stock quantity of a part for a car model.",
    "list_open_slots": "Free appointment slots on a date (YYYY-MM-DD).",
    "book_appointment": "Book a service appointment in a free slot.",
    "get_appointments": "Upcoming appointments for a vehicle.",
    "get_job_status": "Status of the vehicle's current job in the garage.",
    "get_invoice": "Invoice lines and total.",
}
WRITE_TOOLS = {"book_appointment"}
LOOKUP_TOOLS = {"search_customers", "get_vehicle", "list_services"}
TOOL_LABEL = {
    "book_appointment": "book a service appointment", "quote_repair": "get a price quote",
    "list_open_slots": "look for an appointment slot", "get_job_status": "check job status",
    "get_invoice": "look at an invoice", "get_vehicle_history": "see service history",
    "check_part_stock": "check part availability", "get_appointments": "check existing appointments",
    "list_services": "browse services and prices", "get_vehicle": "look up vehicle", "search_customers": "find customer",
}


def load() -> dict[str, list[dict]]:
    by_actor: dict[str, list[dict]] = defaultdict(list)
    for line in LOG.read_text().splitlines():
        r = json.loads(line)
        by_actor[r["actor"]].append(r)
    for calls in by_actor.values():
        calls.sort(key=lambda r: r["ts"])
    return by_actor


def short(v, n=220) -> str:
    s = json.dumps(v, ensure_ascii=False)
    return s if len(s) <= n else s[:n] + "…"


def is_empty(r: dict) -> bool:
    res = r.get("result")
    return r["error"] is None and (res == [] or res == {} or (isinstance(res, dict) and res.get("quantity") == 0)
                                   or (isinstance(res, dict) and res.get("status") == "no open job"))


# ---------- computed signals (deterministic, from the log only) ----------
def signals(calls: list[dict]) -> list[str]:
    out: list[str] = []
    t0 = dt.datetime.fromisoformat(calls[0]["ts"])
    prev = None
    for i, r in enumerate(calls):
        t = dt.datetime.fromisoformat(r["ts"])
        if prev is not None:
            gap = (t - dt.datetime.fromisoformat(prev["ts"])).total_seconds()
            if gap > 4:  # calls inside one agent turn are <1s apart; a pause = the user wrote again
                out.append(f"call {i}: {gap:.0f}s pause before it (new conversation turn: the user wrote again)")
            if r["tool"] == prev["tool"] and r["args"] != prev["args"]:
                out.append(f"call {i}: repeated {r['tool']} with changed arguments {short(prev['args'], 80)} -> {short(r['args'], 80)}")
        if r["error"]:
            out.append(f"call {i}: ERROR from {r['tool']}: {r['error']}")
        elif is_empty(r):
            out.append(f"call {i}: EMPTY/zero result from {r['tool']} {short(r['args'], 80)}")
        prev = r
    if r["tool"] in LOOKUP_TOOLS or r["tool"] not in WRITE_TOOLS:
        out.append(f"trace ends on a read-only call ({r['tool']}); no action/write tool after it")
    writes = [c for c in calls if c["tool"] in WRITE_TOOLS and not c["error"]]
    out.append(f"successful write actions: {len(writes)} ({', '.join(c['tool'] for c in writes) or 'none'})")
    dates = [c["args"].get("date") for c in calls if c["tool"] == "list_open_slots" and c["args"].get("date")]
    for d in dates:
        try:
            wd = dt.date.fromisoformat(d).strftime("%A")
            out.append(f"slot search date {d} is a {wd}")
        except ValueError:
            pass
    ents = sorted({v for c in calls for k, v in c["args"].items() if k in ("plate", "invoice_id", "service", "part_name")})
    out.append(f"entities touched: {ents}")
    out.append(f"total span: {(dt.datetime.fromisoformat(calls[-1]['ts']) - t0).total_seconds():.0f}s, {len(calls)} calls")
    return out


def trace_text(calls: list[dict], with_args=True) -> str:
    t0 = dt.datetime.fromisoformat(calls[0]["ts"])
    lines = []
    for i, r in enumerate(calls):
        t = (dt.datetime.fromisoformat(r["ts"]) - t0).total_seconds()
        if with_args:
            res = f"ERROR: {r['error']}" if r["error"] else short(r["result"])
            lines.append(f"{i:>2} +{t:>5.0f}s {r['tool']}({short(r['args'], 120)}) -> {res}")
        else:
            lines.append(f"{i:>2} +{t:>5.0f}s {r['tool']}" + ("  [error]" if r["error"] else ""))
    return "\n".join(lines)


CATALOG_TXT = "\n".join(f"- {k}: {v}" for k, v in CATALOG.items())
SCHEMA = ('Answer with JSON only: {"tasks": [{"intent": "<what the user wanted, specific>", '
          '"outcome": "served|partial|unmet", "unmet_need": "<the part the server could not deliver, or null>", '
          '"confidence": 0.0-1.0}]}. One entry per distinct task the user had.')

PROMPT_M3 = """You analyze usage logs of a car garage's MCP server. An AI assistant called these tools while serving ONE end user.
Tool catalog:
{catalog}

Sequence of tool calls (names and timing only):
{trace}

What did the user want? {schema}"""

PROMPT_M4 = """You analyze usage logs of a car garage's MCP server. An AI assistant called these tools while serving ONE end user.
Tool catalog:
{catalog}

Tool calls with arguments and results:
{trace}

What did the user want? {schema}"""

PROMPT_M5 = """You reverse-engineer end-user intent from an MCP server's logs. You never see the conversation, only what the
server saw. An AI assistant called these tools while serving ONE end user of a car garage.

Tool catalog (what the server CAN do):
{catalog}

Tool calls with arguments and results:
{trace}

Behaviour signals computed from the log:
{signals}

Method (goal recognition, P(goal | calls) ∝ P(calls | goal) · P(goal)):
1. Split the trace into tasks. A new task starts when the entity, service or kind of action changes after a pause; one long
   pause alone is not enough.
2. For each task list 4-6 candidate goals a real customer of this kind of business could have, INCLUDING goals that no
   tool in the catalog serves (think about what such customers commonly need beyond what the catalog offers). Assistants usually look up related data before telling the user "I can't do that", so a read-only dead end is evidence
   for a goal the catalog cannot serve.
3. Score each candidate: how expected is this exact trace if that were the goal (lookups made, arguments chosen, dates
   searched, retries, empty results, where it stopped, whether a write action happened) times how common the goal is.
4. Pick the most probable goal per task, and judge the outcome: served (the server delivered it), partial, or unmet.

Think it through briefly, then end with the JSON. {schema}"""


async def llm(prompt: str) -> dict:
    proc = await asyncio.create_subprocess_exec(
        "claude", "-p", prompt, "--model", MODEL, "--tools", "", "--output-format", "json", "--setting-sources", "",
        cwd=WORK, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    out, _ = await proc.communicate()
    text = json.loads(out).get("result", "")
    m = re.findall(r"\{[\s\S]*\}", text)
    for cand in reversed(m):
        try:
            return json.loads(cand)
        except json.JSONDecodeError:
            # take the last balanced block starting with {"tasks"
            i = cand.rfind('{"tasks"')
            if i >= 0:
                try:
                    return json.loads(cand[i:])
                except json.JSONDecodeError:
                    pass
    return {"tasks": [], "raw": text[-400:]}


def m1(calls: list[dict]) -> dict:
    specific = [c for c in calls if c["tool"] not in LOOKUP_TOOLS] or calls
    last = specific[-1]
    ok_write = any(c["tool"] in WRITE_TOOLS and not c["error"] for c in calls)
    outcome = "served" if ok_write or not (last["error"] or is_empty(last)) else "unmet"
    return {"tasks": [{"intent": TOOL_LABEL[last["tool"]], "outcome": outcome, "unmet_need": None, "confidence": 1.0}]}


async def main() -> None:
    by_actor = load()
    sem = asyncio.Semaphore(6)
    preds: dict[str, dict] = {"M1": {}, "M3": {}, "M4": {}, "M5": {}}

    async def run(method: str, actor: str, prompt: str):
        async with sem:
            preds[method][actor] = await llm(prompt)
            print(method, actor, len(preds[method][actor].get("tasks", [])), "tasks", flush=True)

    jobs = []
    for actor, calls in by_actor.items():
        preds["M1"][actor] = m1(calls)
        fmt = dict(catalog=CATALOG_TXT, schema=SCHEMA)
        jobs.append(run("M3", actor, PROMPT_M3.format(trace=trace_text(calls, False), **fmt)))
        jobs.append(run("M4", actor, PROMPT_M4.format(trace=trace_text(calls), **fmt)))
        jobs.append(run("M5", actor, PROMPT_M5.format(trace=trace_text(calls), signals="\n".join(signals(calls)), **fmt)))
    await asyncio.gather(*jobs)
    OUT.write_text(json.dumps(preds, indent=2, ensure_ascii=False))
    print("wrote", OUT)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--show":
        for a, c in load().items():
            print("=" * 20, a, "\n" + trace_text(c) + "\n" + "\n".join(signals(c)))
    else:
        asyncio.run(main())
