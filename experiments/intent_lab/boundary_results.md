# How often does one group contain multiple user messages?

95 simulated conversations across 15 mock servers contain 664 calls, 569 adjacent pairs and 151 labeled turn changes. These are previously studied fixtures. No human benchmark or fresh LLM inference is implied.

Run `python experiments/intent_lab/boundary_eval.py` with Python 3.10+ and default capture settings. The script reads `experiments/forensics/runs/streams.json`. It supplies a unique actor for each known stream, so this experiment cannot evaluate whether separate conversations were grouped correctly. Calls from turns without tools leave no boundary to detect. The classifier sees no argument values, results, user messages, actor IDs or scenario identifiers.

## Methods

- **I6 default** uses the existing batch gap fit and idle cutoff. **Fixed 3 s** is the prior repository's fast simulation baseline. Both produce hard 0 or 1 scores for comparison.
- **Fixed prior only** applies the fallback’s initial timing odds to the previous call gap without history, tool or error adjustments. It isolates what the additional assumptions contribute.
- **Causal prior** is the opt-in fallback in `boundaries.py`. It uses only observed past and current calls, including the latest finishing concurrent call. Different-tool starting odds are (idle seconds / √40)². The 2 s and 20 s anchors are assumptions. A previous error halves the odds, otherwise the same tool multiplies them by 0.75. The last 32 non-burst gaps move the scale toward their median with four prior observations and a capped multiplier from 0.5 to 4. A factor-of-two sensitivity test marks borderline scores as uncertain. Missing completion or overlapping work adds uncertainty. Separate actors and unlinked anonymous events are isolated by policy. A 30-minute timeout is a hard cutoff.
- **Logistic** is an offline reference. For each server it fits all other servers' original examples only, with unit ridge penalty, intercept, log(1 + gap), burst under 0.5 s, same-tool indicator and previous error. All variants of the held-out server stay out of training. Parameters stay frozen during timing shifts. These folds share a simulator and assistant family. No human calibration follows from this test.

## Results

TP / FP / FN count true, extra and missed boundaries. Mixed counts groups spanning several labeled turns over all inferred groups. Exact requires every boundary position to match within a stream. Brier and 10-bin expected calibration error (ECE) are lower when better. Coverage keeps scores outside [0.2, 0.8]. Risk is their error rate across all retained pairs, including non-boundaries. Coverage is a diagnostic, separate from operational isolation and missing-end flags.

Each interval is the 95% percentile range of paired F1 differences, causal prior minus comparator, resampling 15 servers with replacement 5,000 times (seed 71). All traces of a server stay together. Intervals condition on the predictions and timing perturbation, excluding new simulator draws, model refitting and uncertainty about transfer to people.

### Original timestamps

I6 fitted gap 30.00 s.

| Method | TP / FP / FN | Mixed | Precision | Recall | F1 | Exact | Brier | ECE | Coverage | Risk |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| I6 default | 9 / 0 / 142 | 78/104 | 100.0% | 6.0% | 0.113 | 18.9% | 0.250 | 0.250 | 100.0% | 25.0% |
| Fixed 3 s | 151 / 6 / 0 | 0/252 | 96.2% | 100.0% | 0.981 | 93.7% | 0.011 | 0.011 | 100.0% | 1.1% |
| Fixed prior only | 143 / 0 / 8 | 8/238 | 100.0% | 94.7% | 0.973 | 91.6% | 0.026 | 0.081 | 80.1% | 0.0% |
| Causal prior | 145 / 0 / 6 | 6/240 | 100.0% | 96.0% | 0.980 | 93.7% | 0.024 | 0.078 | 81.9% | 0.0% |
| Logistic, held-out server | 151 / 3 / 0 | 0/249 | 98.1% | 100.0% | 0.990 | 96.8% | 0.007 | 0.040 | 96.0% | 0.0% |

Paired F1 differences against I6 default [+0.803, +0.921], Fixed 3 s [-0.030, +0.027], Fixed prior only [-0.013, +0.030], Logistic, held-out server [-0.037, +0.016].

### Slower calls

I6 fitted gap 30.00 s.

| Method | TP / FP / FN | Mixed | Precision | Recall | F1 | Exact | Brier | ECE | Coverage | Risk |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| I6 default | 87 / 61 / 64 | 49/243 | 58.8% | 57.6% | 0.582 | 29.5% | 0.220 | 0.220 | 100.0% | 22.0% |
| Fixed 3 s | 151 / 344 / 0 | 0/590 | 30.5% | 100.0% | 0.467 | 9.5% | 0.605 | 0.605 | 100.0% | 60.5% |
| Fixed prior only | 151 / 244 / 0 | 0/490 | 38.2% | 100.0% | 0.553 | 18.9% | 0.319 | 0.407 | 65.4% | 38.2% |
| Causal prior | 150 / 196 / 1 | 1/441 | 43.4% | 99.3% | 0.604 | 18.9% | 0.266 | 0.341 | 61.7% | 31.1% |
| Logistic, held-out server | 151 / 320 / 0 | 0/566 | 32.1% | 100.0% | 0.486 | 11.6% | 0.479 | 0.547 | 79.1% | 56.2% |

Paired F1 differences against I6 default [-0.046, +0.104], Fixed 3 s [+0.109, +0.160], Fixed prior only [+0.025, +0.071], Logistic, held-out server [+0.088, +0.144].

### Shuffled idle times

I6 fitted gap 30.00 s.

| Method | TP / FP / FN | Mixed | Precision | Recall | F1 | Exact | Brier | ECE | Coverage | Risk |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| I6 default | 1 / 8 / 150 | 82/104 | 11.1% | 0.7% | 0.013 | 15.8% | 0.278 | 0.278 | 100.0% | 27.8% |
| Fixed 3 s | 30 / 127 / 121 | 92/252 | 19.1% | 19.9% | 0.195 | 10.5% | 0.436 | 0.436 | 100.0% | 43.6% |
| Fixed prior only | 28 / 115 / 123 | 93/238 | 19.6% | 18.5% | 0.190 | 9.5% | 0.333 | 0.348 | 80.1% | 34.9% |
| Causal prior | 26 / 109 / 125 | 92/230 | 19.3% | 17.2% | 0.182 | 9.5% | 0.334 | 0.344 | 81.9% | 35.4% |
| Logistic, held-out server | 30 / 123 / 121 | 92/248 | 19.6% | 19.9% | 0.197 | 10.5% | 0.398 | 0.401 | 96.1% | 43.0% |

Paired F1 differences against I6 default [+0.100, +0.241], Fixed 3 s [-0.055, +0.013], Fixed prior only [-0.032, +0.006], Logistic, held-out server [-0.057, +0.010].

## Interpretation

The slower variant adds independent lognormal delays with median 8 s within turns and 25 s across turns, log standard deviations 1.2 and 1.0, seed 7. This deliberately uses labels to construct a synthetic shift. All features, including burst flags, are then recomputed from perturbed timestamps. The shuffle uses seed 7 to permute the full pool of gaps across pairs, breaking the timing signal. Neither variant is an independent sample of human conversations.

Most of the original improvement comes from changing the assumed time scale. On the original timestamps the interval against the fixed prior spans zero. Under slower calls the adaptive policy recovers more changes than I6 but inserts more false splits, and the F1 difference against I6 spans zero. When idle times are shuffled, timing alone carries little information.

Keep the fallback experimental. Human users, client scheduling, long reasoning pauses and concurrent threads can defeat timing. Validate on held-out consenting users and clients before assigning statistical confidence. Compare false merges against false splits and inspect ambiguous spans with both groupings. A grouping decision cannot establish that a user approved a write.
