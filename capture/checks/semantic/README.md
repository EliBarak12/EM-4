# What helps recover a request from MCP calls?

December 17, 2026. See the [protocol](protocol.md), [machine-readable scores](results.json), and [separate paired SQL probe](sql_results.json).

## One request per trace

We compared three reader instructions on the existing [transfer100](../../../experiments/transfer100) synthetic sample. Each request had three criteria set before this comparison. Three context-separated model agents received the same 95 unique tool traces without prompts or answers. We reused one prediction for each pair with identical traces. Readers could see the other cases in their batch. Two further agents graded the three paraphrases together in a different pseudorandom order per request, blind to methods and status. All agents shared a model family and workspace. Separation was by instructions and context. No real user traffic or live SaaS endpoints were involved.

| Method | Clean /100, judges A and B | Mean recovered criteria /300 | Mean requests with extras /100 | Classified likely /100 |
| --- | --- | ---: | ---: | ---: |
| Direct | 19, 19 | 176 | 24.5 | 87 |
| Step analysis | 17, 18 | 175.5 | 24.5 | 100 |
| Competing goals | 21, 22 | 170.5 | 12 | 50 |

Competing goals led on the primary metric, with fewer unsupported additions and lower detail recall. Comparing it with direct reconstruction gives +2.5 percentage points, with a paired 95% service bootstrap interval from −3 to +9. There were only ten services and one model run per method. On reads alone, direct had 9 clean matches versus 7.5 for competing goals out of 78. On writes, competing goals had 14 versus 10 out of 22. No method returned unknown. A likely label is uncalibrated. Naming the platform or sandbox can affect grades even when the action was clear. These numbers should not be combined with the older transfer100 scores from different prompts and grading.

Step analysis drew on [IntentMiner](https://arxiv.org/abs/2512.14166). Its LLM alignment metric differs from the three-criterion test here. Competing goals drew on the idea of multiple goals explaining a trace in [plan recognition](https://ijcai.org/proceedings/2009/296). Neither arm replicates the original algorithm. [PostHog's MCP instrumentation](https://github.com/PostHog/posthog.com/blob/master/contents/docs/mcp-analytics/intent.mdx) can ask for agent-provided context. Such explicit signals were excluded from the blind inputs.

## Reproduce

From this directory, run these commands with Python 3.11 or later.

```sh
python prepare.py /tmp/em4-readers
python evaluate.py packets observations
python evaluate.py score observations
```

The first command creates one packet per service. Give each reader the ten service text files and only its method instruction. Save the returned JSON as direct.json, steps.json and contrast.json. Use a separate directory to repeat the trial with new outputs. The second command rebuilds two randomized grading packets from predictions. Keep these away from readers. The third command uses the frozen judge responses one.json and two.json to regenerate results.json. Each judge string encodes the matched criteria by index, a dash for no matches, and an optional exclamation mark for an extra. The live model calls are not required to rescore.

The recorded operations were re-executed with the upstream MCP Python SDK 1.29.0 and the local transfer100 simulators. Run python replay.py --normalize-redactions from that experiment's directory. All 243 calls matched after normalizing redacted token hashes in results, with changes in 37 of 100 trials. Normalization preserves the type and repeated-value relations within each result. The strict default still checks equality of raw traces and IDs.

## Separate multi-turn probe

We used the unmodified [archived SQLite MCP server](https://github.com/modelcontextprotocol/servers-archived/blob/9be4674d1ddf8c469e6461a27a337eeb65f76c2e/src/sqlite/src/mcp_server_sqlite/server.py) with synthetic incidents. Save the pinned file as sqlite_server.py. From capture run the following command with the 1.29.0 SDK available.

```sh
PYTHONPATH=. python checks/semantic/sql_probe.py /path/to/sqlite_server.py /tmp/fresh-probe.db
```

This runs 18 read-only calls with three scripted conversations per variant. Reconstruct the broad and selective server scopes separately under tenant synthetic. Both blind readers used the contrast option in the actual batch validator via a test adapter with one evidence round per conversation. The agents received turn boundaries. Manual comparison against the scripted questions required the right target, field or computation and constraints. Broad SELECT * calls recovered 0/9 in full, despite 4 likely labels. Explicit projections and calculations recovered 9/9. The prompts, filters and underlying records were the same. Queries were hand-authored to expose or withhold the requested projection. Both arguments and results changed together. This tests observability under controlled conditions, with no estimate of how often a production agent would choose such a query.
