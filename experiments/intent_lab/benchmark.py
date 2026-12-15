"""Audit frozen EM-4 predictions. No network, paid inference, or database.

Python 3.10+. Run from any directory. Writes a Markdown report to stdout.
"""
from __future__ import annotations

import json
import math
import random
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from statistics import fmean, pstdev

ROOT = Path(__file__).resolve().parents[1]
BASE = "I6_goalrec"
ARGS = "I2_args"
BOOTSTRAPS = 5000


@dataclass
class Record:
    id: str
    server: str
    task: str
    prompt: str
    n_req: int
    judged: dict
    estimates: dict
    features: dict
    passed: bool | None

    @property
    def specific(self):
        return self.judged[BASE]["score"] == 3

    @property
    def recall(self):
        return self.judged[BASE]["recall"]


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def load():
    rows = []
    for dataset in ("many_servers", "mcpmark_capture"):
        folder = ROOT / dataset / "runs"
        judged, predictions = (read(folder / f"{name}.json") for name in ("judged", "predictions"))
        if judged.keys() != predictions.keys() or set(judged) != {p.stem for p in (folder / "transcripts").glob("*.json")}:
            raise ValueError(f"Incomplete join in {folder}")
        for key in sorted(judged):
            truth = read(folder / "transcripts" / f"{key}.json")
            # Match the stored evaluator's prompt extraction. Only used to audit repeated rubrics.
            prompt = truth["prompt"].split("\n\nThe files are in the directory:")[0][:12000]
            j, p = judged[key], predictions[key]
            rows.append(Record(key, truth["svc"], key.removesuffix("~haiku"), prompt, j["n_req"],
                               j["by_formula"], p["formulas"], p["features"], truth["verify_pass"]))
    if len(set(r.id for r in rows)) != len(rows):
        raise ValueError("Duplicate session ID")
    return rows


def groups(rows, key):
    out = defaultdict(list)
    for r in rows:
        out[key(r)].append(r)
    return out


def servers(rows):
    return groups(rows, lambda r: r.server)


def macro(rows, metric):
    return fmean(fmean(metric(r) for r in group) for group in servers(rows).values())


