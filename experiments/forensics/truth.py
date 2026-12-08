"""Ground truth for turn segmentation: which server-logged call belongs to which user message.

Source of truth = the Claude Code session files of the Experiment 2/3 assistant runs (they hold the timestamp of every
user message and every tool_use). Observation = the server-side call logs (experiments/mcp_mocks/logs/calls*.jsonl),
which is all a stateless MCP server sees. We match each log stream (server, actor) to its assistant session and label
every logged call with the index of the user turn it answered.   -> runs/streams.json
"""
import glob, json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).parent
SESS = Path("/root/.claude/projects/-home-user-EM-4-experiments-mcp-mocks-runs-work")
LOGS = HERE.parent / "mcp_mocks/logs"


def ts(s):
    s = s.replace("Z", "+00:00")
    d = datetime.fromisoformat(s)
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()


def key(tool, args):
    return tool + "|" + json.dumps(args, sort_keys=True, ensure_ascii=False)


def sessions():
    out = []
    for f in glob.glob(str(SESS / "*.jsonl")):
        turns, uses, texts = [], [], []
        for line in open(f):
            d = json.loads(line)
            m = d.get("message") or {}
            c = m.get("content")
            if d.get("type") == "user":
                is_text = isinstance(c, str) or (isinstance(c, list) and any(x.get("type") == "text" for x in c)
                                                  and not any(x.get("type") == "tool_result" for x in c))
                if is_text:
                    turns.append(ts(d["timestamp"]))
                    texts.append(c if isinstance(c, str) else "\n".join(x.get("text", "") for x in c if x.get("type") == "text"))
            elif d.get("type") == "assistant" and isinstance(c, list):
                for x in c:
                    if x.get("type") == "tool_use" and x["name"].startswith("mcp__"):
                        uses.append((ts(d["timestamp"]), x["name"].split("__", 2)[2], x.get("input") or {}))
        if uses:
            out.append({"file": Path(f).stem, "turns": turns, "texts": texts, "uses": uses})
    return out


def streams():
    g = defaultdict(list)
    for f in sorted(LOGS.glob("calls*.jsonl")):
        for line in open(f):
            r = json.loads(line)
            g[(f.stem, r["server"], r["actor"])].append(r)
    for v in g.values():
        v.sort(key=lambda r: r["ts"])
    return g


def main():
    S, G = sessions(), streams()
    index = defaultdict(list)  # call key -> sessions using it
    for i, s in enumerate(S):
        for t, tool, args in s["uses"]:
            index[key(tool, args)].append((i, t))
    out, unmatched = [], 0
    for (log, server, actor), calls in G.items():
        votes = defaultdict(int)
        for r in calls:
            for i, t in index.get(key(r["tool"], r["args"]), []):
                if abs(t - ts(r["ts"])) < 120:
                    votes[i] += 1
        if not votes:
            unmatched += 1
            continue
        i = max(votes, key=votes.get)
        s = S[i]
        if votes[i] < 0.6 * len(calls) or len(s["turns"]) == 0:
            unmatched += 1
            continue
        rows = []
        for r in calls:
            t = ts(r["ts"])
            turn = sum(1 for u in s["turns"] if u <= t + 0.5) - 1
            rows.append({"t": t, "tool": r["tool"], "args": r["args"], "error": bool(r.get("error")),
                         "latency_ms": r.get("latency_ms"), "result_chars": len(json.dumps(r.get("result"), ensure_ascii=False)),
                         "turn": max(turn, 0)})
        out.append({"stream": f"{log}:{server}:{actor}", "server": server, "session": s["file"],
                    "n_user_turns": len(s["turns"]), "user_messages": s["texts"], "calls": rows})
    (HERE / "runs").mkdir(exist_ok=True)
    (HERE / "runs/streams.json").write_text(json.dumps(out, ensure_ascii=False))
    nt = [len({c["turn"] for c in o["calls"]}) for o in out]
    print(f"{len(out)} streams matched, {unmatched} unmatched; calls={sum(len(o['calls']) for o in out)}; "
          f"streams with >1 turn containing calls: {sum(n > 1 for n in nt)}; total turn-segments: {sum(nt)}")


if __name__ == "__main__":
    main()
