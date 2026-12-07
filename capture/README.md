# mcp-capture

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
| who | `actor_id` (salted SHA-256 of the bearer token / `--actor`; raw credential never stored), `client_name`, `client_version`, `client_address`, `mcp_session_id`, `trace_id` (from `traceparent` in `_meta`) |
| what | `gen_ai_tool_name` / `gen_ai_prompt_name` / `mcp_resource_uri`, `tool_arguments` (JSONB), `tool_result` (JSONB) |
| size & cost | `request_bytes`, `response_bytes`, `arguments_tokens`, `result_tokens`, `tokenizer` (tiktoken `o200k_base`, else chars/4) |
| result shape | `is_error`, `error_type`, `error_message`, `content_types`, `result_items`, `structured` |
| governance | `capture_level`, `redactions`, `truncated`, `proxy_version`, `tenant`, `server_name`, `server_version` |

Also: `mcp_sessions` (one row per `initialize`: client, protocol, capabilities) and `mcp_tool_catalogs` (each distinct
`tools/list` answer, hashed and deduplicated, so you know exactly which tool descriptions the model saw).

Postgres table is range-partitioned by month on `ts_start` (drop old partitions for retention), indexed by
(tenant, server, actor, ts), (tenant, server, tool, ts) and session.

## Production properties

* **Fail-open, off the hot path.** The message is forwarded before it is parsed; parsing and DB writes happen on a
  bounded in-memory queue. If the DB is down or slow, events are dropped and counted (`/_capture/metrics`), calls keep
  working. Tested: DB unreachable → tool calls still succeed.
* **Overhead.** Measured on the real filesystem server over stdio, 300 calls: p50 0.93 ms direct vs 0.94 ms captured,
  p95 1.50 vs 1.36 ms (noise).
* **Privacy levels** (`MCP_CAPTURE_LEVEL`): 0 metadata only, 1 arguments with redaction (default), 2 full arguments,
  3 arguments + results (truncated at `MCP_CAPTURE_MAX_PAYLOAD`). Arguments and results are opt-in in the OTel spec
  because they are sensitive; redaction masks secret-named keys and replaces e-mails, card numbers, phones and bearer
  tokens with stable pseudonyms (`[EMAIL:3fa9…]`), so the same value still links across calls.
* **Sampling** per actor (whole sessions kept or dropped together), `MCP_CAPTURE_SAMPLE`.
* **Batches**: protocol batches, notifications, cancelled/unanswered requests (pruned after 10 min), SSE streams.
* Health and Prometheus text metrics at `/_capture/health`, `/_capture/metrics` (HTTP mode).

## Tests

`pytest tests` runs the official MCP Python client against the real `@modelcontextprotocol/server-filesystem` (stdio)
and an HTTP server through the proxy, checks the rows, redaction, error capture, and fail-open behaviour.
