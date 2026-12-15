> Public export includes the harness, synthetic fixtures, independent questions and scores. Raw transcripts, model packets, operator and judge artifacts and records.zip remain in the private lab bundle. The verification commands below require the full bundle.

# EM-4 intent_v2 on ten packaged MCP servers

This experiment replaces the synthetic MCP handlers from transfer100. The local mocks now implement upstream APIs. Published MCP processes run behind the actual stdio capture proxy. No hosted accounts were connected. Backend coverage is limited to the scenario domain. The selection is inherited from transfer100, without a new usage ranking.

## Verification checklist

- [x] Launch real published server packages. See runtime/package-lock.json, aws.lock, jira.lock, route.cjs, servers and run.py. Local editions and community servers can differ from vendor-hosted products. Node HTTP traffic is mapped to a per-process loopback backend. Python clients use configured endpoints.
- [x] Enumerate tools/list to completion in prep.py and again at execution. See operators/*/catalog.json for full schemas and server.json for initialize responses. All 445 exposed tool entries were available to operators. They could choose which to inspect. Availability does not imply mock support for all tools.
- [x] Separate author received truth/brief.txt, no catalogs or adapters. Ten questions per domain, 3 predetermined criteria each. All synthetic and independent sessions. No repeat of the original transfer100 prompts.
- [x] Independent operators received questions, catalogs and their own output. They selected calls via operate.py. Follow-up operators completed interrupted work from existing tool results on GitHub, AWS and Shopify without repeating writes. Answers and operator-assessed completion in operators. The six partial cases are GitHub 3/7 and Stripe 1/3/9/10. Slack thread metadata can lag after a reply. Notion comment order lacks timestamps.
- [x] EM-4 proxy captured 225 actual calls plus 225 in a second run. records.zip contains the 200 SQLite captures, tool actions/answers and local API request logs. Same action inputs and order. The first pass includes operator waits, batch scheduling, process restarts and interruptions. In the second pass each case runs continuously against fresh mock state. Exact results match on 80 cases. Removing only Supabase random wrapper markers and Jira local browse ports reconciles the other 20. No normalization before inference.
- [x] Run unmodified mcp_capture.insight.analyze on database copies. evaluate.py passes a callback at the existing llm_fn seam. No Anthropic credentials or Claude CLI were available. Five blind agents supplied hypotheses for 91 unique exact production prompts, with memoization across matching prompts. Prefix + separator + tail reconstructs model input and is hash checked. This exercises actual grouping, evidence rendering, recognition, ranking, abstention and persistence, with a substitute proposer. It does not establish accuracy with the default provider. Model input is clipped by production code. An unknown grouping suppresses the proposal. See engine/*.
- [x] Five independent agents, one judge per pair of services, scored opaque records using judges/guide.txt and the predefined criteria. One judge per item. Identical grading inputs were deduplicated. See judges/* for inputs, grades and mappings. No credit for hypotheses that appeared only among alternatives. Context separation relied on instructions in shared storage, not access control.

## Results

Original 100 sessions produced 102 decisions, all unknown. 45 requests had an uncertain grouping. 55 requests produced 57 ties, including two split GitHub requests. Precision among asserted goals is undefined at zero coverage. Including tentative claims gave 7/300 criteria, 1 fully covered request and 4 requests with extras. The fresh sequential replay had 96 ties and four likely goals. None of the four selected goal texts recovered both central purpose and target under the strict judge. Including tentative claims gave 22/300 criteria, 5 complete requests and 16 with extras. Four cases are too few to estimate conditional precision reliably.

Thirty requests shared an exact record of ordered tool names, arguments, redacted results and errors with another question in the same service. Ignoring the two volatile wrappers raised that to 41. All of these were unknown on both passes. These are positive examples of ambiguity, not labels for the remaining sessions. Rank uses ordered tool names and completion/error evidence. Two alternative goals can share the same observed prefix, even when arguments are informative. A tie between hypotheses is not proof that two real requests had identical traces.

## Reproduce

With Python 3.12 and the neighboring capture package present, run from this directory with assertions enabled.

```sh
python -m pip install mcp==1.29.0 'httpx>=0.27' 'starlette>=0.37' 'uvicorn>=0.30'
python verify.py
python audit.py scores.csv
python report.py study.html
```

verify.py reads the archived captures and frozen blind proposals, reruns the actual decision engine, checks all recorded decision fields except creation timestamps, validates scores and checks the paired calls. It never invokes a paid model. For a fresh tool run, install Node 24 dependencies via npm ci --ignore-scripts in runtime, create virtualenvs aws and jira with the corresponding lock files, and use a fresh working copy. Run python prep.py SERVICE then pass a JSON mapping of case numbers to arrays of [tool, arguments] on stdin to python operate.py SERVICE. Use the original calls in records.zip if desired. Use python evaluate.py replay SERVICE once after collecting calls. New traces and random wrapper values can require new blind proposals and judge outputs. Never reuse a state directory across studies.
