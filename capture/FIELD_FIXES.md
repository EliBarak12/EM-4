# Capture and intent analysis after the four-server field review

The proxy observes MCP calls. It can estimate an action, its target and some constraints. The original question, the user's motivation and the answer seen by the user may remain unknown. A follow-up answered entirely from context leaves no server evidence.

## Upgrade

Back up the database and pause writers during the upgrade. Run `mcp-capture init-db` against the intended sink before starting updated services or read-only tools. Existing events get nullable columns. Earlier captures keep their original redaction and linkage. New projections do not recover lost data. Review old payloads separately before any model access. Run historical batch analysis separately from the streaming worker.

For each upstream, set a stable secret `MCP_CAPTURE_SALT`, explicit `MCP_CAPTURE_SINK`, `MCP_CAPTURE_TENANT`, `MCP_CAPTURE_SERVER` and `MCP_CAPTURE_ENV=production`. Select a capture level explicitly. Use 0 until approved to process arguments. The sample Compose gateway uses the existing level 1 default. Keep the proxy, dashboard and upstream credentials distinct.

## Findings and limits

| Findings | Change | Limit or deployment decision |
|---|---|---|
| G1–G3, G5 | Each gateway can hash a named identity header independently of an explicit forwarding list. Shared gateway credentials and HTTP actor hints never identify a user. The stream includes the actor and client name across session changes. | Use a trusted ingress that strips client-supplied identity and sets the verified subject. Header values are marked weak. See the [optional signed access-token profile](IDENTITY.md). mTLS verification belongs at ingress. A token hash rotates when the token changes. An opaque bearer alone cannot link user turns. Anonymous traffic relies on the session or remains isolated. |
| G4 | Record metadata from initialize, server/discover and namespaced client metadata. Cache observed server versions and tool annotations. | Missing metadata stays unknown. This covers discovery capture, not protocol conformance. |
| G6–G9, G11b | Apply the same redaction to stored arguments and results, including JSON in text blocks. Retain ordinary numeric values and dates, deduplicate equivalent text and structured payloads, keep head, tail and shape for clipped data. Store redacted error text at L3. | L0 stores metadata, L1 and L2 store redacted arguments, L3 adds redacted results. Free text can still contain sensitive data. Empty collections and status fields are hints. Success does not establish that the user received an answer. |
| G10, G25 | Production capture requires a sink and stable salt. Stdio requires an explicit sink unless development mode is explicitly enabled. Session deduplication uses a bounded cache. | Stdio actor hints should be unique per user. An ephemeral process identity cannot link restarts. |
| G11–G13 | Count overlap as zero idle time up to the latest completion. Worker estimates the split threshold from up to 512 prior calls for the same client in scope. It needs 30 usable gaps and two separated groups, otherwise uses 12 seconds. Fitted values range from 8 to 25 seconds. | These are heuristics. Explicit --turn-gap overrides both worker timing settings. Multiple tabs on one account can interleave. A consented host message carries an explicit boundary. Passive capture cannot reconstruct turns with zero calls. |
| G14–G16 | Plans can use typed scalar selectors on the final call. One completed call can distinguish otherwise identical alternatives. Tool prefixes provide a fallback category and catalog readOnlyHint is recorded when available. | Unknown remains valid without a matching plan. A tool name alone supports at most a partial reconstruction. A plan can be wrong. |
| G17–G20 | Anchor the turn ID on tenant, server and first event. Keep event membership in mcp_turn_events and current estimates in mcp_turn_estimates. Replacing overlapping analyses invalidates derived estimates. Validate evidence against opened values, including numbers and booleans. Store a rejection reason and a redacted attempted goal when available. | The key can change if the first event changes. Rejected text is excluded from dashboard details. Treat derived estimates as sensitive. A matching value alone cannot prove semantic correctness. |
| G21–G23 | Optional disk outbox, PostgreSQL COPY and writer pool. Check current and next two UTC months on startup and daily during writes. Process a stream when idle or when its oldest pending input reaches the watermark (default 30 seconds). Page by 256 calls and carry an earlier unfinished turn forward. | Carry-over reads up to 4,096 earlier calls. Out-of-order arrivals may need offline regrouping. If old rows block creating a partition, the writer warns and leaves those rows in the default partition for a planned migration. No automatic deletion. |
| G24 | A separate incremental reconstruction command consumes newly analyzed turns in batches of 100 with a version check before saving. | Repeat until drained. Failed model responses remain pending. Turns over 128 calls or the prompt budget return unknown with a reason. The older batch command retains its original scope limits. |

## Configuration

