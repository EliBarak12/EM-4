"""Intent + outcome formulas computed ONLY from what mcp-capture stored in Postgres (no transcript, no task text).

Each formula sees a different slice of the captured row set, so we learn which fields are worth capturing:
  I1 names        tool-name sequence only                                  (mcp.method.name + gen_ai.tool.name)
  I2 args         + arguments                                              (gen_ai.tool.call.arguments, opt-in)
  I3 full         + results                                                (gen_ai.tool.call.result, opt-in)
  I4 effects      only state-changing calls with args, reads summarised    (writes are what the user wanted done)
  I5 steps        per-step sub-intent, then aggregate  (IntentMiner-style, arXiv 2512.14166)
  I6 goalrec      catalog + full trace -> ranked candidate goals          (plan recognition, Ramirez & Geffner)
  I7 goalrec_effects  I6 over the I4 view: catalog + writes in full + reads brief (added after the first round)
Every formula also predicts the outcome (did the user's task get done?).

  python infer.py      -> runs/predictions.json
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

HERE = Path(__file__).parent
RUNS = Path(os.environ["RUNS_DIR"]) if os.environ.get("RUNS_DIR") else HERE / "runs"
TENANT = os.environ.get("TENANT", "mcpmark")
DSN = os.environ.get("DSN", "postgresql://postgres:postgres@localhost/mcp_capture")
MODEL = os.environ.get("INFER_MODEL", "claude-sonnet-5-5")
SALT = os.environ.get("MCP_CAPTURE_SALT", "change-me")
WORK = Path(os.environ.get("SCRATCH", "/tmp/claude-0/-home-user-EM-4/691930b2-af34-541d-a2a4-0c530952d559/scratchpad")) / "infer4"
FORMULAS = ["I1_names", "I2_args", "I3_full", "I4_effects", "I5_steps", "I6_goalrec", "I7_goalrec_effects"]
WRITE_FS = {"write_file", "edit_file", "create_directory", "move_file"}
READ_SQL = re.compile(r"^\s*(select|with|explain|show)\b", re.I)


def actor_of(task_id: str) -> str:
    return "act_" + hashlib.sha256((SALT + task_id).encode()).hexdigest()[:16]


def load(con, task_id: str) -> tuple[list[dict], list[dict]]:
    calls = con.execute(
        """select gen_ai_tool_name tool, tool_arguments args, tool_result result, is_error, duration_ms,
                  arguments_tokens, result_tokens, server_name from mcp_events
           where tenant=%s and actor_id=%s and mcp_method_name='tools/call' order by ts_start""",
        (TENANT, actor_of(task_id))).fetchall()
    server = calls[0]["server_name"] if calls else ""
    cat = con.execute("select tools from mcp_tool_catalogs where tenant=%s and server_name=%s"
                      " order by first_seen desc limit 1", (TENANT, server)).fetchone()
    tools = (cat or {}).get("tools") or []
    ro = {t.get("name"): (t.get("annotations") or {}).get("readOnlyHint") for t in tools}
    for c in calls:
        c["_ro"] = ro.get(c["tool"])
    return calls, tools


WRITE_NAME = re.compile(r"(^|_)(write|edit|create|update|delete|del|set|add|append|insert|remove|move|rename|commit|checkout|merge|reset|"
                        r"push|pop|hset|hdel|lpush|rpush|zadd|zrem|sadd|srem|expire|rename|click|type|fill|select|navigate|press|drag|upload|"
                        r"format|copy|apply|merge|unmerge|import)", re.I)


def is_write(c: dict) -> bool:
    """State-changing call? SQL text first, then the server's own readOnlyHint annotation, then the tool name."""
    args = c["args"] or {}
    sql = args.get("sql") or args.get("query") if isinstance(args, dict) else None
    if c["tool"] in ("execute_sql", "execute_query", "write_query", "read_query") and isinstance(sql, str):
        return not READ_SQL.match(sql)
    if c["tool"] in WRITE_FS:
        return True
    if c.get("_ro") is True:
        return False
    if c.get("_ro") is False:
        return True
    return bool(WRITE_NAME.search(c["tool"]))


