"""Scoped read models. Rollups use stored features, never host questions or replies."""

from contextlib import closing


def ddl(pg):
    day = "CAST(ts_start AT TIME ZONE 'UTC' AS DATE)" if pg else "substr(ts_start,1,10)"
    gap = (
        "EXTRACT(epoch FROM (ts_start-prior_end))*1000"
        if pg
        else "round((julianday(ts_start)-julianday(prior_end))*86400000)"
    )
    buckets = (
        "CROSS JOIN LATERAL jsonb_each_text(e.arg_buckets) b" if pg else "JOIN json_each(e.arg_buckets) b"
    )
    return f"""
    CREATE INDEX IF NOT EXISTS mcp_events_user_ts ON mcp_events(tenant,server_name,user_id,ts_start);
    CREATE VIEW IF NOT EXISTS mcp_identity_daily AS
    SELECT tenant,server_name,{day} AS day,count(*) AS calls,count(DISTINCT user_id) AS known_users,
        count(user_id) AS attributed_calls,count(*)-count(user_id) AS unattributed_calls
    FROM mcp_events WHERE mcp_method_name='tools/call' GROUP BY tenant,server_name,{day};
    CREATE INDEX IF NOT EXISTS mcp_events_prior_args ON mcp_events(tenant,server_name,actor_id,args_hash,ts_start);
    CREATE INDEX IF NOT EXISTS mcp_events_client_ts ON mcp_events(tenant,server_name,client_name,ts_start);
    CREATE INDEX IF NOT EXISTS mcp_events_stream_ts ON mcp_events(tenant,server_name,capture_stream,ts_start);
    CREATE INDEX IF NOT EXISTS mcp_events_signature_ts ON mcp_events(tenant,server_name,call_signature,ts_start);
    CREATE VIEW IF NOT EXISTS mcp_actor_calls AS
    WITH ranked AS (
        SELECT tenant,server_name,actor_id,args_hash,gen_ai_tool_name,call_signature,ts_start,result_status,
        row_number() OVER (PARTITION BY tenant,server_name,actor_id,args_hash ORDER BY ts_start DESC,event_id DESC) AS recency
        FROM mcp_events WHERE args_hash IS NOT NULL AND actor_id IS NOT NULL)
    SELECT tenant,server_name,actor_id,args_hash,gen_ai_tool_name AS tool,call_signature,
        min(ts_start) AS first_seen,max(ts_start) AS last_seen,count(*) AS calls,
        max(CASE WHEN recency=1 THEN result_status END) AS last_status
        FROM ranked GROUP BY tenant,server_name,actor_id,args_hash,gen_ai_tool_name,call_signature;
    CREATE VIEW IF NOT EXISTS mcp_signature_daily AS
    WITH ranked AS (
        SELECT tenant,server_name,call_signature,actor_id,result_status,duration_ms,{day} AS day,
            cume_dist() OVER (PARTITION BY tenant,server_name,call_signature,{day} ORDER BY duration_ms) AS pct
        FROM mcp_events WHERE call_signature IS NOT NULL)
    SELECT tenant,server_name,day,call_signature,count(*) AS calls,count(DISTINCT actor_id) AS actors,
        sum(CASE WHEN result_status='error' THEN 1 ELSE 0 END) AS errors,
        avg(CASE WHEN result_status='no_data' THEN 1.0 ELSE 0.0 END) AS empty_rate,
        min(CASE WHEN pct>=0.50 THEN duration_ms END) AS p50_ms,
        min(CASE WHEN pct>=0.95 THEN duration_ms END) AS p95_ms
        FROM ranked GROUP BY tenant,server_name,day,call_signature;
    CREATE VIEW IF NOT EXISTS mcp_arg_values AS
    SELECT e.tenant,e.server_name,e.gen_ai_tool_name AS tool,b.key AS argument,b.value AS bucket,
        count(*) AS calls,count(DISTINCT e.actor_id) AS actors
        FROM mcp_events e {buckets} GROUP BY e.tenant,e.server_name,e.gen_ai_tool_name,b.key,b.value;
    CREATE VIEW IF NOT EXISTS mcp_sequence AS
    WITH ordered AS (
        SELECT tenant,server_name,event_id,actor_id,capture_stream,ts_start,gen_ai_tool_name AS tool,
            row_number() OVER w AS seq_in_actor,lag(gen_ai_tool_name) OVER w AS prior_tool,
            max(ts_end) OVER (w ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING) AS prior_end
        FROM mcp_events WHERE mcp_method_name='tools/call' AND actor_id IS NOT NULL
        WINDOW w AS (PARTITION BY tenant,server_name,actor_id,client_name ORDER BY ts_start,event_id))
    SELECT *,CASE WHEN ts_start<prior_end THEN 0 ELSE {gap} END AS gap_prev_ms FROM ordered;
    CREATE VIEW IF NOT EXISTS mcp_transitions AS
    WITH ranked AS (SELECT tenant,server_name,prior_tool,tool,gap_prev_ms,
        cume_dist() OVER (PARTITION BY tenant,server_name,prior_tool,tool ORDER BY gap_prev_ms) AS pct
        FROM mcp_sequence WHERE gap_prev_ms<1800000)
    SELECT tenant,server_name,prior_tool AS from_tool,tool AS to_tool,count(*) AS calls,
        min(CASE WHEN pct>=0.5 THEN gap_prev_ms END) AS median_gap_ms
        FROM ranked GROUP BY tenant,server_name,prior_tool,tool;
    """


