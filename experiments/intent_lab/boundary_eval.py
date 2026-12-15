"""Reproduce the boundary audit using stdlib only. No API or private transcript is required."""
from __future__ import annotations

import json
import math
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import mean

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "capture"))
from mcp_capture.boundaries import infer_boundaries
from mcp_capture.insight import Call, fit_turn_gap, gaps


def read_streams():
    rows = []
    for idx, s in enumerate(json.loads((HERE.parent / "forensics/runs/streams.json").read_text())):
        calls, truth = [], []
        for j, c in enumerate(s["calls"]):
            t = datetime.fromtimestamp(c["t"], timezone.utc)
            end = t + timedelta(milliseconds=c["latency_ms"] or 0)
            calls.append(Call(str(j), "lab", s["server"], str(idx), str(idx), t, end,
                              c["tool"], None, None, c["error"]))
            if j:
                truth.append(int(c["turn"] != s["calls"][j-1]["turn"]))
        rows.append((calls, truth))
    return rows


def perturb(rows, mode, seed=7):
    """Alter only call timing; reconstruct timestamps before computing any feature."""
    from dataclasses import replace

    rng = random.Random(seed)
    pool = [g for calls, _ in rows for g in gaps(calls)]
    rng.shuffle(pool)
    rng.seed(seed)
    output = []
    for calls, labels in rows:
        stream = [calls[0]]
        for c, y, gap in zip(calls[1:], labels, gaps(calls)):
            if mode == "slow":
                # Same delay distribution as forensics/segment.py, including bursts.
                pause = rng.lognormvariate(math.log(25), 1.0) if y else rng.lognormvariate(math.log(8), 1.2)
                delay = gap + pause
            elif mode == "shuffle":
                delay = pool.pop()
            else:
                raise ValueError(mode)
            t = stream[-1].ts_end + timedelta(seconds=delay)
            stream.append(replace(c, ts=t, ts_end=t + (c.ts_end - c.ts)))
        output.append((stream, labels))
    return output


def design(calls):
    # Features are computed from observations after perturbation. No server,
    # actor ID, text, task ID, tool identity or pre-perturbation burst flag.
    return [(1.0, math.log1p(t), float(t < 0.5), float(a.tool == b.tool), float(a.is_error))
            for a, b, t in zip(calls, calls[1:], gaps(calls))]


def logistic(x, weights):
    z = sum(a*b for a, b in zip(x, weights))
    return 1 / (1 + math.exp(-max(-40, min(40, z))))


def fit(rows):
    """Small ridge logistic reference model. Fixed unit L2 penalty, Newton updates."""
    n = len(rows[0][0])
    weights = [0.0] * n
    for _ in range(20):
        # Augmented positive definite information matrix [H | -gradient].
        matrix = [[float(i == j) for j in range(n)] + [-weights[i]] for i in range(n)]
        for x, y in rows:
            p = logistic(x, weights)
            for i, row in enumerate(matrix):
                row[-1] += x[i] * (y - p)
                v = x[i] * p * (1 - p)
                for j in range(n):
                    row[j] += v * x[j]
        for i in range(n):
            pivot = matrix[i][i]
            matrix[i] = [a / pivot for a in matrix[i]]
            for j in range(n):
                if i != j:
                    scale = matrix[j][i]
                    matrix[j] = [a - scale*b for a, b in zip(matrix[j], matrix[i])]
        delta = [row[-1] for row in matrix]
        weights = [w + d for w, d in zip(weights, delta)]
        if max(map(abs, delta)) < 1e-7:
            break
    return weights


def train_by_server(rows):
    samples = [(calls[0].server, list(zip(design(calls), truth))) for calls, truth in rows]
    return {held: fit([pair for server, observations in samples if server != held for pair in observations])
            for held in sorted({server for server, _ in samples})}


def assess(rows, models):
    threshold = fit_turn_gap([calls for calls, _ in rows])
    scores = {}
    for calls, truth in rows:
        decisions = infer_boundaries(calls)
        by_method = {
            "I6 default": [float(g >= threshold or g >= 1800) for g in gaps(calls)],
            "Fixed 3 s": [float(g >= 3) for g in gaps(calls)],
            "Fixed prior only": [g*g/(g*g + 40) for g in gaps(calls)],
            "Causal prior": [b.probability for b in decisions],
            "Logistic, held-out server": [logistic(x, models[calls[0].server]) for x in design(calls)],
        }
        for name, probs in by_method.items():
            assert len(probs) == len(truth)
            scores.setdefault(name, []).append((truth, probs))
    return scores, threshold


