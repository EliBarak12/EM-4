"""Recompute a manual probe of stored outputs. Run with --inspect git.06 to review a mapping."""
from __future__ import annotations

import argparse
import hashlib
import json
import random
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = HERE.parent / "many_servers" / "runs"
METHODS = {"I2": "I2_args", "I3": "I3_full", "I6": "I6_goalrec"}


def read(path, expected=None):
    data = path.read_bytes()
    if expected and hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest() != expected:
        raise ValueError(f"{path.name} changed. Re-annotate before scoring.")
    return json.loads(data)


def load():
    refs = read(HERE / "atomic_truth.json", "d53542252004dae5ef44ea3185e2bd554a831c3b00c73642afb5c3e017aa2146")
    preds = read(RUNS / "predictions.json", "e679e5ef17534ed4b732f7163ff92514a9502153876b03974c20beae1b43b3e0")
    labels = read(HERE / "atomic_annotations.json")
    assert set(refs) == set(labels) == {k for k in preds if k.startswith(("git.", "fetch."))}
    for key, row in labels.items():
        def verify(ids):
            assert len(ids) == len(set(ids)) and all(1 <= x <= len(refs[key]) for x in ids), key

        methods = preds[key]["formulas"]
        for name, formula in METHODS.items():
            assert methods[formula]["intent"]
            hits, extras = row[name]
            verify(hits)
            assert len(extras) == len(set(extras)) and all(isinstance(x, str) and x for x in extras)
        assert len(row["candidates"]) == len(methods["I6_goalrec"]["candidates"]) == 3
        for hit_list in row["candidates"]:
            verify(hit_list)
    return refs, labels, preds


def inspect(key, refs, labels, preds):
    print(key, read(RUNS / "transcripts" / (key + ".json"))["prompt"])
    for i, requirement in enumerate(refs[key], 1):
        print(f"{i}. {requirement}")
    methods = preds[key]["formulas"]
    for name, formula in METHODS.items():
        print(name, methods[formula]["intent"])
        print("  matches, extra claims", labels[key][name])
    for i, c in enumerate(methods["I6_goalrec"]["candidates"]):
        print("Rank", i + 1, c["intent"])
        print("  matches", labels[key]["candidates"][i])


def report(refs, labels):
    by_service = [[k for k in refs if k.startswith(s)] for s in ("fetch.", "git.")]
    print("| Slice | Method | Matched | Extra | Reference | Precision | Recall | F1 |")
    print("|---|---|---:|---:|---:|---:|---:|---:|")
    for sample in by_service + [list(refs)]:
        sl = sample[0].split(".")[0] if len(sample) < len(refs) else "both"
        total = sum(len(refs[k]) for k in sample)
        for name in METHODS:
            hits = sum(len(labels[k][name][0]) for k in sample)
            extra = sum(len(labels[k][name][1]) for k in sample)
            precision = hits / (hits + extra) if (hits + extra) else 0
            recall = hits / total
            f1 = 2 * hits / (total + hits + extra)
            print(f"| {sl} | {name} | {hits} | {extra} | {total} | {precision:.1%} | {recall:.1%} | {f1:.1%} |")
    print()
    for n in (1, 2, 3):
        hits = {k: max(map(len, labels[k]["candidates"][:n])) for k in refs}
        exact = sum(v == len(refs[k]) for k, v in hits.items())
        print(f"* I6 best single candidate at k={n} recovers {sum(hits.values())}/{total} atoms. "
              f"All atoms covered in {exact}/{len(refs)} requests.")
    for baseline in ("I2", "I3"):
        def delta(keys):
            return sum(len(labels[k]["I6"][0]) - len(labels[k][baseline][0]) for k in keys) / sum(
                len(refs[k]) for k in keys)
        rng = random.Random(735)
        draws = sorted(delta([k for s in by_service for k in rng.choices(s, k=len(s))]) for _ in range(10000))
        print(f"* I6 minus {baseline} micro recall, {delta(refs)*100:+.1f} percentage points "
              f"(95% task bootstrap interval {draws[249]*100:+.1f} to {draws[9749]*100:+.1f}).")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inspect", help="Request key, such as fetch.05, or 'all'")
    args = parser.parse_args()
    refs, labels, preds = load()
    if args.inspect:
        for key in refs if args.inspect == "all" else [args.inspect]:
            inspect(key, refs, labels, preds)
    else:
        report(refs, labels)