- `MCP_CAPTURE_IDENTITY_HEADER=x-verified-user` is an example for an authenticated ingress. EM-4 does not authenticate this value. Without a configured source, an inbound Authorization hash is used only if gateway authentication is off.
- `MCP_CAPTURE_FORWARD_HEADERS` lists comma-separated upstream header names. Keep it empty unless the upstream needs them. Custom forwarding requires HTTPS outside loopback. A gateway bearer token is never forwarded.
- `MCP_CAPTURE_STATUS_PATH` defaults to `status`, with dotted keys supported. `MCP_CAPTURE_EMPTY_STATUSES` defaults to `no_data`. Review each upstream's result schema before using empty rates.
- `MCP_CAPTURE_BUCKET_KEYS` explicitly enables selected short scalar values. The default stores only derived date-window lengths when available. Field names and counts can still be sensitive.
- `MCP_CAPTURE_SPOOL` enables a synchronous SQLite WAL outbox on a private persistent volume. Use a separate file for every gateway and destination. A restart replays committed entries. Monitor free space, drops and write errors. The default memory queue can lose events on crashes. Even with the outbox, a failure before the local commit or a full disk can lose telemetry.
- `MCP_CAPTURE_WRITERS` selects 1–16 PostgreSQL connections. Compose exposes the writer count and headers. Mount and configure a private volume explicitly to use the outbox.

A local plan can distinguish requests for the same tool.

```json
{"Docs":[
  {"goal":"Read button documentation","steps":["get_documentation"],"arguments":{"id":"button"}},
  {"goal":"Read menu documentation","steps":["get_documentation"],"arguments":{"id":"menu"}}
]}
```

## Agent access

`mcp_actor_calls`, `mcp_signature_daily`, `mcp_arg_values`, `mcp_sequence` and `mcp_transitions` are live SQL views over stored features. This avoids a second copy of sensitive data. Benchmark their query cost at the intended retention size before choosing materialized rollups. Repeated calls use a keyed digest of redacted arguments. Two inputs differing only in a masked value may collapse. Distinct actors measure observed identifiers.

```sh
pip install -e '.[observations,postgres]'
mcp-capture worker --tenant lab --server-name Docs --once
mcp-capture observations --tenant lab --server-name Docs
```

The stdio server exposes list_signatures, list_transitions, list_turns, get_actor_calls, get_turn and get_turn_context. Each instance serves one tenant and server with fixed read-only queries. Use separate database credentials with minimal privileges. The interface returns aggregate and call metadata only.

For an approved model endpoint, the local incremental worker reuses supported plan decisions and otherwise sends signatures, outcomes, selected buckets, prior identical counts and recent tool sequences. It can open specific redacted fields for that turn in two rounds. See [parameter selection and recurring routes](CONVERSATIONS.md#incremental-reconstruction) for history limits and the focus lookup. It reads the database directly and does not require the stdio server.

```sh
mcp-capture reconstruct --incremental --tenant lab --server-name Docs --propose --model "$MCP_INSIGHT_MODEL" --strategy contrast
```

## Regression and field measurement

Run `python -m pytest -q tests` from capture with the test dependencies installed. The suite includes a real filesystem MCP server, a scoped stdio observations client, simulated field failures, crash replay and synthetic model replies. The four original private server runs have not been repeated.

Keep a local JSON array of ground-truth windows outside the repository, one isolated run per server. Use UTC timestamps with milliseconds and nonoverlapping half-open intervals. An optional captured actor_id must be identical on every row. accepted_goals lists predeclared exact labels for the subset that can be graded automatically.

```json
[
  {"start":"2026-12-01T10:00:00.000Z","end":"2026-12-01T10:00:10.000Z","expected_calls":1,"accepted_goals":["Read menu documentation"]},
  {"start":"2026-12-01T10:00:30.000Z","end":"2026-12-01T10:00:35.000Z","expected_calls":0}
]
```

```sh
python checks/field_eval.py --tenant lab --server-name Docs /private/run.json
```

The evaluator reads the capture database only after inference and prints counts. It separates no observed calls, missing analysis, split or merged windows, exact event membership and goal matches. A blank window may also indicate capture loss. Review paraphrases against held-out questions separately. Never infer accuracy from the fraction marked likely.

A short local middleware run used a disposable PostgreSQL instance, two writers, a WAL outbox, 64 synthetic producers and a batch size of 250. At an offered 3,000 calls/s it persisted 12,000 unique calls in 4.005 seconds with zero reported drops. The separate local worker linked them to 1,200 groups in 7.48 seconds without model inference. This measures a brief ingest burst and offline processing on this host. It gives no sustained HTTP, model or production capacity guarantee.

```sh
MCP_CAPTURE_WRITERS=2 MCP_CAPTURE_SPOOL=/private/bench.db python checks/load.py --calls 12000 --clients 64 --rate 3000 --batch 250
```

The four-replica TCP test initially exposed a PostgreSQL lock upgrade deadlock between a new replica and a live writer. Staging table creation now runs at connection setup with schema changes serialized against active writes. The benchmark also waits for both the upstream and proxy and gives each replica its own outbox. Two post-fix runs each persisted 12,000 of 12,000 calls without write errors or drops. Aggregate rates were 1,324 and 1,233 calls/s. Each replica had 12 clients, its own tenant and a local synthetic JSON-RPC responder, with one shared PostgreSQL instance. This test checks the HTTP path and persistence. It excludes intent inference and customer systems.

```sh
BENCH_REPLICAS=4 BENCH_CLIENTS=12 MCP_CAPTURE_WRITERS=2 MCP_CAPTURE_SPOOL=/private/http-bench.db python checks/http_load.py
```
