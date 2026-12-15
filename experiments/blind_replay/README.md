# Blind reconstruction from MCP tools

A user-facing agent answered 17 synthetic messages across 12 independent conversations. It called two unmodified MCP server implementations through the production EM-4 stdio proxy with capture level 3. A separate agent in a fresh context received only [instructions](instruction.txt) and [the blinded packet](fixtures/packet.json). It saw tool catalogs, ordered calls, arguments, flags and results. It received no original prompts, final answers, turn boundaries, timestamps, private case identifiers or reference list. Access separation was by instructions and fresh context in a shared workspace, without OS-level isolation.

## Result

| Measure | Observed |
|---|---:|
| Tool calls with a returned result | 35/35 |
| Messages leaving any tool calls | 15/17 |
| Messages with their own aligned reconstruction, including one uncertain split | 15/17 |
| Reconstructed reference details on visible turns | 37/56 |
| Reconstructed reference details overall | 37/60 |
| All reference details present | 4/17 |
| Exact strings | 0/17 |

The reader received 11 unique traces. The same output was reused for identical inputs. It produced 14 distinct trace-level request entries, counting multi-request traces separately. This yields 15 entries after restoring the duplicate. Each entry cited only calls inside one true turn. No extra entry appeared. These counts measure alignment, not the correctness of each interpretation. Only two of three subsequent visible boundaries were marked likely. One was uncertain. Known session grouping and small, hand-written tasks make this easier than production. The reconstruction was requested in English even for Hebrew questions. No claim about exact wording follows from that metric.

Three observations constrain a product built around these traces.

* In q2 and q6 the same conversion, arguments and returned result serve two different questions. One wants a clock time alone. One asks whether it is later than 17:00. A single confident claim about the decision would be unsupported.
* q9 asks for two cities. The assistant queried three, then checked the full ranking. The observer inferred three. Extra retrieval, sorting, rounding and verification steps can come from the assistant.
* The last messages in q9 and q12 left no calls at all. The server alone cannot even count them. A client-supplied turn signal could make a silent turn observable. It would still leave the content unknown.

There were 7 distinct ordered traces using names and errors, 11 with arguments and 11 with results. Distinct trace counts are not model scores. Only the full packet was given to the observer. The observed data supports a **partial request with citations and unknowns**. This experiment does not replace the default production abstention policy or show improvement over I6.

## Checking the run

Use Python 3.12. From this directory the archived data needs only the standard library.

```sh
python -m unittest test_replay
python score.py
python report.py > report.html
```

[Initial prompts](fixtures/questions.json), [follow-ups](fixtures/follow.json), [answers](fixtures/answers.json), [later answers](fixtures/follow_answers.json), [mapping](fixtures/private_map.json) and [predictions](fixtures/predictions.json) support case-level inspection. No real customer data was used.

The experiment author defined [60 criteria](fixtures/criteria.json) before the observer run and manually labeled [matched one-based indices](fixtures/grades.json) after it. Score only the primary paraphrase, excluding uncertain alternatives. Require all components in a grouped criterion. An unrequested detail does not cancel a matched detail. This is coverage, with no penalty for false additions. The author saw the source and predictions. An independent judge did not verify these labels. Borderline calls include the following.

* q1 uses order dates since there is no delivery date. q3 accepts identifying products as asking for their names.
* q5 asks explicitly for both counts. The observer described a percentage of the total without explicitly requesting the denominator count, missing that combined criterion.
* q7 gets credit for cheapest in-stock shoes even though extra options were implied. A 140 balance does not recover the dollar denomination or gift-card type. The follow-up gets shortfall credit, but loses the currency-specific budget criterion.
* q9 loses the two-city cutoff. q10's comparison and q11's recommendation were mentioned only as possibilities.

## Fresh execution

Use an empty working directory and the Python MCP SDK (tested with 1.29.0). Place the two pinned raw files below in that directory. The harness verifies their Git blob hashes. SQLite is the archived reference implementation. Time is a historical release-compatible source. Only local, synthetic test data is appropriate here.

* [upstream/sqlite_server.py](https://github.com/modelcontextprotocol/servers-archived/blob/9be4674d1ddf8c469e6461a27a337eeb65f76c2e/src/sqlite/src/mcp_server_sqlite/server.py)
* [upstream/time_server.py](https://github.com/modelcontextprotocol/servers/blob/f3e14698c94852f4cb464d6859432b8fa2f79779/src/time/src/mcp_server_time/server.py)

Set EXP to the absolute path of this experiment in the checkout. Run the approved synthetic batches once per fresh work area.

```sh
for n in 1 2 3 4 5
do
  python "$EXP/run.py" < "$EXP/fixtures/actions$n.json"
done
python "$EXP/packet.py"
```

The first four batches answer the initial requests, and batch five covers follow-ups. Each batch starts a fresh stdio connection per active conversation and appends to the same per-conversation database. A fixed seed generates the store. The time implementation uses the execution date, so clock results, daylight offsets and content hashes can change. Compare fresh results by conversation using the new private map. Replaying batches tests tools and capture. A new assistant may choose different tools and requires new grading.

For a new study, provide only the catalog, prompts and access to the batch runner to the first agent. Give the second agent only instruction.txt and the new packet.json in a fresh context. Never send the private map or actions batches. The optional `python "$EXP/reconstruct.py" packet.json --send-to-model` uses the existing Claude provider one trace at a time and can incur charges. Only use it for approved synthetic data. This provider path was checked with a stub. The reported run used a separate ChatGPT agent seeing the complete deduplicated packet. Neither mode should be used on private traces without authorization. Manually grade new outputs against a new frozen rubric. The archived scorer is specific to these fixtures.

## Paired follow-up

See [the fresh paired comparison](paired/README.md) for the original and experimental evidence prompts on 23 new messages. The default remains unchanged. The experimental CLI accepts saved outputs for an offline review.

[External transfer study](external/README.md) covers six external endpoints, a level 1 sensitivity run and a capture fidelity check.