def metrics(pairs):
    data = [(y, p) for truth, probs in pairs for y, p in zip(truth, probs)]
    tp = sum(y and p >= .5 for y, p in data)
    fp = sum(not y and p >= .5 for y, p in data)
    fn = sum(y and p < .5 for y, p in data)
    p = tp / max(1, tp + fp)
    r = tp / max(1, tp + fn)
    f1 = 2 * tp / max(1, 2 * tp + fp + fn)
    exact = mean([int(p >= 0.5) for p in probs] == truth for truth, probs in pairs)
    brier = mean((y - p) ** 2 for y, p in data)
    ece = 0.0
    for i in range(10):
        values = [y - p for y, p in data if min(int(10*p), 9) == i]
        ece += abs(sum(values)) / len(data)
    subset = [(y, p) for y, p in data if p < .2 or p > .8]
    coverage = len(subset) / len(data)
    risk = mean((p >= .5) != y for y, p in subset) if subset else float("nan")
    mixed, groups = 0, len(pairs)
    for truth, probs in pairs:
        contaminated = False
        for y, score in zip(truth, probs):
            if score >= 0.5:
                mixed += int(contaminated)
                groups += 1
                contaminated = False
            elif y:
                contaminated = True
        mixed += int(contaminated)
    return (f"{tp} / {fp} / {fn} | {mixed}/{groups} | {p:.1%} | {r:.1%} | {f1:.3f} | {exact:.1%} | "
            f"{brier:.3f} | {ece:.3f} | {coverage:.1%} | {risk:.1%}")


def paired_intervals(rows, scores, repeats=5000):
    """Refit-free paired cluster bootstrap on fixed predictions, grouping by server."""
    base = "Causal prior"
    blocks = {}
    for name, pairs in scores.items():
        counts = {}
        for (calls, _), (truth, probs) in zip(rows, pairs):
            server = calls[0].server
            tp, raw, positive = counts.get(server, (0, 0, 0))
            counts[server] = (tp + sum(y and p >= .5 for y, p in zip(truth, probs)),
                              raw + sum(truth), positive + sum(p >= .5 for p in probs))
        blocks[name] = counts
    diffs = {name: [] for name in scores if name != base}
    rng = random.Random(71)
    keys = sorted(blocks[base])
    for _ in range(repeats):
        sample = rng.choices(keys, k=len(keys))
        f1s = {}
        for name, counts in blocks.items():
            tp, raw, positive = zip(*(counts[k] for k in sample))
            f1s[name] = 2 * sum(tp) / max(1, sum(raw) + sum(positive))
        for name in diffs:
            diffs[name].append(f1s[base] - f1s[name])
    intervals = []
    for name, values in diffs.items():
        values.sort()
        intervals.append(f"{name} [{values[repeats//40]:+.3f}, {values[-repeats//40-1]:+.3f}]")
    return intervals


