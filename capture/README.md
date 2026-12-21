# mcp-capture
[User identity and turn linkage](IDENTITY.md) · [Paired quality results](checks/IDENTITY_RESULTS.md)

[Field fixes, storage upgrade and evaluation](FIELD_FIXES.md) · [Parameter ranking and follow-up results](checks/PARAMETER_RESULTS.md)

[Conversation explorer and host integration](CONVERSATIONS.md)

[Self-host the dashboard and intent worker](SELF_HOST.md) · [Live checks and load results](checks/RESULTS.md)

Passive capture of every MCP request/response into a database, with no change to the MCP server or client and no extra
tool, field, or feedback prompt. You put it in front of the server (HTTP) or wrap the server command (stdio).

```
            stdio:  client ──► mcp-capture stdio -- <server cmd> ──► server process
            http :  client ──► mcp-capture http --upstream URL   ──► server
                                     │  (forward first, then tap a copy)
                                     ▼
                     bounded queue ─► batch writer ─► Postgres | SQLite | JSONL
```

```bash
(cd dashboard && npm ci && npm run build)
pip install -e '.[postgres,tokens]'
mcp-capture init-db --sink postgresql://user:pw@host/db
# HTTP (Streamable HTTP + SSE)
mcp-capture http --upstream http://localhost:8000 --port 9000 --sink postgresql://... --server-name github
# stdio, e.g. inside an MCP client config
mcp-capture stdio --sink postgresql://... --server-name filesystem --actor alice -- npx -y @modelcontextprotocol/server-filesystem /data
```

## What is stored (per JSON-RPC request/response pair, one row in `mcp_events`)

Field names follow the OpenTelemetry GenAI **MCP semantic conventions** (`mcp.method.name`, `gen_ai.tool.name`,
`jsonrpc.request.id`, `mcp.session.id`, `mcp.protocol.version`, `network.transport`, `error.type`, `rpc.status_code`, ...;
dots become underscores), so the rows can be exported as OTel spans/metrics without remapping. On top of the semconv:

| group | columns |
|---|---|
| timing | `ts_start`, `ts_end`, `duration_ms` (request seen → response seen, measured at the proxy) |
| who | `actor_id` (salted SHA-256 of a configured header, host identity or process hint; raw credential never stored), `client_name`, `client_version`, `client_address`, `mcp_session_id`, `trace_id` (from `traceparent` in `_meta`) |
| what | `gen_ai_tool_name` / `gen_ai_prompt_name` / `mcp_resource_uri`, `tool_arguments` (JSONB), `tool_result` (JSONB) |
| size & cost | `request_bytes`, `response_bytes`, `arguments_tokens`, `result_tokens`, `tokenizer` (tiktoken `o200k_base`, else chars/4) |
| result shape | `is_error`, `error_type`, `error_message`, `content_types`, `result_items`, `structured` |
| governance | `capture_level`, `redactions`, `truncated`, `proxy_version`, `tenant`, `server_name`, `server_version` |

Also: `mcp_sessions` (session metadata from `initialize`, `server/discover` or request client info: client, protocol, capabilities) and `mcp_tool_catalogs` (each distinct
`tools/list` answer, hashed and deduplicated, so you know exactly which tool descriptions the model saw).

Postgres is range-partitioned with a default partition and rolling monthly partitions on `ts_start` (drop old partitions for retention), indexed by
(tenant, server, actor, ts), (tenant, server, tool, ts) and session.

## Production properties

* **Fail-open, off the hot path.** The tap parses messages in process. Optional WAL mode waits for a local disk commit. By default, database writes run behind a bounded in-memory queue. If the DB is down or slow, events are dropped and counted (`/_capture/metrics`), calls keep
  working. Tested: DB unreachable → tool calls still succeed.
* **Overhead.** Measured on the real filesystem server over stdio, 300 calls: p50 0.93 ms direct vs 0.94 ms captured,
  p95 1.50 vs 1.36 ms (noise).
* **Privacy levels** (`MCP_CAPTURE_LEVEL`): 0 metadata only, 1 arguments with redaction (default), 2 redacted arguments for compatibility,
  3 redacted arguments + redacted results (truncated at `MCP_CAPTURE_MAX_PAYLOAD`). Arguments and results are opt-in in the OTel spec
  because they are sensitive; redaction masks secret-named keys and replaces e-mails, card numbers, phones and bearer
  tokens with stable pseudonyms (`[EMAIL:3fa9…]`), so the same value still links across calls.
