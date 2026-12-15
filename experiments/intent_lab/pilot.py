"""Build a paired, blinded 11-turn pilot and replay the frozen model outputs.

Run from the repository root. --pack DIR writes separate prompts and references.
"""
import argparse
import asyncio
import hashlib
import json
import sys
from datetime import datetime, timedelta, timezone
from itertools import groupby
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "capture"))
sys.path.insert(0, str(HERE.parent / "mcp_mocks"))
from mcp_capture.insight import Call, build_prompt
from mcp_capture.recognition import explain
from specs.catalog import SERVERS


def cases():
    streams = json.loads((HERE.parent / "forensics/runs/streams.json").read_text(encoding="utf8"))
    for server, spec in sorted(SERVERS.items()):
        choices = []
        for s in streams:
            if s["server"] != server:
                continue
            for turn, events in groupby(s["calls"], lambda c: c["turn"]):
                digest = hashlib.sha256(f"71|{s['stream']}|{turn}".encode()).hexdigest()
                choices.append((digest, s["user_messages"][turn], list(events)))
        key, text, events = min(choices)
        calls = []
        for i, c in enumerate(events):
            t = datetime.fromtimestamp(c["t"], timezone.utc)
            calls.append(Call(str(i), "pilot", server, "test", "test", t,
                              t + timedelta(milliseconds=c["latency_ms"]), c["tool"],
                              c["args"], None, c["error"]))
        yield key[:8], text, calls, spec["tools"]


async def packet(path):
    path.mkdir(exist_ok=True)
    refs = {}
    for key, text, calls, tools in cases():
        async def proposal(prompt):
            original = prompt.split("Recover the requested end state")[0] + (
                "Do not include secrets or identifiers in prose. Do not predict task completion.\n"
                "Return ONLY JSON" + prompt.split("Return ONLY JSON", 1)[1])
            (path / (key + ".B")).write_text(original, encoding="utf8")
            (path / (key + ".C")).write_text(prompt, encoding="utf8")
        await explain(calls, tools=tools, propose=proposal)
        (path / (key + ".A")).write_text(build_prompt(calls[0].server, calls, tools), encoding="utf8")
        refs[key] = text
    (path / "refs.json").write_text(json.dumps(refs, indent=2, ensure_ascii=False), encoding="utf8")


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def side(key):
    return "XY" if int(key, 16) % 2 else "YX"


async def replay(answers, arm="B"):
    """Both prompts receive identical call slices. Compare requirement lists, not outcomes."""
    summaries, packets = {}, {}
    for key, text, calls, tools in cases():
        a = answers["A"][key]["result"]
        b = answers[arm][key]["result"]

        async def proposer(_):
            return b

        report = await explain(calls, tools=tools, propose=proposer)
        left, right = side(key)
        packets[key] = {left: a["requirements"], right: [x["claim"] for x in report["possible_requirements"]]}
        summaries[key] = (calls[0].server, report, text)
    return summaries, packets


def evaluate(summaries, grades):
    truth = read(HERE / "pilot_truth.json")
    assert set(truth) == set(summaries) == set(grades)
    rows = []
    for key in sorted(summaries):
        name, report, _ = summaries[key]
        n = len(truth[key])
        counts = []
        for arm in side(key):
            grade = grades[key][arm]
            hit = grade["hit"]
            assert len(hit) == len(set(hit)) and all(1 <= i <= n for i in hit)
            counts.extend([len(hit), len(grade["extra"])])
        rows.append((name, n, *counts, report["source"], report["likely_goal"] is not None))
    print("| Server | Reference | I6 hits | I6 extra | New hits | New extra | Single goal shown |")
    print("|---|---:|---:|---:|---:|---:|---|")
    for name, n, ha, xa, hb, xb, source, shown in rows:
        print(f"| {name} | {n} | {ha} | {xa} | {hb} | {xb} | {'yes' if shown else 'no'} |")
    print()
    n = sum(row[1] for row in rows)
    for method, idx in (("I6", 2), ("New", 4)):
        h, x = (sum(row[j] for row in rows) for j in [idx, idx + 1])
        print(f"- {method} matched {h}/{n} with {x} extra. Precision {h/max(h+x,1):.1%}, recall {h/n:.1%}, F1 {2*h/(h+x+n):.1%}.")
    print(f"- Valid proposals {sum(row[6]=='model_hypotheses' for row in rows)}/{len(rows)}. "
          f"A single goal was shown on {sum(row[7] for row in rows)}/{len(rows)} turns.")
    import random
    rng = random.Random(71)
    def diffs(sample):
        n, ha, xa, hb, xb = [sum(row[j] for row in sample) for j in range(1, 6)]
        return hb/max(hb+xb, 1) - ha/max(ha+xa, 1), (hb-ha)/n, 2*hb/(n+hb+xb) - 2*ha/(n+ha+xa)
    boots = [diffs(rng.choices(rows, k=len(rows))) for _ in range(10000)]
    for idx, label in enumerate(["precision", "recall", "F1"]):
        values = sorted(s[idx] * 100 for s in boots)
        print(f"- New minus I6 {label} {100*diffs(rows)[idx]:+.1f} pp [{values[249]:+.1f}, {values[9749]:+.1f}].")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--revised", action="store_true")
    ap.add_argument("--pack", type=Path)
    ap.add_argument("--mask", type=Path)
    args = ap.parse_args()
    if args.pack:
        asyncio.run(packet(args.pack))
    else:
        answers = read(HERE / "pilot_outputs.json")
        summaries, masked = asyncio.run(replay(answers, "C" if args.revised else "B"))
        if args.mask:
            args.mask.write_text(json.dumps(masked, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf8")
        else:
            grades = read(HERE / "pilot_grades.json")
            if args.revised:
                revised = read(HERE / "pilot_revision.json")
                for key in grades:
                    grades[key][side(key)[1]] = revised[key]
            evaluate(summaries, grades)