def main():
    raw = read_streams()
    models = train_by_server(raw)
    n_calls = sum(len(c) for c, _ in raw)
    n_server = len(models)
    n_true = sum(sum(y) for _, y in raw)
    text = ["# How often does one group contain multiple user messages?",
            "", f"{len(raw)} simulated conversations across {n_server} mock servers contain {n_calls} calls, "
            f"{n_calls - len(raw)} adjacent pairs and {n_true} labeled turn changes. "
            "These are previously studied fixtures. No human benchmark or fresh LLM inference is implied.",
            "", "Run `python experiments/intent_lab/boundary_eval.py` with Python 3.10+ and default capture settings. "
            "The script reads `experiments/forensics/runs/streams.json`. It supplies a unique actor for each known "
            "stream, so this experiment cannot evaluate whether separate conversations were grouped correctly. "
            "Calls from turns without tools leave no boundary to detect. The classifier sees no argument values, results, "
            "user messages, actor IDs or scenario identifiers.",
            "", "## Methods", "",
            "- **I6 default** uses the existing batch gap fit and idle cutoff. **Fixed 3 s** is the prior repository's "
            "fast simulation baseline. Both produce hard 0 or 1 scores for comparison.",
            "- **Fixed prior only** applies the fallback’s initial timing odds to the previous call gap without "
            "history, tool or error adjustments. It isolates what the additional assumptions contribute.",
            "- **Causal prior** is the opt-in fallback in `boundaries.py`. It uses only observed past and current calls, "
            "including the latest finishing concurrent call. Different-tool starting odds are (idle seconds / √40)². "
            "The 2 s and 20 s anchors are assumptions. A previous error halves the odds, otherwise the same tool "
            "multiplies them by 0.75. The last 32 non-burst gaps move the scale toward their median with four prior "
            "observations and a capped multiplier from 0.5 to 4. A factor-of-two sensitivity test marks borderline "
            "scores as uncertain. Missing completion or overlapping work adds uncertainty. Separate actors and unlinked "
            "anonymous events are isolated by policy. A 30-minute timeout is a hard cutoff.",
            "- **Logistic** is an offline reference. For each server it fits all other servers' original examples only, "
            "with unit ridge penalty, intercept, log(1 + gap), burst under 0.5 s, same-tool indicator and previous error. "
            "All variants of the held-out server stay out of training. Parameters stay frozen during timing shifts. "
            "These folds share a simulator and assistant family. No human calibration follows from this test.",
            "", "## Results", "",
            "TP / FP / FN count true, extra and missed boundaries. Mixed counts groups spanning several labeled turns over all inferred groups. Exact requires every boundary position to match "
            "within a stream. Brier and 10-bin expected calibration error (ECE) are lower when better. "
            "Coverage keeps scores outside [0.2, 0.8]. Risk is their error rate across all retained pairs, including "
            "non-boundaries. Coverage is a diagnostic, separate from operational isolation and missing-end flags.",
            "", "Each interval is the 95% percentile range of paired F1 differences, causal prior minus comparator, "
            "resampling 15 servers with replacement 5,000 times (seed 71). All traces of a server stay together. "
            "Intervals condition on the predictions and timing perturbation, excluding new simulator draws, model "
            "refitting and uncertainty about transfer to people."]
    for name, rows in (("Original timestamps", raw), ("Slower calls", perturb(raw, "slow")),
                       ("Shuffled idle times", perturb(raw, "shuffle"))):
        scores, gap = assess(rows, models)
        text += ["", f"### {name}", "", f"I6 fitted gap {gap:.2f} s.", "",
                 "| Method | TP / FP / FN | Mixed | Precision | Recall | F1 | Exact | Brier | ECE | Coverage | Risk |",
                 "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
        text += [f"| {method} | {metrics(pairs)} |" for method, pairs in scores.items()]
        text += ["", "Paired F1 differences against " + ", ".join(paired_intervals(rows, scores)) + "."]
    text += ["", "## Interpretation", "",
             "The slower variant adds independent lognormal delays with median 8 s within turns and 25 s across "
             "turns, log standard deviations 1.2 and 1.0, seed 7. This deliberately uses labels to construct a "
             "synthetic shift. All features, including burst flags, are then recomputed from perturbed timestamps. "
             "The shuffle uses seed 7 to permute the full pool of gaps across pairs, breaking the timing signal. "
             "Neither variant is an independent sample of human conversations.",
             "", "Most of the original improvement comes from changing the assumed time scale. On the original "
             "timestamps the interval against the fixed prior spans zero. Under slower calls the adaptive policy "
             "recovers more changes than I6 but inserts more false splits, and the F1 difference against I6 spans "
             "zero. When idle times are shuffled, timing alone carries little information.",
             "", "Keep the fallback experimental. Human users, client scheduling, long reasoning pauses and concurrent "
             "threads can defeat timing. Validate on held-out consenting users and clients before assigning statistical "
             "confidence. Compare false merges against false splits and inspect ambiguous spans with both groupings. "
             "A grouping decision cannot establish that a user approved a write."]
    out = HERE / "boundary_results.md"
    out.write_text("\n".join(text) + "\n", encoding="utf-8")
    print(out.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
