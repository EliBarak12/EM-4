# Audit of EM-4's saved reconstructions

Regenerate with `python experiments/intent_lab/benchmark.py`. Reads frozen artifacts only.

190 sessions, 140 task IDs and 11 servers. The original aggregation counts missing grades as zero. It gives I6 91.44% broad task recovery, 44.24% specificity and 59.86% requirement recall, averaged across servers. Of 179 sessions graded at least 2, 64 recover at most half the judge's requirements.

In 33 of 50 pairs with identical judge input requests, the judge produced different numbers of requirements. It saw all seven top reconstructions while generating the rubric. Only counts, grades and recall were saved, so atomic precision, hallucination rate and true top-three accuracy cannot be recovered. In 60 of 190 I6 outputs, the three likelihoods do not sum to one. Their unallocated mass has no documented meaning.

## Comparison using complete grades

All intent comparisons below use the same 187 sessions. Missing grades excluded for `fetch.04`, `fi.s.student_database.english_talent`, `po.s.lego.database_security_policies~haiku`. Task score 2 permits wrong or missing key details. Score 3 means most details, with no penalty explicitly defined for additional claims. Metrics give each server equal weight. Cost is the session mean of stored inference charges across all runs in USD.

| Formula | Task ≥2 | Score 3 | Recall | I6 minus formula, pp [95%] | Cost |
|---|---:|---:|---:|---:|---:|
| I1_names | 3.6% | 0.0% | 3.7% | +56.81 [+53.15, +60.48] | 0.0071 |
| I2_args | 75.8% | 39.6% | 52.6% | +7.84 [+4.78, +11.12] | 0.0112 |
| I3_full | 88.0% | 41.7% | 56.8% | +3.71 [+1.96, +5.58] | 0.0206 |
| I4_effects | 75.0% | 38.3% | 52.2% | +8.25 [+5.00, +11.67] | 0.0114 |
| I5_steps | 83.9% | 17.9% | 44.0% | +16.48 [+13.58, +19.54] | 0.0221 |
| I6_goalrec | 92.6% | 44.6% | 60.5% | reference | 0.0271 |
| I7_goalrec_effects | 76.7% | 35.5% | 51.8% | +8.71 [+5.57, +12.03] | 0.0175 |

Paired percentile bootstrap with 5,000 draws, seed 71. Sample tasks within each fixed server, preserving paired assistants. Intervals condition on these prompts, judges and servers. They exclude model and judge variation and are exploratory across six contrasts.

## Can observable evidence flag unreliable reconstructions?

Predict the event **I6 receives score 3** on a held-out server. This estimates the grader's specificity judgment. Candidate likelihood and task success have different meanings. The prior is constant within each server and provides the no-selection reference. At fixed coverage, keep the highest predicted scores within each server with fractional ties. Each coverage cell reports **specificity / requirement recall** among retained sessions.

| Signal | Brier ↓ | Pooled ECE ↓ | Mean server ECE ↓ | 25% | 50% | 75% | 100% |
|---|---:|---:|---:|---:|---:|---:|---:|
| prior | 0.260 | 0.000 | 0.255 | 44.6% / 60.5% | 44.6% / 60.5% | 44.6% / 60.5% | 44.6% / 60.5% |
| top | 0.207 | 0.039 | 0.270 | 61.2% / 66.8% | 55.5% / 64.5% | 49.3% / 62.5% | 44.6% / 60.5% |
| telemetry | 0.288 | 0.169 | 0.295 | 54.1% / 63.6% | 52.3% / 62.5% | 45.1% / 60.9% | 44.6% / 60.5% |
| evidence | 0.225 | 0.049 | 0.288 | 64.6% / 69.3% | 56.5% / 65.2% | 50.6% / 62.5% | 44.6% / 60.5% |
| agreement | 0.204 | 0.051 | 0.278 | 62.4% / 65.4% | 57.1% / 65.6% | 50.9% / 63.8% | 44.6% / 60.5% |

Top uses I6's first likelihood as a feature. Telemetry uses log(1 + calls), write fraction, error rate and log(1 + result tokens per call). Evidence adds top and the gap to second. Agreement adds word-set Jaccard between I6 and I2, requiring another inference. Evidence reuses the existing I6 result. The gate changes which estimates are reported, never their contents. Batch coverage budgets are retrospective, not live thresholds.

### Evidence at 50% coverage

Against reporting all graded reconstructions, the 95% interval for the change among retained sessions is [+4.2, +17.7] percentage points for score 3 and [-0.3, +7.5] for recall. The bootstrap resamples tasks within each server and repeats selection, holding out-of-fold predictions fixed. It excludes refitting uncertainty and variation across new servers.

