# Which arguments help distinguish requests?

21 December 2026. We tested whether a reader with a small evidence budget can find a value the user mentioned. We also tested how a filter change appears across turns. These diagnostics measure access to clues. Full intent accuracy on real user conversations remains unmeasured.

## Ranking across tools

[The replay](parameter_replay.py) uses 225 archived calls from [ten packaged servers with mocked upstream data](../../experiments/original100) and 243 from [ten simulated services](../../experiments/transfer100). Of 200 scripted requests, 134 involved multiple calls. Request boundaries are given. All selections for each dataset finish before loading its questions.

A hit requires a selected scalar to occur in the prompt after case folding with word boundaries. Numbers count. Booleans and strings shorter than three characters after trimming do not count. A **distinctive** hit additionally requires the value to be absent from the other nine questions for that server. Exactly 142 requests have any match in the eligible inputs and 41 have a distinctive match. These are ceilings for this test. Even a distinctive hit may be incidental. Translations, SQL expressions and implicit constraints often have no literal match.

| Ranking | Hit in first | Hit in first 3 | Distinctive in first 3 | Distinctive in first 8 |
|---|---:|---:|---:|---:|
| Input order | 117 | 130 | 26 | 36 |
| Longest first | 63 | 112 | 28 | 34 |
| Current turn | 122 | 142 | 31 | 40 |
| Current and client | 122 | 142 | 35 | 40 |
| Current and user | 122 | 142 | 34 | 41 |
| All signals with unrestricted first place | 104 | 141 | 36 | 41 |
| All signals, first place reserved for current evidence | 122 | 142 | 34 | 41 |

All counts use the same 200 requests. The 12 additional hits in the first three all came from transfer100, with zero losses. Original100 stayed at 61/100, and transfer100 went from 69 to 81/100. Distinctive hits rose from 4 to 5 on original100 and from 22 to 29 on transfer100. Several literal hits were generic words such as “customer”. We adjusted the ranking after inspecting development cases, including nested operation parameters. The two datasets are development checks. A fresh evaluation is needed before making accuracy claims.

**History sensitivity.** Each server's ten scenarios run in archive order with synthetic users assigned round-robin across three IDs. The replay compares against earlier turns, assigns sequential timestamps and assumes results were available before the next call. Under 20 shuffles of those user assignments with fixed order and group sizes, the final ranking gave 141–142 hits and 32–36 distinctive hits in the first three. The client-only variant beat the combined method by one distinctive hit in the default split. This provides little evidence for personalization. Recurring routes were common. In 46/200 cases the same normalized tool sequence appeared at least three times earlier on the server. In 55/200 it appeared earlier for the synthetic user. Those counts do not establish that the sequence was automatic.

## Follow-ups

[The second check](followup_replay.py) replays frozen calls and catalogs from the [paired](../../experiments/blind_replay/paired) and [external](../../experiments/blind_replay/external) experiments through the middleware, SQLite, worker and context reader. These are archived agent interactions with real server implementations and simulators using scripted requests and test data. The harness provides boundaries, synthetic timestamps and a separate trusted test identity for each thread. It sends blank transcript text. Linking these turns checks handling of supplied identity and boundaries.

| Archive | Threads | Calls | Follow-ups | Value changed | Input omitted | Neither | No calls |
|---|---:|---:|---:|---:|---:|---:|---:|
| Paired | 16 | 50 | 7 | 5 | 0 | 0 | 2 |
| External | 24 | 39 | 6 | 2 | 2 | 1 | 1 |

All ten visible follow-ups had a prior turn in the same thread. Seven had a changed value in the first eight hints. Two dropped a catalogued filter, `min_employees` or `partner_id`. The remaining one switched tools. The three silent messages created no tool evidence. A changed SQL string only shows that the query changed. The model would still need to establish what the user requested.

## Cost and limits

The worker stores bounded profiles off the forwarding path. Reading a turn profile and both histories takes up to three queries. Opening up to eight selected fields takes one additional query. Other reconstruction reads and model calls are separate. A disposable PostgreSQL upgrade from f79d573 exercised 21 turns using a deterministic reader. The local middleware load check with two database writers stored 5,000 unique calls with zero drops at 1,492 calls/s and 4.24 ms p95 wrapper time. The offline worker processed 500 ten-call groups at about 80 groups/s. This was a short run with synthetic payloads, no network upstream and no language model. The model's throughput, quality and cost remain open.

## Reproduce

Run from `capture` with the repository's test extras and no inherited deployment settings. The final command requires a disposable PostgreSQL database and the postgres extra.

```sh
python -m pytest -q tests
PYTHONPATH=. python checks/parameter_replay.py
PYTHONPATH=. python checks/followup_replay.py
MCP_CAPTURE_WRITERS=2 PYTHONPATH=. python checks/load.py --calls 5000 --rate 1500 --batch 250
```
