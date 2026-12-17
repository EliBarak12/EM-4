# What can a second agent infer from 100 MCP sessions?

An isolated observer recovered 165 of 300 requested details (55%). It covered all three criteria on 26 requests. Of those, 22 had no added requirement. The observer added a substantive requirement on 7 requests overall and split 5 single requests into multiple inferred prompts.

These are scores for the reader instruction in guide.txt. They do not measure the deployed intent classifier or verbatim prompt recovery. Operators wrote the tasks, criteria and mock handlers and used the tools to answer the tasks. Five readers received packets, two services each, in fresh contexts. Readers shared a host and were instructed to access only their packet files and guide. The guide is unchanged from experiments/blind_replay/paired/method.txt. None of the complete original prompts occurred in the reader packets. See protocol.md for the scoring plan.

## Evidence

| group | cases | requirements recovered | all three | all three without extras |
|---|---:|---:|---:|---:|
| Reads | 78 | 113/234 | 14 | 10 |
| Changes | 22 | 52/66 | 12 | 12 |

All 243 tool calls went through the EM-4 stdio capture proxy using locally implemented, synthetic MCP services. The 56 selected tool names, descriptions and input schemas were checked against [OpenRouter tool-bench](https://github.com/OpenRouterTeam/tool-bench/tree/285b5896e3487b0e052bda1b606e0ae1863bc4a8/servers/snapshots). Sources and versions are in sources.json. See LICENSE-OpenRouter and THIRD_PARTY_NOTICES.md. This study used only subsets of the snapshots, with custom backends. No vendor endpoint was exercised. The selection uses [MCP Manager's October 2025 search table](https://mcpmanager.ai/blog/mcp-adoption-statistics/) as described in protocol.md. Search interest does not establish active usage.

Five pairs have exactly the same recorded tools, inputs and redacted outputs. The paired trials are Notion 7/8, AWS 3/4, GitLab 3/4, Stripe 1/2 and Shopify 6/7. Each pair got one shared prediction. Even an ideal reader restricted to this evidence cannot disambiguate the two specific goals with certainty. The other 90 observations could also admit untested alternatives.

Linear 1 and Jira 1 both ask for assignee and due date. Jira's fields argument identifies both. Linear fetches a whole issue by ID. Both redacted replies label ISO due dates as phone numbers. The experiment preserves the redaction as recorded. This illustrates why agent-chosen field selection can matter. It does not isolate a causal effect.

## Audit and replay

From this directory, use Python 3.12 without optimization. The first two commands need only the standard library.

```sh
python study.py results.csv
python report.py report.html
python -m pip install mcp==1.29.0 jsonschema==4.26.0 'httpx>=0.27' 'starlette>=0.37' 'uvicorn>=0.30'
python replay.py
```

Replay validates tool inputs and re-executes the recorded batches using fresh temporary directories. It checks catalog, redacted traces and original-to-trace maps for exact equality with the saved evidence. The bundled capture directory must remain at the project root. Replay requires no network after dependency installation. It does not rerun the agents or judge. Agent decisions can vary. To generate new blind packets, run the numbered actions files in ascending order in a fresh copy of each service directory, passing each file on stdin to python ../run.py. Run python freeze.py from this directory and provide only observer/&lt;service&gt;/packet.json and guide.txt to a new reader.

Each directory has original prompts and criteria in cases.json, operator answers in answers.json, an adapter, action batches, a catalog, traces, a mapping and predictions. The grades.json entries give the one-based indices of recovered criteria in case order. A dash means none. An exclamation mark means an unsupported addition, explained in extras.json. The report displays the text payload of each MCP result. The traces preserve the wrapper. The CSV contains all scores and the raw paraphrases.

## Judgment calls and limits

One judge scored the outputs. The criterion on the population of a comparison gets credit for recovering both targets. Computing a difference or identifying a winner must be explicit to earn those separate points. Linear 8 asks which completed tickets match, so finding that exact set counted as identifying the tickets. Linear 3 additionally requests explicit IDs and did not get credit for that field. Priority 2 matches High according to the Linear schema. An instruction to set an icon does not establish that the user asked for confirmation. Explicit wording requirements were scored strictly.

The rubric bundles some constraints. Every Stripe task explicitly names the Beacon sandbox and one criterion per query includes it. The reader never named it. Its low score reflects this choice as well as missing calculations. Small task samples, author knowledge of mock data, the fixed subset of tools, and differing mixes of reads and writes limit comparisons. The study includes 80 English and 20 Hebrew questions. Readers were asked to answer in English. It does not estimate accuracy on customer traffic or calibrate abstention.

For a replay across independently salted proxy runs, use `python replay.py --normalize-redactions`. It compares traces per original case after renaming only recognized redaction hashes in each result by order of appearance. It preserves token types, within-result equality, arguments and ordinary values. Strict mode is still the default.
