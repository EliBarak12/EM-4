"""Infer intent for every session from the capture DB only, judge blind against the real request, and aggregate per
server together with the MCPMark filesystem/postgres results.   -> runs/predictions.json, runs/judged.json, results.md

  TENANT=many RUNS_DIR=runs python ../mcpmark_capture/infer.py   (run first)
  python score.py
"""
import asyncio, json, os, sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).parent
os.environ.setdefault("RUNS_DIR", str(HERE / "runs"))
os.environ.setdefault("TENANT", "many")
sys.path.insert(0, str(HERE.parent / "mcpmark_capture"))
from infer import FORMULAS  # noqa: E402
from evaluate import judge  # noqa: E402

RUNS = HERE / "runs"
MAIN = ["I1_names", "I2_args", "I3_full", "I4_effects", "I6_goalrec"]


async def main():
    recs = {p.stem: json.loads(p.read_text()) for p in (RUNS / "transcripts").glob("*.json")}
    preds = json.loads((RUNS / "predictions.json").read_text())
    jp = RUNS / "judged.json"
    judged = json.loads(jp.read_text()) if jp.exists() else {}
    sem = asyncio.Semaphore(8)
    todo = [t for t in preds if t not in judged and preds[t]["n_calls"] > 0]
    for t, j in zip(todo, await asyncio.gather(*(judge(recs[t], preds[t], sem) for t in todo))):
        judged[t] = j
    jp.write_text(json.dumps(judged, indent=1))

    # rows: (server, session, recall per formula, score per formula, n_calls)
    rows = []
    for t, r in recs.items():
        n = preds.get(t, {}).get("n_calls", 0)
        j = judged.get(t)
        rows.append((r["svc"], t, n, {f: (j["by_formula"][f]["recall"] if j else 0.0) for f in FORMULAS},
                     {f: (j["by_formula"][f]["score"] if j else 0) for f in FORMULAS}))
    m4 = HERE.parent / "mcpmark_capture/runs"
    mrecs = {p.stem: json.loads(p.read_text()) for p in (m4 / "transcripts").glob("*.json")}
    mj = json.loads((m4 / "judged.json").read_text())
    for t, j in mj.items():
        rows.append((mrecs[t]["svc"] + " (MCPMark)", t, 1, {f: j["by_formula"][f]["recall"] for f in FORMULAS},
                     {f: j["by_formula"][f]["score"] for f in FORMULAS}))

    by = defaultdict(list)
    for r in rows:
        by[r[0]].append(r)
    L = ["# Intent recovery across 11 real MCP servers\n",
         f"{len(rows)} sessions: {len(recs)} on 9 servers set up here + {len(mj)} MCPMark sessions (filesystem, postgres). "
         "Truth = the user's request text, never seen by the formulas. Sessions with no tool call count as 0 (invisible).\n",
         "| server | sessions | no tool call | " + " | ".join(MAIN) + " | right task (I4 score>=2) |", "|---|---|---|" + "---|" * len(MAIN) + "---|"]
    macro = defaultdict(list)
    for srv in sorted(by):
        rs = by[srv]
        cells = []
        for f in MAIN:
            v = sum(r[3][f] for r in rs) / len(rs)
            macro[f].append(v)
            cells.append(f"{v:.0%}")
        right = sum((r[4]["I4_effects"] or 0) >= 2 for r in rs) / len(rs)
        macro["right"].append(right)
        L.append(f"| {srv} | {len(rs)} | {sum(r[2] == 0 for r in rs)} | " + " | ".join(cells) + f" | {right:.0%} |")
    L.append("| **average over servers** | | | " + " | ".join(f"**{sum(macro[f]) / len(macro[f]):.0%}**" for f in MAIN) +
             f" | **{sum(macro['right']) / len(macro['right']):.0%}** |")
    L.append("| average over sessions | " + str(len(rows)) + " | | " + " | ".join(f"{sum(r[3][f] for r in rows) / len(rows):.0%}" for f in MAIN) +
             f" | {sum((r[4]['I4_effects'] or 0) >= 2 for r in rows) / len(rows):.0%} |")
    best = {r[1]: max(MAIN, key=lambda f: r[3][f]) for r in rows}
    L.append("\nBest single formula per server: " + ", ".join(
        f"{s}: {max(MAIN, key=lambda f: sum(r[3][f] for r in by[s]))}" for s in sorted(by)))
    (HERE / "results.md").write_text("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    asyncio.run(main())
