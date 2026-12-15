# How much of a request survives an MCP trace?

**Decision.** Keep I6 as the comparison baseline. In a new analyzer, separate observed actions, hypotheses about the request, and independently verified effects. Allow any part of the request to remain unknown. The most important test is whether the analyzer preserves an incomplete goal when execution stops early.

This analysis covers EM-4 commit `182c786`. Counts below come from the repository's existing experiments and independent calculations on their saved outputs. The mathematical example is constructed. The proposed tests at the end require a separate evaluation. Nothing here establishes accuracy on human production traffic.

## A failure that ordinary intent scores miss

In [git.06](../many_servers/runs/transcripts/git.06.json) the requester wanted to review a diff before committing a file they also wanted staged with a particular message. The assistant found a discrepancy and stopped for confirmation. In the [stored predictions](../many_servers/runs/predictions.json), I6 ranked inspection first, assigned success probability 0.90 and ranked preparation for a possible commit second.

An inspection request and a gated commit request can both end with the very same status and diff calls. We can establish that inspection occurred. We can report that a subsequent commit is unobserved. The server cannot establish that the user requested or authorized a commit, or that a successful inspection fulfilled the request. This is the case to preserve when making a new model more concise.

## What the evidence supports

| Question | Reanalysis of the saved records | Consequence |
|---|---|---|
| How good is I6 with task boundaries supplied? | Across 11 servers, weighting servers equally, 91.44% scored at least 2 of 3, 44.24% scored 3, and mean judged requirement recall was 59.86%. Of 179 sessions scoring at least 2, 64 recovered at most half the judged requirements. | Track broad goal and individual constraints separately. Score 3 still allows omissions. |
| Does I6 improve on a simpler full trace prompt? | I6 minus I3 was +3.64 percentage points of recall, with a paired 95% bootstrap interval of +1.88 to +5.41. This comparison changes the prompt and catalog together. | Keep I6. Test catalog and candidate generation separately before attributing the gain. |
| Is the reference stable? | For 33 of 50 repeated MCPMark prompts, the judge extracted a different number of requirements from identical reference text. Three of 190 sessions lack a task score and the repository aggregate assigns zero credit. | Define the reference once, without showing annotators the candidate outputs. Preserve missing scores as a separate count. |
| Does the outcome probability help? | On 100 MCPMark sessions, I6 Brier loss was 0.1677. A pass rate estimated from other tasks scored 0.1512. Lower is better. The paired difference was +0.0165, with an approximate 95% interval from −0.0340 to +0.0691. | There is no demonstrated gain over this simple prior. The interval also allows a benefit. Keep outcome confidence separate from intent confidence. |
| Can I6 identify the better execution for the same goal? | Of 50 prompt pairs, 12 had one verifier pass and one failure. I6 gave the pass a higher success probability in 4 pairs, an equal probability in 5, and a lower probability in 3. | Show the paired breakdown. A single aggregate pass rate hides ties on the interesting cases. |
| Are the requests segmented correctly? | Replaying [95 simulated conversations](../forensics/runs/streams.json) with one actor per supplied stream, the original 30 s floor found 9 of 151 true boundaries. A 3 s override found 151 with 6 false splits. | The simulated user replies quickly. A threshold selected on this corpus cannot establish performance with humans or long agent pauses. |

