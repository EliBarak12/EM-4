"""Storage schema. Column names map 1:1 to OpenTelemetry GenAI/MCP semantic-convention attributes where one exists
(dots -> underscores); the rest are our extensions, prefixed in the OTel export as `mcp_capture.*`.

Postgres (production): monthly range partitions on ts_start, JSONB payloads, indexes for the intent pipeline's access
paths (by actor over time, by tool over time, by session).  SQLite (dev / lab): same columns, JSON as TEXT.
"""

EVENT_COLUMNS = [
    # identity / routing
    ("event_id", "UUID PRIMARY KEY", "TEXT PRIMARY KEY"),
    ("tenant", "TEXT NOT NULL", "TEXT NOT NULL"),
    ("server_name", "TEXT", "TEXT"),                       # our ext: which MCP server (from serverInfo or config)
    ("server_version", "TEXT", "TEXT"),
    ("ts_start", "TIMESTAMPTZ NOT NULL", "TEXT NOT NULL"),
    ("ts_end", "TIMESTAMPTZ", "TEXT"),
    ("duration_ms", "DOUBLE PRECISION", "REAL"),           # = mcp.server.operation.duration as seen at the proxy (ms)
    ("direction", "TEXT", "TEXT"),                         # client_to_server | server_to_client
    # OTel MCP semconv
    ("mcp_method_name", "TEXT NOT NULL", "TEXT NOT NULL"),  # mcp.method.name
    ("gen_ai_operation_name", "TEXT", "TEXT"),              # gen_ai.operation.name (execute_tool)
    ("gen_ai_tool_name", "TEXT", "TEXT"),                   # gen_ai.tool.name
    ("gen_ai_prompt_name", "TEXT", "TEXT"),                 # gen_ai.prompt.name
    ("mcp_resource_uri", "TEXT", "TEXT"),                   # mcp.resource.uri
    ("jsonrpc_request_id", "TEXT", "TEXT"),                 # jsonrpc.request.id
    ("mcp_session_id", "TEXT", "TEXT"),                     # mcp.session.id
    ("mcp_protocol_version", "TEXT", "TEXT"),               # mcp.protocol.version
    ("network_transport", "TEXT", "TEXT"),                  # network.transport (tcp | pipe)
    ("network_protocol_name", "TEXT", "TEXT"),              # network.protocol.name (http)
    ("client_address", "TEXT", "TEXT"),                     # client.address
    ("error_type", "TEXT", "TEXT"),                         # error.type
    ("rpc_status_code", "TEXT", "TEXT"),                    # rpc.status_code (JSON-RPC error code)
    ("trace_id", "TEXT", "TEXT"),                           # from params._meta.traceparent when the client sends one
    # who
    ("actor_id", "TEXT", "TEXT"),                           # our ext: salted hash of credential (or actor hint)
    ("client_name", "TEXT", "TEXT"),                        # clientInfo.name
    ("client_version", "TEXT", "TEXT"),
    # payload (opt-in per capture level)
    ("tool_arguments", "JSONB", "TEXT"),                    # gen_ai.tool.call.arguments (L1–3 redacted)
    ("tool_result", "JSONB", "TEXT"),                       # gen_ai.tool.call.result (L3 only, truncated)
    ("is_error", "BOOLEAN", "INTEGER"),                     # result.isError or JSON-RPC error
    ("error_message", "TEXT", "TEXT"),
    # size / cost
    ("request_bytes", "INTEGER", "INTEGER"),
    ("response_bytes", "INTEGER", "INTEGER"),
    ("arguments_tokens", "INTEGER", "INTEGER"),             # tokens the model generated for the call (estimate)
    ("result_tokens", "INTEGER", "INTEGER"),                # tokens the result adds to the model context (estimate)
    ("tokenizer", "TEXT", "TEXT"),
    ("content_types", "JSONB", "TEXT"),                     # {"text": 2, "image": 1, ...}
    ("result_items", "INTEGER", "INTEGER"),                 # number of rows/items when the result is a list
    ("structured", "BOOLEAN", "INTEGER"),                   # structuredContent present
    # capture metadata
    ("capture_level", "SMALLINT", "INTEGER"),
    ("redactions", "INTEGER", "INTEGER"),
    ("truncated", "BOOLEAN", "INTEGER"),
    ("proxy_version", "TEXT", "TEXT"),
]

EXTRA_COLUMNS = [(k,"TEXT","TEXT") for k in ("user_id","client_turn_id","identity_source","identity_trust","capture_stream","domain","call_signature","args_hash","result_status")] + [
    ("arg_buckets","JSONB","TEXT"),("read_only","BOOLEAN","INTEGER"),("result_empty","BOOLEAN","INTEGER")]
EVENT_COLUMNS.extend(EXTRA_COLUMNS)

SESSION_COLUMNS = [
    ("session_key", "TEXT PRIMARY KEY", "TEXT PRIMARY KEY"),
    ("tenant", "TEXT", "TEXT"),
    ("server_name", "TEXT", "TEXT"),
    ("mcp_session_id", "TEXT", "TEXT"),
    ("actor_id", "TEXT", "TEXT"),
    ("client_name", "TEXT", "TEXT"),
    ("client_version", "TEXT", "TEXT"),
    ("client_capabilities", "JSONB", "TEXT"),
    ("mcp_protocol_version", "TEXT", "TEXT"),
    ("server_version", "TEXT", "TEXT"),
    ("started_at", "TIMESTAMPTZ", "TEXT"),
]