* **Sampling** per actor (whole sessions kept or dropped together), `MCP_CAPTURE_SAMPLE`.
* **Batches**: protocol batches, notifications, cancelled/unanswered requests (pruned after 10 min), SSE streams.
* Health and Prometheus text metrics at `/_capture/health`, `/_capture/metrics` (HTTP mode).

## Intent pipeline: `analyze`

A batch job over what the proxy stored. No tool gets an extra field and the user is never asked anything.

```
python -m mcp_capture analyze --sink postgresql://... [--tenant t] [--server-name s] [--since 2026-12-01]
python -m mcp_capture analyze --sink ... --dry-run          # only segment and count turns, no LLM
```

1. **Streams.** It orders calls by time within each tenant, server and capture stream. See [linkage](FIELD_FIXES.md) for identity and session rules.
2. **Turns.** It cuts a stream wherever the idle time before a call is long. The threshold comes from a 2-Gaussian mixture on log(gap), fitted after dropping parallel bursts under 0.5 s, and it is never below 30 s (`--turn-gap` or `MCP_INSIGHT_MIN_TURN_GAP`). A gap over 30 min always starts a new session.
3. **Intent.** For new turns, `intent_v2` compares two to five candidate workflows. It withholds the goal when timing rules disagree, the grouping looks uncertain, or the evidence fails the [decision policy](mcp_capture/decision.py). Authorized calls to the model can include tool arguments and at level 3, results. The provider uses `ANTHROPIC_API_KEY` with the SDK (`pip install .[insight]`) when set, or the local `claude` CLI. Configure the model with `MCP_INSIGHT_MODEL`.
4. **Store.** Each turn gets a row in `mcp_intents` keyed by the hash of its event IDs. When `intent_status` is `unknown`, display “We don’t know” with the explanation in `evidence` and leave `intent` null. A `likely` result includes 1-based `supporting_calls`. Both statuses leave `outcome` unknown and `p_success` null. Treat `possible_requirements` and `candidates` as hypotheses. Invalid model proposals count as failures and remain retryable.

**Compatibility.** New nullable columns are added on startup. Previously saved I6 turns keep their existing predictions and null status. A rerun skips every saved key including legacy keys. Filter for `formula = 'intent_v2'` to evaluate new decisions. The original I6 prompt remains available to the historical experiments. The new approach has no demonstrated accuracy advantage. See the [pilot](../experiments/intent_lab/pilot.md).

**Why a 30 s floor.** The 3 s mixture threshold in `experiments/forensics` was learned from a simulated user who replied 5–11 s after each answer. On 190 real agent sessions with one request each, 3 s made 415 turns and 30 s made 202, because agents sometimes think for 30 s or more between calls. We have no measured data for real human reply times. The 30 s floor is a reasoned default, not a validated one.

**What it can't do.** Output format, reasons, and anything the assistant decided without calling a tool never reach the server. At the default capture level 1 the arguments are redacted and results are not stored. Use level 3 only for approved test data. Level 2 now has the same redaction policy as level 1.

## Tests

`pytest tests` runs the official MCP Python client against the real `@modelcontextprotocol/server-filesystem` (stdio)
and an HTTP server through the proxy, checks the rows, redaction, error capture, and fail-open behaviour.

## Experimental read-only analysis

The separate `explain` command exports JSON Lines without writing to the capture database. It segments tool calls using an adaptive timing estimate. Both commands use the same decision policy. The batch command additionally checks agreement with its own gap-based grouping. From the repository root, with the package installed, run any one of the following commands.

```sh
# Local observations, boundary scores, and possible result-to-argument links
mcp-capture explain --sink sqlite:///mcp_capture.db --tenant demo --server-name git

# Local comparison against a fixed list of hypotheses
mcp-capture explain --sink sqlite:///mcp_capture.db --tenant demo --server-name git --plans experiments/intent_lab/plans.json

# Optional model-generated hypotheses. Sends the stored view to the configured model.
mcp-capture explain --sink sqlite:///mcp_capture.db --tenant demo --server-name git --propose
```

Only use `--propose` on data authorized for that provider. It uses the same model configuration as I6 and explicitly requires both scope flags. The captured payload may include full arguments and sensitive content. This command cannot retroactively redact data by changing the capture level. Treat all generated text, field names, paths, and reports as sensitive and untrusted. Never use them as authorization to act.

A null `likely_goal` indicates an abstention or a missing plan source. Check `reason_code`, `reason`, `source`, the observations, competing plans, and grouping uncertainty. For the exact interpretation and reproducible checks, see [the lab](../experiments/intent_lab/README.md).