def clip(v, n: int) -> str:
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
    s = re.sub(r"/tmp/claude-0/[^\"'\s]*/(mcpmark_work/fs|many_work)/[^/\"'\s]+", "<root>", s)  # hide sandbox path (it contains the task id)
    return s if len(s) <= n else s[: n // 2] + f" …[{len(s)} chars]… " + s[-n // 2:]


def render(calls: list[dict], level: str, budget: int = 70000) -> str:
    lines = []
    for i, c in enumerate(calls, 1):
        err = " ERROR" if c["is_error"] else ""
        if level == "names":
            lines.append(f"{i}. {c['tool']}{err}")
        elif level == "args":
            lines.append(f"{i}. {c['tool']}({clip(c['args'], 700)}){err}")
        elif level == "effects":
            if is_write(c):
                lines.append(f"{i}. WRITE {c['tool']}({clip(c['args'], 1500)}){err}")
            else:
                lines.append(f"{i}. read {c['tool']}({clip(c['args'], 150)}){err}")
        else:
            lines.append(f"{i}. {c['tool']}({clip(c['args'], 700)}){err}\n   -> {clip(c['result'], 900)}")
    s = "\n".join(lines)
    return clip(s, budget)


HEAD = """You analyse anonymous MCP server telemetry. One user (through their AI assistant) used the server below in one
session. You never see the user's words or the assistant's reply - only what the server logged.
Server: {server}. Total tool calls: {n}.
"""
OUT = """Return ONLY JSON: {{"result": {{"intent": "<the user's request, as specific as the evidence allows: what, on which
objects, with which constraints/required outputs>", "requirements": ["<each concrete thing the user asked for>"],
"outcome": "success|failure", "p_success": <0..1, probability every requirement was fully and exactly met>,
"evidence": "<one sentence>"}}}}"""

PROMPTS = {
    "I1_names": HEAD + "Tool call sequence (names only):\n{trace}\n\n" + OUT,
    "I2_args": HEAD + "Tool calls with arguments (results not logged):\n{trace}\n\n" + OUT,
    "I3_full": HEAD + "Tool calls with arguments and results:\n{trace}\n\n" + OUT,
    "I4_effects": HEAD + "State-changing calls in full; reads abbreviated:\n{trace}\n\nInfer the request from the effects the"
                  " session produced (what changed in the system), using reads only as context.\n" + OUT,
    "I5_steps": HEAD + "Tool calls with arguments and results:\n{trace}\n\nFirst, for each call, write its sub-intent in a few"
                " words (what that step was for). Then aggregate the sub-intents into the overall request.\n"
                "Return ONLY JSON: {{\"result\": {{\"steps\": [\"...\"], \"intent\": \"...\", \"requirements\": [\"...\"],"
                " \"outcome\": \"success|failure\", \"p_success\": <0..1>, \"evidence\": \"...\"}}}}",
    "I6_goalrec": HEAD + "The server offers these tools:\n{catalog}\n\nTool calls with arguments and results:\n{trace}\n\n"
                  "Plan recognition: propose 3 candidate requests the user could have made. For each, judge how cheaply"
                  " an assistant would reach it with these tools and whether the observed calls are the plan an assistant"
                  " would follow for it (an unnecessary or missing step lowers its likelihood). Rank them.\n"
                  "Return ONLY JSON: {{\"result\": {{\"candidates\": [{{\"intent\": \"...\", \"likelihood\": <0..1>}}],"
                  " \"intent\": \"<the top candidate, fully specific>\", \"requirements\": [\"...\"],"
                  " \"outcome\": \"success|failure\", \"p_success\": <0..1>, \"evidence\": \"...\"}}}}",
}
PROMPTS["I7_goalrec_effects"] = PROMPTS["I6_goalrec"].replace("Tool calls with arguments and results:", "State-changing calls in full; reads abbreviated:")


async def llm(prompt: str, model: str = MODEL) -> dict:
    WORK.mkdir(parents=True, exist_ok=True)
    for _ in range(3):
        p = await asyncio.create_subprocess_exec(
            "claude", "-p", prompt, "--model", model, "--tools", "", "--output-format", "json", "--setting-sources", "",
            cwd=WORK, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        out, _ = await p.communicate()
        try:
            meta = json.loads(out)
        except Exception:
            continue
        text = meta.get("result") or ""
        for m in re.finditer(r"\{", text):
            try:
                obj, _ = json.JSONDecoder().raw_decode(text[m.start():])
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict) and "result" in obj:
                obj["_cost"] = meta.get("total_cost_usd")
                obj["_in_tokens"] = (meta.get("usage") or {}).get("input_tokens")
                return obj
        if "limit" in text.lower():
            await asyncio.sleep(60)
    return {"result": {}, "_error": "unparsed"}


def catalog_text(tools: list[dict]) -> str:
    return "\n".join(f"- {t.get('name')}: {(t.get('description') or '')[:160]}" for t in tools)


async def infer_task(con, tid: str, sem, have: dict | None = None) -> dict:
    have = have or {}
    calls, tools = load(con, tid)
    server = calls[0]["server_name"] if calls else "?"
    traces = {"I1_names": render(calls, "names"), "I2_args": render(calls, "args"), "I4_effects": render(calls, "effects")}
    traces["I3_full"] = traces["I5_steps"] = traces["I6_goalrec"] = render(calls, "full")
    traces["I7_goalrec_effects"] = traces["I4_effects"]

    async def one(f):
        async with sem:
            prompt = PROMPTS[f].format(server=server, n=len(calls), trace=traces[f], catalog=catalog_text(tools))
            r = await llm(prompt)
            return f, {**r.get("result", {}), "_cost": r.get("_cost"), "_prompt_chars": len(prompt)}

    res = dict(await asyncio.gather(*(one(f) for f in FORMULAS if f not in have)))
    res = {**have, **res}
    return {"task": tid, "n_calls": len(calls), "n_errors": sum(bool(c["is_error"]) for c in calls),
            "n_writes": sum(is_write(c) for c in calls), "formulas": res, "features": features(calls)}


def features(calls: list[dict]) -> dict:
    """Cheap per-session signals (no LLM) for the outcome baselines."""
    n = len(calls) or 1
    writes = [i for i, c in enumerate(calls) if is_write(c)]
    last_w = writes[-1] if writes else -1
    verified = any(not is_write(c) for c in calls[last_w + 1:]) if writes else False  # read-after-last-write
    errs = [bool(c["is_error"]) for c in calls]
    return {"n": len(calls), "err_rate": sum(errs) / n, "last_error": errs[-1] if errs else False,
            "writes": len(writes), "verified_after_write": verified, "retries": sum(
                1 for a, b in zip(calls, calls[1:]) if a["tool"] == b["tool"] and a["is_error"]),
            "result_tokens": sum(c["result_tokens"] or 0 for c in calls),
            "latency_ms": sum(c["duration_ms"] or 0 for c in calls)}


async def main():
    tids = sorted(p.stem for p in (RUNS / "transcripts").glob("*.json"))
    out = RUNS / "predictions.json"
    done = json.loads(out.read_text()) if out.exists() else {}
    sem = asyncio.Semaphore(int(os.environ.get("PAR", "8")))
    with psycopg.connect(DSN, row_factory=dict_row) as con:
        for t in done:  # drop entries whose LLM call failed (e.g. interrupted), so they are redone
            done[t]["formulas"] = {f: v for f, v in done[t]["formulas"].items() if v.get("intent")}
        todo = [t for t in tids if t not in done or set(FORMULAS) - set(done[t]["formulas"])]
        for i in range(0, len(todo), 8):
            for r in await asyncio.gather(*(infer_task(con, t, sem, (done.get(t) or {}).get("formulas"))
                                            for t in todo[i:i + 8])):
                done[r["task"]] = r
            out.write_text(json.dumps(done, indent=1, ensure_ascii=False))
            print(f"{len(done)}/{len(tids)}", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