CATALOG_COLUMNS = [
    ("catalog_hash", "TEXT", "TEXT"),
    ("tenant", "TEXT", "TEXT"),
    ("server_name", "TEXT", "TEXT"),
    ("tools", "JSONB", "TEXT"),
    ("n_tools", "INTEGER", "INTEGER"),
    ("first_seen", "TIMESTAMPTZ", "TEXT"),
]


def _cols(cols, pg: bool) -> str:
    return ",\n  ".join(f"{n} {pg_t if pg else sq_t}" for n, pg_t, sq_t in cols)


def postgres_ddl() -> str:
    ev = _cols(EVENT_COLUMNS, True).replace("event_id UUID PRIMARY KEY", "event_id UUID NOT NULL")
    return f"""
CREATE TABLE IF NOT EXISTS mcp_events (
  {ev},
  PRIMARY KEY (event_id, ts_start)
) PARTITION BY RANGE (ts_start);
CREATE TABLE IF NOT EXISTS mcp_events_default PARTITION OF mcp_events DEFAULT;
CREATE INDEX IF NOT EXISTS mcp_events_actor_ts ON mcp_events (tenant, server_name, actor_id, ts_start);
CREATE INDEX IF NOT EXISTS mcp_events_tool_ts ON mcp_events (tenant, server_name, gen_ai_tool_name, ts_start);
CREATE INDEX IF NOT EXISTS mcp_events_session ON mcp_events (mcp_session_id);
CREATE TABLE IF NOT EXISTS mcp_sessions (
  {_cols(SESSION_COLUMNS, True)}
);
CREATE TABLE IF NOT EXISTS mcp_tool_catalogs (
  {_cols(CATALOG_COLUMNS, True)},
  PRIMARY KEY (tenant, server_name, catalog_hash)
);
"""


def postgres_partition_ddl(year: int, month: int) -> str:
    """Create next month's partition ahead of time (run from a daily job)."""
    nxt = (year + month // 12, month % 12 + 1)
    return (f"CREATE TABLE IF NOT EXISTS mcp_events_{year}_{month:02d} PARTITION OF mcp_events "
            f"FOR VALUES FROM ('{year}-{month:02d}-01') TO ('{nxt[0]}-{nxt[1]:02d}-01');")


def sqlite_ddl() -> str:
    return f"""
CREATE TABLE IF NOT EXISTS mcp_events (
  {_cols(EVENT_COLUMNS, False)}
);
CREATE INDEX IF NOT EXISTS mcp_events_actor_ts ON mcp_events (tenant, server_name, actor_id, ts_start);
CREATE INDEX IF NOT EXISTS mcp_events_tool_ts ON mcp_events (tenant, server_name, gen_ai_tool_name, ts_start);
CREATE TABLE IF NOT EXISTS mcp_sessions (
  {_cols(SESSION_COLUMNS, False)}
);
CREATE TABLE IF NOT EXISTS mcp_tool_catalogs (
  {_cols(CATALOG_COLUMNS, False)},
  PRIMARY KEY (tenant, server_name, catalog_hash)
);
"""


def jobs_ddl(pg: bool) -> str:
    # Keep the queue separate from retained history. Work per stream, not per request.
    return f"""
CREATE TABLE IF NOT EXISTS mcp_work (
  stream TEXT PRIMARY KEY, tenant TEXT NOT NULL, server_name TEXT NOT NULL,
  touched DOUBLE PRECISION NOT NULL, lease_until DOUBLE PRECISION NOT NULL DEFAULT 0,
  owner TEXT, attempts INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS mcp_ready ON mcp_work(tenant,touched);
CREATE TABLE IF NOT EXISTS mcp_pending (
  stream TEXT NOT NULL, event_id {'UUID' if pg else 'TEXT'} NOT NULL,
  ts_start {'TIMESTAMPTZ' if pg else 'TEXT'} NOT NULL,
  PRIMARY KEY(stream,ts_start,event_id)
);
"""


MESSAGE_FIELDS = ["message_key", "tenant", "server_name", "conversation_key", "ordinal",
                  "ts_start", "question", "answer", "operations", "source"]


def dialogue_ddl(pg: bool) -> str:
    return f"""
CREATE TABLE IF NOT EXISTS mcp_messages (
 message_key TEXT PRIMARY KEY, tenant TEXT NOT NULL, server_name TEXT NOT NULL,
 conversation_key TEXT NOT NULL, ordinal INTEGER NOT NULL,
 ts_start {'TIMESTAMPTZ' if pg else 'TEXT'} NOT NULL, question TEXT NOT NULL,
 answer TEXT, operations {'JSONB' if pg else 'TEXT'} NOT NULL, source TEXT NOT NULL,
 UNIQUE(tenant,server_name,conversation_key,ordinal)
);
CREATE INDEX IF NOT EXISTS mcp_messages_time ON mcp_messages(tenant,ts_start DESC);
"""