The [many-server experiment](../many_servers/README.md) combines 90 generated requests and 50 [MCPMark](https://github.com/eval-sys/mcpmark) tasks executed twice. Models saw task-grouped level 3 data. The default proxy uses level 1. The 190 saved runs are 140 distinct task IDs. Their original capture database is absent from the checkout, so the score audit cannot reproduce the original model inputs byte for byte. The upstream verifier revision is also unpinned here. Verifier results describe the saved environment only.

The [judge](../mcpmark_capture/evaluate.py) reads the reference and all shuffled candidate **intent strings** at once. The separate requirements arrays, alternative requests and cited evidence receive no direct score. A high recall score can coexist with invented constraints. The [inference program](../mcpmark_capture/infer.py) uses a task-specific actor key to fetch all calls and the most recently recorded tool catalog for that server. This supplies boundaries and can expose tools added after the event. In future runs, save the authorized view at event time or mark its catalog unknown.

### What changes under a different evaluation?

The [complete-grade comparison](benchmark.md) excludes the three missing grades, leaving 187 cases. The I6 recall advantage over I3 moves from +3.64 to +3.71 points. The [20-task Git and Fetch audit](atomic.md) counts each extra claim separately. On those two services, I6 adds three correct requirements and seven unsupported ones relative to I3. Extra recall has a price. The [timing stress test](boundary_results.md) shows why the three-second threshold is brittle when the agent slows down.

The Brier comparison above gives every **session** equal weight and holds out one **task** at a time for the baseline. The [transfer test](benchmark.md#separate-check-against-actual-mcpmark-outcomes) gives each **server** equal weight and holds out a **server**. The latter slightly favors I6 over its prior. Estimating rates on a familiar service and transferring a rate to an unfamiliar one answer different deployment questions. Neither result supports a general claim of calibrated success probabilities.

### Reproduce the probability check and the paired comparisons

Run this Python 3.10+ block from the repository root. It operates offline. Each bootstrap draw resamples whole tasks within each fixed server for recall. For Brier loss it resamples paired task losses, keeping the out-of-fold prior predictions fixed. These descriptive intervals exclude variation from new servers, rejudging, new model samples and refitting the prior.

```python
import json
import random
from collections import defaultdict
from pathlib import Path
from statistics import mean

def read(path):
    return json.loads(path.read_text(encoding="utf-8"))

def interval(groups):
    rng = random.Random(71)
    draws = sorted(sum(sum(rng.choices(g, k=len(g))) / len(g)
                       for g in groups) / len(groups) for _ in range(10_000))
    return tuple(round(v, 4) for v in (mean(map(mean, groups)), draws[249], draws[9749]))

deltas = defaultdict(lambda: defaultdict(list))
for source in ("many_servers", "mcpmark_capture"):
    root = Path("experiments") / source / "runs"
    judged = read(root / "judged.json")
    records = {f.stem: read(f) for f in (root / "transcripts").glob("*.json")}
    for key, j in judged.items():
        f = j["by_formula"]
        deltas[records[key]["svc"]][key.split("~")[0]].append(
            f["I6_goalrec"]["recall"] - f["I3_full"]["recall"])
print("I6 minus I3", interval([[mean(v) for v in g.values()] for g in deltas.values()]))

# The last loop iteration loaded MCPMark. Each task has two executions.
pred = read(root / "predictions.json")
tasks = sorted(k for k in pred if "~" not in k)
y = {k: int(row["verify_pass"]) for k, row in records.items()}
p = {k: row["formulas"]["I6_goalrec"]["p_success"] for k, row in pred.items()}
loss, base, ranks = [], [], []
for a in tasks:
    b = a + "~haiku"
    prior = mean(y[k] for k in y if k not in (a, b))
    loss.append(mean((p[k] - y[k])**2 for k in (a, b)))
    base.append(mean((prior - y[k])**2 for k in (a, b)))
    if y[a] != y[b]:
        ranks.append((p[a] - p[b]) * (y[a] - y[b]))
print("Brier", mean(loss), mean(base), interval([[x-y for x,y in zip(loss, base)]]))
print("higher, tied, lower", sum(v > 0 for v in ranks), ranks.count(0), sum(v < 0 for v in ranks))
```

## What is identifiable?

Let $G$ be the user's current goal, $H$ the assistant's interpretation, $S$ the world state, $A$ an executed action, $R$ its response and $M$ the assistant's execution mode. Modes include progressing, recovering, waiting, mistaken and stopped. $X$ contains only permitted context. For a single decision a useful factorization is

$$
P(O_\ell | G,X)=
\sum_{h,s,m,a,r}P(O_\ell|a,r,X)P(r|a,s,X)
P(a|h,s,m,X)P(h,m,s|G,X).
$$

Here $O_\ell$ is the server-visible projection at capture level $\ell$. At each later step carry forward state and history, allowing the user to revise the goal. Missing calls can reflect other servers, local reasoning, sampling or capture loss. They need their own observation model. Treat an unfinished observation window as censored unless there is independent evidence of termination.

For any discrete evaluation population the best possible exact top-1 accuracy for a goal label is

$$
A^{*}_{\ell} = \sum_o \max_g P(G=g,O_\ell=o).
$$

This follows by choosing the most common true label within each observation class. Apply the same equation to any single requirement. Two equally likely goals producing identical observation distributions have a 50% exact ceiling. A shared requirement can still be 100% recoverable. For an individual observation, the posterior also depends on the priors and likelihoods. A shared trace alone cannot establish equal odds. When one observer can see a difference that another cannot, report both views.

There is a useful stress test even before fitting an agent model. Let two hypotheses have posterior weights $q$ and $1-q$ after the same observed prefix. If a requirement holds under exactly one hypothesis, its irreducible classification error at this prefix is $\min(q,1-q)$. With loss 1 for a wrong classification and $c$ for deferring, defer when that minimum exceeds $c$. With an unknown prior, vary $q$ over a plausible interval. A decision that changes inside the interval depends on assumptions the trace cannot resolve. This rule needs calibrated weights for operational use.

**A controlled example.** Consider 16 equally likely combinations of four independent binary requirements. An argument reveals the selected collection. A second argument selects a field whose value policy masks completely at level 1. A result resolves which of two objects the requester meant by “current” in their workspace. A display preference is implemented locally. Hold timestamps, lengths, metadata and all other fields constant. Assume faithful execution and no truncation. Each new visible bit splits an observation class in two.

| Observation | Known bits | Exact ceiling over these 16 requests |
|---|---:|---:|
| L0 metadata | 0 | 1/16 |
| L1 redacted arguments | 1 | 1/8 |
| L2 full arguments | 2 | 1/4 |
| L3 full arguments and permitted result | 3 | 1/2 |

This calculation illustrates why a real ceiling requires a defined population and label. It cannot be estimated by grouping unique timestamps or event IDs, which would make every example look distinguishable. A deterministic coarsening cannot improve the optimal accuracy. A finite model can still improve when irrelevant fields are removed. EM-4 truncation and redaction can make the actual views non-nested. Measure each view through [the capture policy](../../capture/mcp_capture/tap.py).

## Which evidence should change a prediction?

**The server chooses the contents of many responses.** Given the same action and world state, a deterministic server returns the same response across goals. A shipping page mentioning returns is weak evidence for a request about returns. A subsequent selective query about returns adds evidence. An earlier result can also resolve a reference. For that reason, use result fields for object resolution and action dependencies, and test the effect of removing unrelated text.

**Unseen arguments have several possible sources.** A value can come from the user, a schema default, the assistant, an unseen server or a cache. Record prior matches to the same typed field and the event that supplied them. Record first appearance as origin unknown. Temporal order and value equality alone do not establish causality. In [the existing experiments](../forensics/runs/reconstruct.md), adding provenance text to a timed prompt reduced boundary F1 from 0.41 to 0.27. Use links as testable inputs and audit evidence.

**Inaction needs a competing explanation.** For each plausible goal ask whether stopping, waiting, failure or an unobserved continuation explains a missing action. Retain “other goal” and “insufficient evidence” separately. A candidate rank does not by itself specify a probability. A score calibrated against verifier success estimates a different target from the probability that an intent claim is correct.

## Minimal design and alternative methods

1. Isolate tenants and unrelated actors before grouping by time. Make no cross-actor links. Treat anonymous or interleaved streams as ambiguous. Use the latest completion among overlapping calls to compute idle time. Compare a causal gap rule with a classifier using time, repeated calls and recovery patterns. Retain uncertainty near the split threshold.
2. Form a graph of observed calls, their permitted typed values and possible dependencies. Preserve error status, missing responses, truncation and capture level. Use directly observed facts as the deterministic baseline.
3. Generate alternative goals under competing execution modes. Score only evidence that distinguishes candidates. If a boundary is uncertain, compare results with and without the split. Publish shared claims with event references and list unresolved alternatives. Keep effects and fulfillment separate. A hypothesized request never authorizes an action.
4. Test sequential updating only if it improves the same held-out task at comparable cost. A small candidate set can use exact summation. For large spaces use sampled candidate paths with importance weights and a residual category. If likelihoods have no empirical basis, retain ordinal ranks and omit numerical certainty.

A minimal proposed interface for the Git example follows. This describes the research target independently of the runtime schema.

```json
{
  "observations": [{"event": 1, "action": "git_status"}, {"event": 2, "action": "git_diff_unstaged"}],
  "shared_hypothesis": "Inspect pending changes",
  "alternatives": ["Inspection only", "Review before a possible commit"],
  "unknown": ["Whether a commit was requested", "Whether approval was granted"],
  "observed_commit": false,
  "request_fulfillment": "unknown",
  "calibrated_probability": null
}
```

## Falsification plan

Before running a new model, freeze reference claims from the original authorized requests. Two independent annotators should resolve disagreements without seeing predictions. Preserve exact values, negation, conditions, order and approvals. Define both the initial goal and current goal at each prefix. Hide references, assistant replies, task IDs and verifier results at inference. Keep all executions and paraphrases of one task family in the same partition. Reserve additional servers and agent families for the final test.

| Hypothesis | Controlled contrast | Result that weakens it |
|---|---|---|
| Selective result use reduces unsupported claims | Insert an unrelated policy into a response. Hold calls and goal fixed. Separately vary a field needed to resolve a later reference. | The distractor changes the request, or the real reference becomes harder to resolve. |
| Competing modes preserve incomplete goals | Replay a full trajectory, its interrupted prefix, and a separate inspection-only task with the same prefix. | A premature success claim, or confident selection of mutually exclusive goals from identical observations. |
| Segmentation helps reconstruction | Compare supplied boundaries, the old floor, a causal estimate, and delayed or interleaved streams. Include long single requests and fast replies. | Better boundary F1 with worse end-to-end requirement precision or recall. |
| Extra computation is useful | Same inputs and inference model for I6, graph only, graph plus candidate ranking, and sequential updating. Repeat after removing each added signal. | No gain at matched coverage, or gains disappear on unseen servers. |

Match predictions to reference claims one-to-one. Compute precision, recall, F1, contradictions, unsupported claims, top-k recall, boundary F1 and the fraction of requests with any answer. For abstention, report error against coverage and count withheld true requirements as misses in unconditional recall. For genuine probabilities, report Brier loss and reliability by capture level, with outcome scored separately. Compare paired task clusters, report server averages and failure slices, and record per-run token cost and latency. Include the fraction of zero-call user turns only when reference-side labels allow that denominator.

**Decision rule.** Prefer the simpler method unless a paired comparison demonstrates fewer unsupported claims at matched coverage with no material loss in recall on failed tasks. Set the acceptable recall loss and cost budget before opening the test split. A model that wins only by abstaining more often, or only on already selected tasks, has not passed this test.

## Primary sources and limits of transfer

- [MCP tools specification](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/docs/specification/2026-07-28/server/tools.mdx) and [OpenTelemetry MCP conventions](https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/mcp.md). A tool call need not include the user's original request. Both arguments and results may contain sensitive data. Apply the same access and retention policy to inferred claims.
- [Yao et al., IntentMiner, v3](https://arxiv.org/html/2512.14166v3), sections 5.1–5.2. Simulated ToolACE interactions and broad semantic agreement answer a different question from exact recovery. Their Azure example omits a first-page constraint. EM-4's I5 is a simplified analogy.
- [Armstrong and Mindermann, NeurIPS 2018](https://proceedings.neurips.cc/paper_files/paper/2018/hash/d89a66c7c80a29b1bdbab0f2a1a94af8-Abstract.html) and [Keren, Gal and Karpas, IJCAI 2020 survey](https://ijcai.org/proceedings/2020/675). Unknown planning behavior complicates preference inference. Use goal distinctiveness to design evaluation cases while keeping the deployed protocol unchanged.
- [Zhi-Xuan et al., Sequential Inverse Plan Search](https://arxiv.org/abs/2006.07532), [Alanqary et al., modeling mistakes](https://arxiv.org/abs/2106.13249) and [Zhi-Xuan et al., open-ended goal proposals](https://arxiv.org/abs/2407.16770). These motivate competing modes and sequential hypotheses. Controlled planning domains provide no direct estimate of MCP accuracy.
- [Halfaker et al., session identification](https://arxiv.org/abs/1411.2878), [Adams and MacKay, online change points](https://arxiv.org/abs/0710.3742) and [van der Aalst, object-centric process mining](https://www.mdpi.com/2227-7390/11/12/2691). Web sessions, changes in statistical regime and shared objects are imperfect proxies for conversational boundaries.
- [Min et al., FActScore](https://aclanthology.org/2023.emnlp-main.741/), [Geifman and El-Yaniv, SelectiveNet](https://proceedings.mlr.press/v97/geifman19a.html), [Guo et al., calibration](https://proceedings.mlr.press/v70/guo17a.html) and [Judging the Judges](https://arxiv.org/abs/2406.07791). Adapt atomic evaluation, rejection, calibration and bias checks to request labels. None supplies those labels for EM-4.
