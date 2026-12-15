# Does a plausible task description recover the requested details?

On these 20 requests, the I6 summaries matched **42 of 99** requirements. They also introduced **39 extra concrete claims**. A useful example is `fetch.05`. Returning goods appeared in the fetched page. The user asked only for shipping details in fewer than 100 words. I6 added a returns policy and omitted the word limit.

This is an exploratory audit of stored model outputs. It does not measure deployment accuracy. It tests two small slices of generated single-turn requests with real tools on synthetic data, ten Git tasks and ten Fetch tasks. Neither service represents the full eleven-server benchmark.

## Reproduce

From the repository root, run with Python 3.10+ and the standard library.

```sh
python experiments/intent_lab/atomic.py
python experiments/intent_lab/atomic.py --inspect git.06
python experiments/intent_lab/atomic.py --inspect all
```

The first command computes metrics from recorded annotations. The inspection command prints the original request, numbered reference, stored predictions and mappings side by side. No model or network calls are involved. The program checks hashes of the reference and source predictions to protect against silently reusing these mappings on new outputs.

## Results

| Slice | Method | Matched | Extra | Reference | Precision | Recall | F1 |
|---|---|---:|---:|---:|---:|---:|---:|
| fetch | I2 | 16 | 8 | 53 | 66.7% | 30.2% | 41.6% |
| fetch | I3 | 24 | 20 | 53 | 54.5% | 45.3% | 49.5% |
| fetch | I6 | 26 | 29 | 53 | 47.3% | 49.1% | 48.1% |
| git | I2 | 13 | 17 | 46 | 43.3% | 28.3% | 34.2% |
| git | I3 | 15 | 12 | 46 | 55.6% | 32.6% | 41.1% |
| git | I6 | 16 | 10 | 46 | 61.5% | 34.8% | 44.4% |
| both | I2 | 29 | 25 | 99 | 53.7% | 29.3% | 37.9% |
| both | I3 | 39 | 32 | 99 | 54.9% | 39.4% | 45.9% |
| both | I6 | 42 | 39 | 99 | 51.9% | 42.4% | 46.7% |

* I6 best single candidate at k=1 recovers 44/99 atoms. All atoms covered in 0/20 requests.
* I6 best single candidate at k=2 recovers 46/99 atoms. All atoms covered in 0/20 requests.
* I6 best single candidate at k=3 recovers 47/99 atoms. All atoms covered in 0/20 requests.
* I6 minus I2 micro recall, +13.1 percentage points (95% task bootstrap interval +4.7 to +21.0).
* I6 minus I3 micro recall, +3.0 percentage points (95% task bootstrap interval -1.7 to +8.7).

**I6's first candidate and its published intent are distinct fields.** For example, in `fetch.02` the first candidate explicitly requests the name. The summary names the product for identification, yet omits the name from the list of requested outputs. The table scores `intent`, the same field as the original judge. The candidate diagnostic uses `candidates[i].intent` separately. I2 and I3 have no ranked candidate lists.

Best-of-k recall is an oracle exercise. For each request, it picks the single candidate matching the most atoms among the first k. No merging of incompatible alternatives is allowed. It ignores extra claims. Even that selection gained only three atoms going from one to three candidates. In `git.06`, the second candidate mentions review before committing but fails to specify the requested commit message. Reranking the stored candidates alone cannot recover that detail.

## What was counted

1. **Reference.** All Git and Fetch requests from the saved transcripts were decomposed into explicit, independently checkable requirements in [atomic_truth.json](atomic_truth.json). These were fixed before reviewing the complete prediction batch. Earlier shared project discussion had already exposed some outputs, including `git.06`. The annotations are a single model-assisted review with visible method names. There was no independent second rater or blinding.
2. **Predictions.** [atomic_annotations.json](atomic_annotations.json) records for each primary intent a pair containing its matched one-based reference indices and short descriptions of concrete extra requests attributed to the user. Candidate lists store matched indices only. A hit needs the requested detail. A broad request to inspect a diff earns no automatic credit for identifying the hashing method, changed files or risk in `git.08`. A reference to the matching commit ID does count as locating the target.
3. **Granularity.** Names, objects, explicit constraints and outputs count separately where independently testable. The comparison between products 3 and 12 is one atom. A weight comparison counts toward product specifications. Merely fetching the two pages falls short of a comparison. Delivery times per shipping service count as options. A task can recover an object without recovering its purpose.
4. **Extras.** Unrequested concrete fields, output types, checks or scopes count once per distinct claim, including specific examples suggested as possible objectives. Generic language, implementation steps described only as context and incidental facts about the data are ignored. A branch list phrased as an objective counts as an extra. A navigation step to reach the careers page is context. These boundaries are subjective. An extra can be factually correct about the server while unsupported as a user request.
5. **Scores.** Precision is matches divided by matches plus mapped extras. Recall is matches divided by the frozen reference count. F1 is their harmonic mean. All counts are pooled across requests. The intervals resample paired requests within each service 10,000 times (seed 735). They condition on these two services and these exact judgments. They omit variation across annotators, agents and model runs.

## How to use the evidence

The I6 gain over I3 is uncertain on this slice. The Fetch summaries in particular often inherit detail from the page contents. A useful follow-up experiment would add irrelevant sections to an otherwise identical local page and check whether the recovered requirements change. A second reviewer should independently annotate shuffled predictions using the frozen references and adjudicate disagreements before using these scores for release decisions. A fresh task set is needed to evaluate changes inspired by these cases.
