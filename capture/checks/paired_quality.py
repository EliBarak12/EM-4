"""Run with PYTHONPATH pointing at a specific capture revision. No API calls or writes to the source datasets."""

import asyncio
import json
import re
import sqlite3
import sys
import tempfile
from collections import Counter
from contextlib import closing
from pathlib import Path
from zipfile import ZipFile

from mcp_capture import worker
from mcp_capture.config import Config
from mcp_capture.insight import Store, _ts
from mcp_capture.middleware import capture
from mcp_capture.reconstruct import validate

ROOT = Path(__file__).resolve().parents[2] / "experiments"
PACKAGED = ROOT / "original100"
SEMANTIC = Path(__file__).resolve().parent / "semantic"


def load(path):
    return json.loads(path.read_text())


async def worker_replay():
    """Use the same full-trace plans on both revisions. Only grade an exact match to an archived decision."""
    counts = Counter()
    with ZipFile(PACKAGED / "records.zip") as z, tempfile.TemporaryDirectory() as temp:
        temp = Path(temp)
        cfg = Config(
            sink="sqlite:///" + str(temp / "eval.db"), tenant="paired", level=3, hash_salt="test-only"
        )
        rows = {}
        async with capture(cfg) as host:
            for folder in sorted((PACKAGED / "engine").iterdir()):
                if not (folder / "responses.json").exists():
                    continue
                server = folder.name
                predictions = load(folder / "responses.json")
                for key, trial in load(folder / "results.json").items():
                    replay = trial["replay"]
                    assert len(replay["proposals"]) == 1
                    plans = predictions[replay["proposals"][0]]["result"]["plans"]
                    label = f"{server}-{key}"
                    path = f"replay/{server}/{key}/"
                    db = temp / "source.db"
                    db.write_bytes(z.read(path + "capture.sqlite"))
                    with closing(sqlite3.connect(db.as_uri() + "?immutable=1", uri=True)) as src:
                        intervals = src.execute(
                            "SELECT ts_start,ts_end,gen_ai_tool_name FROM mcp_events WHERE mcp_method_name='tools/call' ORDER BY ts_start,rowid"
                        ).fetchall()
                    actions = z.read(path + "actions.jsonl").splitlines()
                    for line, (a, b, tool) in zip(actions, intervals, strict=True):
                        (name, args), result = json.loads(line)
                        assert name == tool
                        host.record(
                            label,
                            tool,
                            args,
                            _ts(a).timestamp(),
                            _ts(b).timestamp(),
                            actor="isolated",
                            failed=result.get("isError", False),
                            observed_result=result,
                        )
                    rows[label] = (server, key, plans, len(actions))
        await worker.initialize(cfg.sink)
        s = Store(cfg.sink)
        try:
            s.db.execute("UPDATE mcp_work SET touched=0")
            assert s.q("SELECT count(*) FROM mcp_events")[0][0] == 225
            await worker.run(cfg, profiles={k: v[2] for k, v in rows.items()}, once=True)
            assert s.q("SELECT count(*) FROM mcp_pending") == [(0,)]
            for label, (server, key, _, n) in rows.items():
                actual = s.q(
                    "SELECT n_calls,intent,reason_code FROM mcp_intents WHERE server_name=?", (label,)
                )
                assert sum(t[0] for t in actual) == n
                counts["requests"] += 1
                counts["calls"] += n
                counts["exact_groups"] += int(len(actual) == 1)
                counts["likely_requests"] += any(t[1] for t in actual)
                counts.update("reason_" + t[2] for t in actual)
                if len(actual) != 1 or not actual[0][1]:
                    continue
                judge = PACKAGED / "judges" / server
                ref = load(judge / "map.json")[key]["replay"]
                if load(judge / "input.json")[ref]["goals"] == [actual[0][1]]:
                    counts["graded_likely"] += 1
                    counts["matched"] += load(judge / "grades.json")[ref]["match"]
        finally:
            s.db.close()
    return dict(counts)


def leaves(x):
    if isinstance(x, dict):
        for v in x.values():
            yield from leaves(v)
    elif isinstance(x, list):
        for v in x:
            yield from leaves(v)
    elif type(x) in (str, int, float) and str(x).strip():
        yield x


def citation(calls, goal):
    """Deterministic adapter for archived predictions that don't contain citations.
    Prefer the longest complete argument value appearing in the prediction.
    No access to prompts, grades, criteria or reference answers.
    """
    matches = []
    for i, c in enumerate(calls):
        for v in leaves(c["arguments"]):
            if re.search(r"(?<!\w)" + re.escape(str(v)) + r"(?!\w)", goal, re.I):
                matches.append((len(str(v)), i, v))
    if matches:
        _, i, v = max(matches, key=lambda x: x[:2])
        return i, v
    # Only cite a tool when a token from its name appears in the candidate itself.
    for i, c in enumerate(calls):
        tokens = re.findall("[a-zA-Z]{3,}", c["tool"].lower())
        if set(tokens).intersection(re.findall("[a-zA-Z]{3,}", goal.lower())):
            return i, c["tool"]
    return 0, None


def validator_replay():
    sys.path.insert(0, str(SEMANTIC))
    from evaluate import score

    cfg = Config(hash_salt="test-only")
    stats = {}
    for row in score(SEMANTIC / "observations"):
        calls = load(ROOT / "transfer100" / row["server"] / "traces.json")[row["trace"]]["calls"]
        facts = [
            dict(id=f"1.{i + 1}", tool=c["tool"], failed=c["error"], truncated=False)
            for i, c in enumerate(calls)
        ]
        for name, pred in row["methods"].items():
            counts = stats.setdefault(name, Counter())
            goal = pred["goal"]
            i, quote = citation(calls, goal)
            ref = f"1.{i + 1}"
            answer = dict(status=pred["status"], goal=goal, call=ref, quote=quote)
            opened = {ref + ".arguments": json.dumps(calls[i]["arguments"], ensure_ascii=False)}
            out = validate({"turns": {"1": facts}}, opened, {"1": answer}, cfg)["1"]
            counts[out["status"]] += 1
            if out["status"] == "unknown":
                continue
            counts["reported"] += 1
            counts["both_full"] += all(g == "123" for g in pred["grades"])
            counts["both_some_no_extra"] += all(g != "-" and "!" not in g for g in pred["grades"])
            counts["any_extra"] += any("!" in g for g in pred["grades"])
            counts["likely_both_full"] += out["status"] == "likely" and all(
                g == "123" for g in pred["grades"]
            )
            counts["changed_text"] += out["goal"] != goal
    return stats


if __name__ == "__main__":
    print(
        json.dumps(
            {"packaged": asyncio.run(worker_replay()), "validation": validator_replay()},
            sort_keys=True,
            indent=2,
        )
    )