def serve(cfg):
    from .insight import Store

    if not cfg.server_name or not cfg.tenant:
        raise ValueError("Select one tenant and server")
    try:
        from mcp.server.mcpserver import MCPServer
    except ImportError:
        from mcp.server.fastmcp import FastMCP as MCPServer
    app = MCPServer("EM-4 observations")

    def read(sql, *args):
        with closing(Store(cfg.sink, read_only=True).db) as db:
            if cfg.sink.startswith("postgres"):
                db.execute("SET default_transaction_read_only=on")
                sql = sql.replace("?", "%s")
            cur = db.execute(sql, (cfg.tenant, cfg.server_name, *args))
            return [dict(zip([col[0] for col in cur.description], row)) for row in cur.fetchall()]

    @app.tool()
    def list_signatures() -> list[dict]:
        """Most recent daily call signatures, without argument values."""
        return read(
            "SELECT * FROM mcp_signature_daily WHERE tenant=? AND server_name=? ORDER BY day DESC,calls DESC LIMIT 100"
        )

    @app.tool()
    def get_actor_calls(actor_id: str) -> list[dict]:
        """Unique calls per technical actor. Use a known user_id from list_turns for per-user analysis."""
        return read(
            "SELECT * FROM mcp_actor_calls WHERE tenant=? AND server_name=? AND actor_id=? ORDER BY last_seen DESC LIMIT 100",
            actor_id,
        )

    @app.tool()
    def list_transitions() -> list[dict]:
        """Most frequent tool transitions within actor/client streams."""
        return read(
            "SELECT * FROM mcp_transitions WHERE tenant=? AND server_name=? ORDER BY calls DESC LIMIT 100"
        )

    @app.tool()
    def list_turns() -> list[dict]:
        """User ID is null without trusted user evidence. Actor IDs may be shared."""
        return read(
            "SELECT turn_key,user_id,actor_id,category,grouping_status,ts_start,n_calls FROM mcp_intents WHERE tenant=? AND server_name=? ORDER BY ts_start DESC LIMIT 100"
        )

    @app.tool()
    def get_turn_context(turn_key: str) -> dict:
        """Prior route support and current argument paths, without any values or digests."""
        from .parameters import context, FOCUS

        store = Store(cfg.sink, read_only=True)
        with closing(store.db):
            data = context(store, (cfg.tenant, cfg.server_name, turn_key))
            if data:
                data["hints"] = data["hints"][:FOCUS]
            return data

    @app.tool()
    def get_turn(turn_key: str) -> list[dict]:
        """Call signatures and observed outcomes for a single turn."""
        return read(
            """SELECT e.user_id,e.identity_source,e.identity_trust,e.call_signature,e.result_status,e.result_items,e.duration_ms,e.domain,e.read_only
        FROM mcp_turn_events t JOIN mcp_events e ON t.event_id=CAST(e.event_id AS TEXT) AND e.tenant=t.tenant AND e.server_name=t.server_name
        WHERE t.tenant=? AND t.server_name=? AND t.turn_key=? ORDER BY e.ts_start LIMIT 128""",
            turn_key,
        )

    return app
