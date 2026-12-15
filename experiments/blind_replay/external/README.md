# External MCP transfer study

This is a test of the experimental reader prompts on a new type of traffic. It is not a test of the default production model or a measurement of customer behavior. All 30 messages and all business records were synthetic. No live service accounts or vendor credentials were used.

## Sources and fidelity

Each target was exercised through the actual EM-4 stdio proxy with Python MCP 1.29.0. [execute.py](execute.py) contains full commit pins. No application logic was taken from the earlier SQLite or time examples.

| Source | What's running | Original / evidence details matched | Evidence extras |
|---|---|---:|---:|
| [Greyfield CRM](https://github.com/greyfieldsoftwaresolutions/mcp-server-demo/tree/fa58f92ece7dd77550d02d27218e61a67dd6fe53) | Public demo server with its own generated business database | 10 / 10 of 18 | 2 |
| [ERP](https://github.com/AntoniRomera/mcp-erp-server/tree/6f065f597080b916c1e00320516a5a3001c8110d) | Community ERP bridge in built-in demo mode | 7 / 7 of 17 | 0 |
| [AVEVA Connect](https://github.com/smslavin/connect-data-services-mcp/tree/4cdd0d3ee2b4d2fea7900a400d96cee2bc64af8b) | Community connector, historical SDK 1 compatible revision, vendor API replaced by built-in plant simulator | 11 / 14 of 23 | 0 |
| [Sentry](https://github.com/modelcontextprotocol/servers-archived/tree/9be4674d1ddf8c469e6461a27a337eeb65f76c2e/src/sentry) | Archived MCP reference server with local HTTPX fixture transport and three invented issues | 4 / 4 of 15 | 3 |
| [Metabase simulation](https://github.com/ForestAdmin/demo-mcp-servers/tree/89264c3268f2be3fc91b0ac86c295bc60ecdc15d/metabase) | Forest Admin's demo handlers and seeded cards behind a local stdio adapter | 5 / 6 of 16 | 0 |
| [Intercom simulation](https://github.com/ForestAdmin/demo-mcp-servers/tree/89264c3268f2be3fc91b0ac86c295bc60ecdc15d/intercom) | Forest Admin's demo handlers, seeded synthetic tickets and a local write journal per conversation | 16 / 16 of 22 | 0 |

The last two are replicas from the same project, not the hosted products. Intercom IDs are deterministic and may repeat across isolated conversations. Ticket writes never left the demo. The first four targets scored 35/73 with the evidence method, the two replicas 22/38. A Plaid sandbox developer account would require credentials and was not used.

## Interpretation

The [protocol](protocol.md) was written before grading. The executor used three numbered batches plus followactions1. Each trace corresponds to a known conversation, with turn boundaries withheld. Both readers saw identical anonymized-by-key, level 3 telemetry containing full arguments and redacted results. The reader contexts were isolated by instruction on a shared machine. The 22 unique traces were each shown once per method. q7 and q8 share an ERP trace and q13 and q14 share a Sentry trace. Each duplicate gets the same predictions, but is scored against its own original request. No prior study prompts were changed. The two instruction SHA256 hashes are d64d04c7091ff790727984fb5df642ed310d49b10e83189f59dd1450b93a2589 and 038883db5a3aa1f461427d7f8aa9408621e957771d51dbb548af0b5c28c4159d.

* Overall recovery rose from 53/111 to 57/111 (+3.60 percentage points, paired bootstrap 95% interval +0.92 to +6.67). Extra requirements rose from four to five. The predeclared joint improvement criterion failed. Three of the four additional hits came from preserving an explicit namespace. The other came from preserving an archive-state filter.
* Among 56 manually labeled requirements with a specific signal, recovery rose from 51 to 55. Only 56 of 111 requirements had such a signal. Full coverage was 0/24 initial requests and 3/6 follow-ups with both methods. A separate default-level run with redacted arguments and no results recovered 48/111 with two fully covered turns and three additional claims. It was graded after unmasking, so treat this comparison as exploratory.
* Manual assessment counted a generic record lookup as identifying an object, never as identifying the requested fields. q3 full-text procurement search cannot prove title-only matching. q4 stage counts and values matched but the two intended stages were absent. q11 credits numeric sample caps as counts. q13, q14 and q16 receive an extra for asserting a general summary. q17 credits the specific failed-payment report without treating its built-in time window as another request. q18 selecting a specific alert is not listing all alerts. q24 selecting an ID does not prove the conditional rule. L1 hidden email identities and opaque report IDs did not earn specific address or business metric credit.
* This is one run per method, scored manually by the investigator with arm identities randomized by unique trace. Wording can leak identity. Resampling 22 trace clusters accounts for duplicate inputs but not model, evaluator or task-design variance. Scores are coverage, not accuracy, production readiness or vendor rankings.
* With perfect grouping, 22/29 visible turns were single calls. The default decision policy would withhold a specific intent for these even before other checks. A translated follow-up was invisible. No production model was called.
* Repeating the frozen actions gave all 39 tool calls with matching arguments, flags and catalogs. Six responses varied only in timestamps. The original redactor misclassified ISO dates and epoch timestamps as phone numbers. Check q5 invoices, q20 daily data and q21 ticket timestamps in [the packet](data/packet.json). Unquoted replacements in embedded tool text can invalidate the inner JSON. This study preserves the defect and does not change capture privacy defaults.

## Local verification

From this directory on Python 3.12 with the MCP SDK installed, run

```sh
python results.py
python low.py
python -m unittest test_study
python field_report.py > report.html
```

The saved packet, masked grades, source questions and predictions are sufficient to recalculate the reported metrics. Regenerating model outputs is a new experiment requiring regrading. For a fresh tool run, use a new empty directory for each level and check out each repository from the PINS mapping to src/KEY at its exact version. Set EXP to the absolute path of this external directory. All versions are for local testing only. For the same-day level 3 check, run

```sh
for batch in actions1 actions2 actions3 followactions1
do
  STUDY_LEVEL=3 python "$EXP/execute.py" < "$EXP/data/$batch.json" > "$batch.out"
done
python "$EXP/../packet.py"
python "$EXP/check_replay.py"
```

The water dataset has a moving 48-hour window and Metabase dates are relative. On a later date use the frozen packet for exact scoring. For a new level 1 run use STUDY_LEVEL=1 in a separate directory and export with packet.export(Path("captures"), "args"). A queued synthetic action replays in its own case, so never mix studies into an old capture folder. Do not provide source questions, grader data, execution batch files, actor IDs, original answers or unredacted private data to a blind reader.
