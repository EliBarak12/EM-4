# EM-4 live checks · 16 December 2026

## What was exercised

A PostgreSQL 16.2 run linked **33 distinct tool events to 18 decisions across 13 sources**. Every captured event ID appeared once in the decision join. Initialization, discovery and notifications are excluded. Three decisions were likely and 15 were unknown. This is coverage on intentionally selected tasks. No accuracy rate follows from it.

| Route | Sources | Calls | Validation |
| --- | --- | ---: | --- |
| Streamable HTTP | DeepWiki, Microsoft Learn, Cloudflare | 5 | Real public endpoints. The client used the proxy through ASGI. Initialization, catalog, response IDs, nonempty content and tool errors checked. Public documentation only. |
| stdio | Official reference filesystem server 2.4.3 | 3 | Discovered 16 tools, created a directory, wrote a report and read it back. Independently compared disk contents in a disposable directory. |
| Host invocation adapter | Notion, Spaces, GitHub, Library, Sites, Search, plugin directory, Pets, video tool information | 25 | Wrapped selected real connector invocations and recorded operation names, timing and status through the host hook. Only synthetic content was allowlisted. These integrations did not expose raw MCP network traffic. |

The private Notion incident drill and the release review document were both edited and read back. A second Notion workflow found the drill by title, fetched it, added an escalation threshold and verified the revision. The second Spaces workflow added and verified rollback criteria. The GitHub branch creation was checked against the Git remote. Provider response bodies and private resource IDs are excluded from this report.

[Initial profiles](plans.json) and [follow-up profiles](workflows.json) were used in successive passes on separate streams. The three likely workflows were the two follow-up edits and the filesystem write. Long gaps caused abstentions on the earlier document creation traces. The workflow comparison sees tool order and errors. It cannot identify the exact wording, the incident threshold, or a hidden motivation from these tool names. These profiles were chosen for the tasks. This is an integration check, not a blind model evaluation. There was no live model provider in the run.

## Local load

Python 3.12, local PostgreSQL 16.2, loopback TCP, small synthetic requests, default batch 200. Each HTTP replica had its own minimal JSON-RPC responder and shared the database. Tests count persisted rows and distinct request IDs after drain. These are short runs without remote provider latency, TLS, a load balancer or LLM inference.

| Check | Recorded | Throughput | Notes |
| --- | ---: | ---: | --- |
| Single HTTP process, 4 clients | 3,000 / 3,000 | 737/s | p95 8.07 ms |
| Single HTTP process, 24 clients | 3,000 / 3,000 | 405/s | p95 142.10 ms. More concurrency hurt throughput. |
| Four HTTP processes, 5 clients each | 12,000 / 12,000 | 2,038/s aggregate | Per-process p95 13.75–14.51 ms. No unmatched replies, drops or write errors. |
| Python middleware, 64 clients, paced | 60,000 / 60,000 | 1,998/s | 30.026 s including drain. p95 0.84 ms for the wrapped in-process call, excluding asynchronous persistence. |
| Offline decisions after that run | 6,000 / 6,000 groups | 201/s | All 60,000 events linked. No model. A prior run took 7.17 s versus 29.89 s here. Investigate variance before sizing. |

An earlier 1 ms idle threshold split 60,000 paced calls into 25,523 decisions. The reproducible load check now waits 1.1 s after capture and uses a 1 s gap for ten-call synthetic streams. The application default remains 30 s. Size inference separately and measure real payloads before rollout. PostgreSQL test databases accumulate uniquely named benchmark tenants.

## Reproduction

From capture/ after a frontend build, install the Python package with its postgres and test extras. Set MCP_CAPTURE_SINK to an isolated PostgreSQL database. Run the public and filesystem checks on a fresh database. The private host session is excluded from replay.

```sh
python -m pip install '.[postgres,test]'
python -m pytest tests -q
python checks/live.py
python checks/filesystem.py
python checks/load.py --calls 60000 --rate 2000
PYTHONPATH=. BENCH_REPLICAS=4 BENCH_CLIENTS=5 python checks/http_load.py
```

The Python suite passed 33 tests. A separate replay of 200 historical captures with frozen proposals preserved the original decisions. That replay requires the full local study archive. The npm tarball initialized six tables. A clean wheel install repeated the live public calls and the packaged worker produced three decisions. Browser checks against the built app covered invalid and valid tokens, search, source, category and status filters, details, logout and narrow viewport overflow. Run npm test in dashboard/ with Playwright Chromium installed, a populated dashboard running, EM4_URL and MCP_CAPTURE_UI_TOKEN set. Docker was unavailable, so the Compose stack has only been checked statically.