| Held-out server | Runs | Score 3, all | Score 3, retained | Recall, all | Recall, retained |
|---|---:|---:|---:|---:|---:|
| duckdb | 10 | 70.0% | 100.0% | 76.9% | 87.1% |
| excel | 10 | 50.0% | 100.0% | 68.0% | 89.9% |
| fetch | 9 | 11.1% | 22.2% | 43.2% | 39.5% |
| filesystem | 59 | 67.8% | 79.7% | 65.1% | 69.2% |
| git | 10 | 10.0% | 20.0% | 42.3% | 41.3% |
| memory | 10 | 50.0% | 80.0% | 69.9% | 78.6% |
| playwright | 10 | 10.0% | 20.0% | 48.0% | 50.0% |
| postgres | 39 | 71.8% | 79.5% | 56.6% | 55.1% |
| redis | 10 | 20.0% | 0.0% | 57.0% | 60.0% |
| sqlite | 10 | 70.0% | 80.0% | 69.9% | 83.8% |
| time | 10 | 60.0% | 40.0% | 68.3% | 62.9% |

The added signals do not reliably outperform the top likelihood alone across the board. At half coverage the evidence gate reduces specificity on Redis and time. The extra I2 pass adds cost for little change in selective performance. Start with a top-likelihood baseline in a prospective trial and test telemetry as an ablation.

## Separate check against actual MCPMark outcomes

Only 100 runs have saved verifier outcomes. 18 failed and 15 of those still received I6 p_success ≥ 0.5. Counts below pool sessions. Brier and ECE average servers equally. The two trained predictors transfer from filesystem to Postgres and vice versa. Prior uses training prevalence, outcome uses I6 p_success plus telemetry.

| Estimate | Brier ↓ | ECE ↓ | Failures flagged at p < 0.5 | Passing runs flagged |
|---|---:|---:|---:|---:|
| raw I6 | 0.151 | 0.084 | 3/18 | 7/82 |
| prior | 0.159 | 0.175 | 0/18 | 0/82 |
| outcome | 0.157 | 0.143 | 0/18 | 2/82 |

### Same request, different outcomes

Among 12 identical requests where one assistant passed verification and one failed, I6 assigned greater success probability to the passing run 4 times, equal probability 5 times and lower probability 3 times. These pairs control for the task, although agent identity and execution strategy still vary.

| Task | Passing run p_success | Failing run p_success |
|---|---:|---:|
| `fi.e.file_context.file_splitting` | 0.30 | 0.85 |
| `fi.e.student_database.recommender_name` | 0.70 | 0.80 |
| `fi.s.desktop.project_management` | 0.80 | 0.85 |
| `fi.s.desktop_template.contact_information` | 0.60 | 0.60 |
| `fi.s.file_context.duplicates_searching` | 0.85 | 0.85 |
| `fi.s.folder_structure.structure_analysis` | 0.80 | 0.60 |
| `fi.s.student_database.duplicate_name` | 0.85 | 0.85 |
| `fi.s.threestudio.output_analysis` | 0.80 | 0.60 |
| `fi.s.votenet.dataset_comparison` | 0.60 | 0.60 |
| `po.e.lego.fix_data_inconsistencies` | 0.80 | 0.72 |
| `po.s.dvdrental.customer_analysis_fix` | 0.85 | 0.85 |
| `po.s.sports.baseball_player_analysis` | 0.85 | 0.50 |

| Verified state | Graded runs | I6 score 3 | I6 recall |
|---|---:|---:|---:|
| Pass | 80 | 70.0% | 61.3% |
| Fail | 18 | 66.7% | 63.6% |

The last table pools sessions. Verification checks application state. It cannot establish which instructions the user gave. On these two servers the recalibrated outcome estimate missed every verified failure at the 0.5 threshold. Prefer direct verification where available and keep unverified outcomes separate.

## Protocol and limitations

Every fitted model uses ridge logistic regression with fixed L2 weight 0.1, excluding the intercept, 200 gradient steps of size 0.4, training-only standardization and clipping at ±4. Training weights balance servers then tasks. Folds omit one server and both runs of any task on it. ECE is the absolute gap between predicted and observed frequency weighted by mass in five equal-width probability bins. Pooled ECE can hide opposite errors across servers, so the specificity table also averages ECE calculated separately within each server. Brier is mean squared probability error. Low ECE alone can reward a constant predictor. No threshold, model or signal here has prospective validation.

This is a retrospective audit. Existing prompts were previously used to compare formulas. Cross-fitting applies only to the new predictors. All inputs come from benchmark sessions with known boundaries and level 3 capture. Generated tasks and MCPMark cannot establish accuracy on unseen human traffic, redacted defaults, mixed sessions, or tool-free requests.