def paired(rows, difference):
    """Fixed-server macro difference. Resample tasks with both assistant runs intact."""
    blocks = []
    for group in servers(rows).values():
        blocks.append([(sum(difference(r) for r in task), len(task))
                       for task in groups(group, lambda r: r.task).values()])
    rng = random.Random(71)
    draws = []
    for _ in range(BOOTSTRAPS):
        values = []
        for block in blocks:
            sample = rng.choices(block, k=len(block))
            sums, counts = zip(*sample)
            values.append(sum(sums) / sum(counts))
        draws.append(fmean(values))
    draws.sort()
    return macro(rows, difference), draws[BOOTSTRAPS // 40], draws[-BOOTSTRAPS // 40 - 1]


def signals(r, mode):
    """The only model inputs. No prompt, task identifier, transcript, or answer."""
    features = r.features
    n = features["n"]
    stats = [math.log1p(n), features["writes"] / n, features["err_rate"],
             math.log1p(features["result_tokens"] / n)]
    i6 = r.estimates[BASE]
    top, second, _ = [x["likelihood"] for x in i6["candidates"]]
    if mode == "prior":
        return []
    if mode == "top":
        return [top]
    if mode == "telemetry":
        return stats
    if mode == "outcome":
        return [i6["p_success"], *stats]
    evidence = [top, top - second, *stats]
    if mode == "evidence":
        return evidence
    if mode == "agreement":
        def words(text):
            return set(re.findall(r"\w+", text.casefold()))
        a, b = words(i6["intent"]), words(r.estimates[ARGS]["intent"])
        return [*evidence, len(a & b) / max(1, len(a | b))]
    raise ValueError(mode)


def logistic(x):
    return 1 / (1 + math.exp(-max(-40, min(40, x))))


def cross_fit(rows, mode, target):
    """Ridge logistic regression with equal server, then equal task weights."""
    by = servers(rows)
    x = {r.id: signals(r, mode) for r in rows}
    result = {}
    for held, test in by.items():
        train = [r for r in rows if r.server != held]
        if {r.task for r in train} & {r.task for r in test}:
            raise ValueError("Task crossed a server fold")
        weights = {}
        for block in servers(train).values():
            tasks = groups(block, lambda r: r.task)
            for task in tasks.values():
                for r in task:
                    weights[r.id] = 1 / ((len(by) - 1) * len(tasks) * len(task))
        columns = list(zip(*(x[r.id] for r in train)))
        scales = [(fmean(c), max(pstdev(c), 1e-6)) for c in columns]

        def vector(r):
            return [1., *(max(-4., min(4., (v - m) / sd)) for v, (m, sd) in zip(x[r.id], scales))]

        fit = [(vector(r), weights[r.id], target(r)) for r in train]
        coef = [0.] * (len(scales) + 1)

        def predict(z):
            return logistic(sum(w * v for w, v in zip(coef, z)))

        for _ in range(200):
            grad = [0., *(0.10 * w for w in coef[1:])]
            for z, weight, label in fit:
                error = weight * (predict(z) - label)
                for j, v in enumerate(z):
                    grad[j] += error * v
            coef = [w - .4 * g for w, g in zip(coef, grad)]
        for r in test:
            result[r.id] = predict(vector(r))
    return result


def metrics(rows, pred, target):
    """Metrics on the mixture assigning equal mass to each server, then each session."""
    brier = macro(rows, lambda r: (pred[r.id] - target(r)) ** 2)
    bins = [0.] * 5
    by = servers(rows)
    for block in by.values():
        for r in block:
            i = min(4, int(pred[r.id] * 5))
            bins[i] += (pred[r.id] - target(r)) / (len(by) * len(block))
    return brier, sum(abs(d) for d in bins)


def select(rows, pred, fraction):
    """Report performance at a fixed within-server review budget, splitting ties proportionally."""
    results = []
    for block in servers(rows).values():
        budget = len(block) * fraction
        remaining, good, recall = budget, 0., 0.
        ties = groups(block, lambda r: pred[r.id])
        for key in sorted(ties, reverse=True):
            selected = min(remaining, len(ties[key]))
            good += selected * fmean(r.specific for r in ties[key])
            recall += selected * fmean(r.recall for r in ties[key])
            remaining -= selected
            if remaining <= 0:
                break
        results.append((good / budget, recall / budget))
    return tuple(map(fmean, zip(*results)))


def selection_interval(rows, pred, fraction=.5):
    """Conditional uplift over reporting everything. The cross-fitted model scores stay fixed."""
    rng = random.Random(71)
    units = [list(groups(block, lambda r: r.task).values()) for block in servers(rows).values()]
    delta_score, delta_recall = [], []
    for _ in range(BOOTSTRAPS):
        sample = [row for block in units for task in rng.choices(block, k=len(block)) for row in task]
        selected = select(sample, pred, fraction)
        delta_score.append(selected[0] - macro(sample, lambda r: r.specific))
        delta_recall.append(selected[1] - macro(sample, lambda r: r.recall))

    def interval(values):
        values.sort()
        return f"[{100*values[BOOTSTRAPS // 40]:+.1f}, {100*values[-BOOTSTRAPS // 40 - 1]:+.1f}]"
    return interval(delta_score), interval(delta_recall)


def report(rows):
    tasks = groups(rows, lambda r: r.task)
    pairs = [rs for rs in tasks.values() if len(rs) == 2 and rs[0].prompt == rs[1].prompt]
    changed = sum(rs[0].n_req != rs[1].n_req for rs in pairs)
    complete = [r for r in rows if all(score["score"] is not None for score in r.judged.values())]
    missing = [r.id for r in rows if r not in complete]
    nonsumming = sum(not math.isclose(sum(c["likelihood"] for c in r.estimates[BASE]["candidates"]), 1.)
                     for r in rows)
    accepted = [r for r in complete if r.judged[BASE]["score"] >= 2]
    print("# Audit of EM-4's saved reconstructions\n")
    print("Regenerate with `python experiments/intent_lab/benchmark.py`. Reads frozen artifacts only.\n")
    print(f"{len(rows)} sessions, {len(tasks)} task IDs and {len(servers(rows))} servers. "
          f"The original aggregation counts missing grades as zero. It gives I6 "
          f"{macro(rows, lambda r: (r.judged[BASE]['score'] or 0) >= 2):.2%} broad task recovery, "
          f"{macro(rows, lambda r: r.specific):.2%} specificity and "
          f"{macro(rows, lambda r: r.recall):.2%} requirement recall, averaged across servers. "
          f"Of {len(accepted)} sessions graded at least 2, {sum(r.recall <= .5 for r in accepted)} "
          f"recover at most half the judge's requirements.\n")
    print(f"In {changed} of {len(pairs)} pairs with identical judge input requests, the judge produced "
          "different numbers of requirements. It saw all seven top reconstructions while generating the rubric. "
          "Only counts, grades and recall were saved, so atomic precision, hallucination rate and true "
          "top-three accuracy cannot be recovered. In "
          f"{nonsumming} of {len(rows)} I6 outputs, the three likelihoods do not sum to one. "
          "Their unallocated mass has no documented meaning.\n")
    print("## Comparison using complete grades\n")
    print(f"All intent comparisons below use the same {len(complete)} sessions. Missing grades excluded for "
          + ", ".join(f"`{x}`" for x in missing) + ". "
          "Task score 2 permits wrong or missing key details. Score 3 means most details, with no penalty "
          "explicitly defined for additional claims. Metrics give each server equal weight. Cost is the "
          "session mean of stored inference charges across all runs in USD.\n")
    print("| Formula | Task ≥2 | Score 3 | Recall | I6 minus formula, pp [95%] | Cost |")
    print("|---|---:|---:|---:|---:|---:|")
    for f in sorted(rows[0].judged):
        task = macro(complete, lambda r: r.judged[f]['score'] >= 2)
        spec = macro(complete, lambda r: r.judged[f]['score'] == 3)
        recall = macro(complete, lambda r: r.judged[f]['recall'])
        diff = "reference"
        if f != BASE:
            d, lo, hi = paired(complete, lambda r: r.recall - r.judged[f]['recall'])
            diff = f"{100*d:+.2f} [{100*lo:+.2f}, {100*hi:+.2f}]"
        cost = fmean(r.estimates[f]['_cost'] for r in rows)
        print(f"| {f} | {task:.1%} | {spec:.1%} | {recall:.1%} | {diff} | {cost:.4f} |")
    print(f"\nPaired percentile bootstrap with {BOOTSTRAPS:,} draws, seed 71. Sample tasks within each "
          "fixed server, preserving paired assistants. Intervals condition on these prompts, judges and "
          "servers. They exclude model and judge variation and are exploratory across six contrasts.\n")
    print("## Can observable evidence flag unreliable reconstructions?\n")
    print("Predict the event **I6 receives score 3** on a held-out server. This estimates the grader's "
          "specificity judgment. Candidate likelihood and task success have different meanings. "
          "The prior is constant within each server and provides the no-selection reference. "
          "At fixed coverage, keep the highest predicted scores within each server with fractional ties. "
          "Each coverage cell reports **specificity / requirement recall** among retained sessions.\n")
    print("| Signal | Brier ↓ | Pooled ECE ↓ | Mean server ECE ↓ | 25% | 50% | 75% | 100% |")
    print("|---|---:|---:|---:|---:|---:|---:|---:|")
    predictions = {}
    for mode in ("prior", "top", "telemetry", "evidence", "agreement"):
        pred = cross_fit(complete, mode, lambda r: r.specific)
        predictions[mode] = pred
        brier, ece = metrics(complete, pred, lambda r: r.specific)
        within = fmean(metrics(block, pred, lambda r: r.specific)[1] for block in servers(complete).values())
        cells = []
        for c in (.25, .50, .75, 1.):
            good, recall = select(complete, pred, c)
            cells.append(f"{good:.1%} / {recall:.1%}")
        print(f"| {mode} | {brier:.3f} | {ece:.3f} | {within:.3f} | " + " | ".join(cells) + " |")
    print("\nTop uses I6's first likelihood as a feature. Telemetry uses log(1 + calls), write fraction, "
          "error rate and log(1 + result tokens per call). Evidence adds top and the gap to second. "
          "Agreement adds word-set Jaccard between I6 and I2, requiring another inference. "
          "Evidence reuses the existing I6 result. The gate changes which estimates are reported, "
          "never their contents. Batch coverage budgets are retrospective, not live thresholds.\n")
    low_high, low_high_recall = selection_interval(complete, predictions["evidence"])
    print("### Evidence at 50% coverage\n")
    print(f"Against reporting all graded reconstructions, the 95% interval for the change among retained "
          f"sessions is {low_high} percentage points for score 3 and {low_high_recall} for recall. "
          "The bootstrap resamples tasks within each server and repeats selection, holding out-of-fold "
          "predictions fixed. It excludes refitting uncertainty and variation across new servers.\n")
    print("| Held-out server | Runs | Score 3, all | Score 3, retained | Recall, all | Recall, retained |")
    print("|---|---:|---:|---:|---:|---:|")
    for svc, block in sorted(servers(complete).items()):
        good, recall = select(block, predictions["evidence"], .5)
        print(f"| {svc} | {len(block)} | {fmean(r.specific for r in block):.1%} | {good:.1%} | "
              f"{fmean(r.recall for r in block):.1%} | {recall:.1%} |")
    print("\nThe added signals do not reliably outperform the top likelihood alone across the board. "
          "At half coverage the evidence gate reduces specificity on Redis and time. "
          "The extra I2 pass adds cost for little change in selective performance. "
          "Start with a top-likelihood baseline in a prospective trial and test telemetry as an ablation.\n")
    print("## Separate check against actual MCPMark outcomes\n")
    verified = [r for r in rows if r.passed is not None]
    failures = [r for r in verified if not r.passed]
    raw = {r.id: r.estimates[BASE]['p_success'] for r in verified}
    print(f"Only {len(verified)} runs have saved verifier outcomes. {len(failures)} failed and "
          f"{sum(raw[r.id] >= .5 for r in failures)} of those still received I6 p_success ≥ 0.5. "
          "Counts below pool sessions. Brier and ECE average servers equally. The two trained predictors "
          "transfer from filesystem to Postgres and vice versa. Prior uses training prevalence, outcome "
          "uses I6 p_success plus telemetry.\n")
    print("| Estimate | Brier ↓ | ECE ↓ | Failures flagged at p < 0.5 | Passing runs flagged |")
    print("|---|---:|---:|---:|---:|")
    for mode in ("raw I6", "prior", "outcome"):
        pred = raw if mode == "raw I6" else cross_fit(verified, mode, lambda r: r.passed)
        brier, ece = metrics(verified, pred, lambda r: r.passed)
        caught = sum(pred[r.id] < .5 for r in failures)
        alarms = sum(pred[r.id] < .5 and r.passed for r in verified)
        print(f"| {mode} | {brier:.3f} | {ece:.3f} | {caught}/{len(failures)} | "
              f"{alarms}/{len(verified)-len(failures)} |")
    print("\n### Same request, different outcomes\n")
    contrasts = []
    for first, second in pairs:
        if {first.passed, second.passed} == {True, False}:
            contrasts.append((first, second) if first.passed else (second, first))
    wins = sum(raw[a.id] > raw[b.id] for a, b in contrasts)
    ties = sum(raw[a.id] == raw[b.id] for a, b in contrasts)
    print(f"Among {len(contrasts)} identical requests where one assistant passed verification and one "
          f"failed, I6 assigned greater success probability to the passing run {wins} times, "
          f"equal probability {ties} times and lower probability {len(contrasts) - wins - ties} times. "
          "These pairs control for the task, although agent identity and execution strategy still vary.\n")
    print("| Task | Passing run p_success | Failing run p_success |")
    print("|---|---:|---:|")
    for a, b in contrasts:
        print(f"| `{a.task}` | {raw[a.id]:.2f} | {raw[b.id]:.2f} |")
    print("\n| Verified state | Graded runs | I6 score 3 | I6 recall |")
    print("|---|---:|---:|---:|")
    for value in (True, False):
        sub = [r for r in complete if r.passed is value]
        print(f"| {'Pass' if value else 'Fail'} | {len(sub)} | {fmean(r.specific for r in sub):.1%} | "
              f"{fmean(r.recall for r in sub):.1%} |")
    print("\nThe last table pools sessions. Verification checks application state. It cannot establish "
          "which instructions the user gave. On these two servers the recalibrated outcome estimate missed "
          "every verified failure at the 0.5 threshold. Prefer direct verification where available "
          "and keep unverified outcomes separate.\n")
    print("## Protocol and limitations\n")
    print("Every fitted model uses ridge logistic regression with fixed L2 weight 0.1, excluding the "
          "intercept, 200 gradient steps of size 0.4, training-only standardization and clipping at ±4. "
          "Training weights balance servers then tasks. Folds omit one server and both runs of any task "
          "on it. ECE is the absolute gap between predicted and observed frequency weighted by mass in "
          "five equal-width probability bins. Pooled ECE can hide opposite errors across servers, "
          "so the specificity table also averages ECE calculated separately within each server. "
          "Brier is mean squared probability error. Low ECE alone can "
          "reward a constant predictor. No threshold, model or signal here has prospective validation.\n")
    print("This is a retrospective audit. Existing prompts were previously used to compare formulas. "
          "Cross-fitting applies only to the new predictors. All inputs come from benchmark sessions "
          "with known boundaries and level 3 capture. Generated tasks and MCPMark cannot establish "
          "accuracy on unseen human traffic, redacted defaults, mixed sessions, or tool-free requests.")


if __name__ == "__main__":
    report(load())
