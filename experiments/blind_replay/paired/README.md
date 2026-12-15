# Paired blind reconstruction

The previous dataset was useful for designing the new prompt. All 23 test messages here are fresh. This is an internal stress test on the same two domains. The author designed both the test cases and the new method. The reader instructions were fixed before collecting the answers. The [comparison protocol](protocol.md), [reference items](data/criteria.json) and [support labels](data/support.json) were recorded before the readers returned their reconstructions.

A tool-using agent answered 16 initial messages and seven follow-ups, including two that left no tool call. We ran unmodified SQLite and Time servers with synthetic data under the EM-4 stdio proxy. See [server versions and setup](../README.md). Both fresh ChatGPT readers saw the identical [level 3 packet](data/packet.json) in separate contexts. They had access by instruction only to that packet and their own instructions. The shared machine did not enforce process isolation. We withheld turn boundaries within each conversation, times of calls, answers, user messages and labels. Both readers were instructed to reconstruct in English. The optional provider code calls Claude one trace at a time and was tested only with a stub. The reported reader agents each saw the full batch.

| Measure | [Original](../instruction.txt) | [Evidence](method.txt) |
|---|---:|---:|
| Criteria with a signal in the trace recovered | 71/78 | 77/78 |
| All criteria recovered | 71/98 | 77/98 |
| Messages with all criteria present | 7/23 | 10/23 |
| Unsupported extra requirements | 1 | 1 |
| Visible messages with a single separate proposal | 19/21 | 18/21 |
| Identical wording | 0/23 | 0/23 |

The coverage change is +7.69 percentage points among trace-supported requirements, paired 95% bootstrap interval +1.49 to +14.94. Across all reference criteria the change is +6.12 points, interval +1.09 to +12.50. Four conversations account for all six additional matches. All four involved SQL, especially denominator counts, ordering and precision. Both readers attributed an extra fetched item to a user who asked for four. This is an experiment on one execution and one generation per method. The intervals cover only variation from resampling these 16 conversations. They do not establish repeatability across models or users.

## Grading and limitations

The grader saw X and Y in a separately randomized order per trace and the reference messages. It is possible to guess the approach from style and citations. The investigator who wrote the questions manually scored the reference details without a second reviewer. [Labels](data/grades.json) use one-based indices within each message and the [mask](data/mask.json) maps X to the zero-based method index. Unknowns do not earn credit. A requirement with a signal may still be an execution choice. An absent signal does not prove that no reasoning could ever recover it. The supported score is conditional on this manual subset. It cannot be quoted as prompt accuracy.

* q1 gives denominator credit for explicitly requesting total count. Describing the rate as a share of all orders alone missed it. q10 both omitted the price of each qualifying bag even though they asked about the fallback price.
* Equivalent time zones count for conversion. A zone name cannot recover the original city. q6 used Kolkata for Delhi and q9 used Los Angeles for San Francisco. Naming those cities as the user's words would be misleading.
* q11 includes all tiers by definition. q14 places the higher total first, an acceptable way to indicate which is larger. q15 gets numeric endpoints in order even though neither reader linked them into one interval. No credit for the meeting or duration. q16 distinguishes selecting the latest reviews from returning them in descending order.
* A turn is separately reconstructed if exactly one non-null proposal cites only calls from that turn. Merged content can earn detail credit but loses alignment. The original split q6 and q15. Evidence merged q2 and split q15. No silent message was recovered.
* This is an experimental command. The persisted production analyzer and its abstention rule remain unchanged.

## Reproduce

Run in experiments/blind_replay with Python 3.12.

```sh
python -m unittest test_replay test_paired
python paired/evaluate.py
python paired/render.py > paired.html
python reconstruct.py paired/data/packet.json --saved paired/data/evidence.json --review
```

Replay the four numbered actions batches then followactions1 using the [parent harness](../run.py) in an empty workspace with the pinned upstream files. Rebuild with packet.py. Current-time results will change. The actions were replayed successfully in a fresh workspace. To evaluate new predictions, run paired/review.py in a fresh experiment directory with private_map.json and first/ and second/ predictions.json files. It generates blind.json and mask.json. Keep the mask hidden until grading is complete. Never reuse the archived grades for new predictions.

To run the optional evidence method on authorized synthetic data with the configured Claude provider, use `python reconstruct.py paired/data/packet.json --method evidence --send-to-model`. This may incur charges.

The optional review step was built **after** seeing the results. It warns about zone aliases and multi-call ambiguity and replaces some English leading quantities derived from SQL row caps with an unknown marker. Unsupported limit phrasing is withheld. It has no way to tell whether the user requested the cap. On the frozen evidence outputs, it removes one incorrect count and two correct counts. No score above includes that edit. The lexical check is limited to the specified query and time tools, with no claim of complete SQL parsing or general protection against hallucination.
