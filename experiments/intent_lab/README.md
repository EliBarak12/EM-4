# Intent lab

**Recommendation.** Keep I6 as the reference. Use the experimental read-only mode to audit ambiguous traces. Measure the risk of extra claims on a new sample before using either method to evaluate an assistant.

## Findings

| Question | Evidence |
|---|---|
| What does the original 91% mean? | [190 saved sessions](benchmark.md) across 11 servers. A score of 2 allows wrong specifics. Only 44.24% scored 3 when averaging across servers. |
| Does a more detailed reconstruction help? | [20 Git and Fetch requests](atomic.md) had 99 reference requirements. I6 matched 42 and added 39 claims. Merely picking the best of three alternatives recovered 47. |
| Can we detect separate requests? | [95 simulated conversations](boundary_results.md). The new timing rule missed 6 boundaries and added none. A fixed three-second threshold was competitive. Under slower timing the new rule added 196 false splits. |
| Do alternative plans improve recovery? | [Paired 11-turn experiment](pilot.md). The first prompt lost specificity. A revision recovered some of it. No demonstrated gain over I6. |
| What is fundamentally unknowable? | [Research, equations and primary sources](RESEARCH.md). The same trace can correspond to incompatible user goals or an execution mistake. |

## Banking demo

Run `python experiments/intent_lab/bank_demo.py`. The demo replays synthetic JSON-RPC traffic through the capture tap and SQLite. The same two calls fit two predefined goals. A successful third call distinguishes them. A failed third call leaves intent unknown. No inference provider is involved.

## Additional stdio example

With Python 3.10+ and the MCP Python SDK, run `python experiments/intent_lab/demo.py` from the repository root. It exercises a real client, stdio proxy and SQLite sink with four simulated tool implementations. It never contacts an external model. The [two fixed hypotheses](plans.json) are supplied before observing any calls.

| Incoming event | Review weight | Commit weight | Other weight |
|---|---:|---:|---:|
| git_status | .447 | .447 | .106 |
| git_diff_unstaged | .486 | .486 | .029 |
| git_add | .191 | .797 | .012 |
| git_commit | .056 | .941 | .003 |

Weights are rounded. The second call leaves both goals tied. A commit attempt makes a commit goal plausible, including when it fails. Identical activity can also arise when an agent disobeys a request. The analyzer always leaves authorization and task completion unknown. These illustrative numbers depend on the supplied candidate workflows.

## Algorithm and limits

1. [Read the existing database](../../capture/README.md#experimental-read-only-analysis) with no schema change. Group by tenant, server, actor, and session when available. Isolate unlinked calls. Shared credentials can still hide concurrent tasks. A partial time window may start in the middle of a plan.
2. [Estimate boundaries](../../capture/mcp_capture/boundaries.py) using idle time since the latest completion, past gaps, repeated tools and errors. The timing prior is uncalibrated. Flag uncertainty near a split or with overlapping requests. A turn containing or touching an uncertain decision withholds its final goal.
3. [Record observations](../../capture/mcp_capture/recognition.py) and link structured arguments to identical scalar values in earlier completed results. Values shorter than three characters and common redaction placeholders are excluded. Links are possible reuse. A missing link is no proof of user origin.
4. With `--plans`, compare a fixed per-server JSON list of goals and expected tool sequences. With `--propose`, a model instead proposes two to five candidate sequences, unresolved questions, and tentative requirements citing calls. Validate tool names and index ranges. A valid citation does not establish semantic support. Generated suggestions are untrusted. Without either flag the export contains only evidence and boundaries.
5. Maintain one weight for every candidate and step position plus a background hypothesis. Begin with equal mass per hypothesis. For vocabulary size V, any tool can be exploratory with mass ε/(V+1), leaving the position unchanged. An expected tool adds 1−ε and advances on a returned non-error call. Errors and missing replies remain at the same position. After the final step, or under the background hypothesis, use uniform mass 1/(V+1), including an other-tool bucket. Sum over paths and normalize after each event. Exact summation costs O(calls × total plan length) and avoids sampling noise.
6. Require a leading weight of at least .70 and three times the runner-up at both ε=.20 and ε=.45. These are policy choices. The per-prefix history shows the first setting. The final `likely_goal` additionally requires reliable grouping, multiple calls, at least two alternatives, intact captures and a successful step on the leading workflow absent from each competing workflow. Different steps may distinguish different competitors. A null goal comes with `reason_code` and `reason`. The archived revised pilot now yields 0 likely goals in 11 turns, so coverage remains a limitation.

The filter scores tool order, not argument semantics. Arguments are visible to the optional proposer and to the provenance pass. Different requests with identical tool sequences can tie. Generated plans see the whole turn, so their histories are retrospective explanations. Only fixed plans support a prefix-only interpretation. The model sees the most recently first-seen catalog available by the turn start when present. Pagination, changing access, gaps and truncation can leave that catalog incomplete.

## Reproduction

Run from the repository root. The tests and audits below use only the Python standard library and the checked-in fixtures. The optional demo additionally needs the MCP SDK.

```sh
(cd capture && python -m unittest discover -s tests -p test_boundaries.py)
(cd capture && python -m unittest discover -s tests -p test_recognition.py)
(cd capture && python -m unittest discover -s tests -p test_decision.py)
python experiments/intent_lab/benchmark_test.py
python experiments/intent_lab/benchmark.py
python experiments/intent_lab/atomic.py
python experiments/intent_lab/boundary_eval.py
python experiments/intent_lab/counterfactuals.py
python experiments/intent_lab/pilot.py
python experiments/intent_lab/pilot.py --revised
```

The counterfactual script runs the capture payload policy on a constructed 16-label population, then tests interruption, failure, retries, exploration, missing calls, distractors, out-of-set goals and a deliberate execution mismatch. The mismatch is important. A model that reports a likely commit after seeing the commit calls can still be wrong about what the user wanted.

For deployment, first collect an authorized human evaluation sample with ground truth kept separate from inference, including unobserved turns and actual timing. Freeze requirements independently, hold out complete task families and clients, and compare precision at matched coverage. The current evidence does not justify replacing I6 or assigning calibrated confidence.
