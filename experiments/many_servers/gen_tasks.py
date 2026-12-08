"""Write realistic user requests for each real server (a separate model writes them; the formulas never see them).
  python gen_tasks.py -> tasks.json"""
import asyncio, json, sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "mcpmark_capture"))
from infer import llm  # noqa: E402
import servers as SV  # noqa: E402

PROMPT = """You write test requests for an AI assistant that has ONE tool server connected: {server}.
What the server holds: {note}
Its tools: {tools}

Write 10 different requests that real users of this kind of server would send in a chat. Requirements:
- Each must be answerable or doable with this server and this data (use the real names, ids, dates above).
- Vary them: quick lookups, multi-step analysis, comparisons, and requests that change something (if the tools allow);
  some short and casual, some detailed with several constraints (formats, thresholds, names of outputs).
- Two of the 10 written in Hebrew, the rest in English.
- Never name the tools; write as a user, not a developer. No numbering inside the text.
Return ONLY JSON: {{"result": {{"tasks": ["<request 1>", "..."]}}}}"""


async def one(name, sem):
    cat = json.loads((HERE / "catalogs" / f"{name}.json").read_text())
    tools = "; ".join(f"{t['name']}: {(t.get('description') or '')[:90]}" for t in cat)[:6000]
    async with sem:
        r = await llm(PROMPT.format(server=name, note=SV.DATA_NOTE[name], tools=tools), model="claude-opus-5-5")
    return name, (r.get("result") or {}).get("tasks") or []


async def main():
    sem = asyncio.Semaphore(9)
    out = []
    for name, tasks in await asyncio.gather(*(one(n, sem) for n in SV.DATA_NOTE)):
        print(name, len(tasks))
        out += [{"id": f"{name}.{i:02d}", "server": name, "text": t} for i, t in enumerate(tasks, 1)]
    (HERE / "tasks.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))


asyncio.run(main())
