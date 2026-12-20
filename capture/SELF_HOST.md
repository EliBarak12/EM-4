# Run EM-4 on your infrastructure

EM-4 records completed MCP exchanges, groups tool activity, then writes separate intent decisions. You can run the capture layer without an LLM. A missing plan source produces unknown intent. The [measurement report](checks/RESULTS.md) distinguishes live integrations, model replays and synthetic throughput tests.

## Install

Use Node 24 and uv with Python 3.12. From this branch, run the following in the capture directory.

```sh
./pack.sh
npx --yes --package=./launcher/em4-capture-local-0.2.0.tgz em4 init-db
npx --yes --package=./launcher/em4-capture-local-0.2.0.tgz em4 dashboard --port 9400
```

The tarball is local and private. It bundles the built UI and Python wheel, and invokes uvx to resolve Python dependencies on first use. No public npm release is required. For a Python-only runtime after building, install the wheel with the postgres extra or install the source with the commands below.

```sh
(cd dashboard && npm ci && npm run build)
python -m pip install '.[postgres]'
mcp-capture init-db
```

All processes must use the same sink. Default storage is SQLite relative to the working directory. For a local smoke test, run the next commands from the same directory. The live probe makes five public read calls about public documentation with synthetic inputs. The worker processes an idle stream or one with sufficiently old pending calls.

```sh
export MCP_CAPTURE_SINK="sqlite:///$PWD/test.db"
python checks/live.py
sleep 2
mcp-capture worker --tenant studio --plans checks/plans.json --turn-gap 1 --once
mcp-capture dashboard --tenant studio --port 9400
```

Open http://127.0.0.1:9400 and enter the random token printed on local startup. For a stable credential set MCP_CAPTURE_UI_TOKEN to a high-entropy secret of at least 32 characters. Keep tokens out of command histories and logs. The SPA keeps the token in session storage until disconnect or tab close. It reads up to 2,000 recent turns from one server-side tenant scope. It displays inferred goals, model hypotheses when available, supporting calls, unclassified activity and retry counts. Category filters reflect observed operation names using [deterministic rules](mcp_capture/categories.py). These are product conventions that can be adapted to a server's naming scheme.

## Compose

```sh
python setup-env.py https://mcp.deepwiki.com/mcp
docker compose up --build -d
```

The generator creates a private .env once. Use MCP_CAPTURE_UI_TOKEN for the dashboard at http://127.0.0.1:9400 and MCP_CAPTURE_PROXY_TOKEN for the gateway at http://127.0.0.1:9000/mcp. PostgreSQL is internal. The gateway targets one configured upstream. Deploy one per upstream and assign a consistent MCP_CAPTURE_SERVER for each. The supplied worker reads checks/workflows.json. Replace this with plans for your own server names. Without plans for an upstream the dashboard still shows operations and abstentions. A stateless upstream behind a shared static token needs per-user instrumentation to recover multi-call context.

## Capture options

For a trusted internal client, run each command in a separate terminal with the same database configuration. Use a protected environment file or secrets manager for MCP_CAPTURE_SINK, a random shared MCP_CAPTURE_SALT, and distinct API tokens. Set MCP_CAPTURE_ENV=production to require a stable salt and explicit sink. An unset development salt rotates on process startup. Changing it breaks linkage across restarts.

```sh
mcp-capture http --upstream https://learn.microsoft.com/api/mcp --server-name "Microsoft Learn" --port 9000
mcp-capture worker --plans checks/plans.json
mcp-capture dashboard --port 9400
```

Point the client's Streamable HTTP URL at http://127.0.0.1:9000/mcp and its Authorization header at Bearer followed by the proxy token. Incoming credentials, cookies and dashboard auth headers are stripped. For a service account only, set MCP_CAPTURE_UPSTREAM_TOKEN on the gateway for a separate HTTPS bearer credential. All clients with gateway access can use that service account. Use an identity-aware host for per-user permissions. Never forward an unvalidated user token. A gateway without its own token is intended only for trusted loopback development against public servers. Non-loopback CLI binds require a token. HTTP Origin defaults to deny when present. MCP_CAPTURE_ORIGINS admits exact comma-separated origins. Run TLS at a trusted ingress for remote access. Set MCP_CAPTURE_UI_ORIGINS for the exact external dashboard origin and preserve its Host header.

For stdio, configure your MCP client to launch the wrapper. It starts one child and relays its protocol without logging to stdout.

```sh
mcp-capture stdio --sink "$MCP_CAPTURE_SINK" --server-name Filesystem -- npx -y @modelcontextprotocol/server-filesystem@2.4.3 /path/to/test-folder
```

For a Python host, share a capture context across the application's lifetime. Pass the authenticated actor and session from trusted host state. Each call wraps an async dispatcher accepting a tool name and an argument object.

```python
from mcp_capture.config import Config
from mcp_capture.middleware import capture

async def handle_batch(dispatch, requests):
    async with capture(Config()) as observer:
        for req in requests:
            yield await observer.call(dispatch, req.server, req.name, req.args,
                                      session=req.session, actor=req.user_id)
```

At levels 0–2 the dispatcher records status without copying provider responses. At **level 3**, call hooks now capture MCP content and structuredContent. Review retention and access before upgrading. Manual record hooks accept observed_result as an optional keyword. Synthetic IDs and sizes do not measure wire traffic. See [conversation reconstruction](CONVERSATIONS.md#conversation-reconstruction). For a host that owns invocation timing, use Dispatcher.record with observed Unix timestamps. This cannot intercept other processes automatically.

## Analysis

Choose one worker policy for each stream. By default a pending call is eligible after 30 seconds even during continuous traffic. The worker estimates a separate per-client turn gap. Local plans can also compare typed final-call arguments. For provider-generated plans install the insight extra, configure the provider key or CLI and run only for approved data.

```sh
mcp-capture worker --tenant demo --server-name Docs --propose --model "$MCP_INSIGHT_MODEL" --concurrency 4
```

With this option the model can receive catalog descriptions, captured arguments and any captured results. Model claims are untrusted. Avoid running a general worker alongside a differently configured worker on the same scope. Older events from before this release can be processed with the historical batch analyzer. Avoid overlapping batch and streaming analyses.

## Operational limits

- Default capture uses a bounded memory buffer. For replay after process crashes, configure MCP_CAPTURE_SPOOL on a persistent private volume for each gateway. A crash before flush, sustained overload or retry exhaustion can lose telemetry. Monitor /_capture/metrics and /_capture/health for drops and write errors. Liveness does not prove persistence.
- Database transactions insert events, pending IDs and a stream queue atomically. PostgreSQL workers lease distinct streams with SKIP LOCKED, process up to 256 calls at a time and atomically commit decisions and acknowledgements. Expired leases can cause repeated inference. The worker carries context across pages. See [limits and deployment settings](FIELD_FIXES.md).
- Independent HTTP replicas need sticky routing for stateful sessions. Set the same salt and server identity across replicas. The gateway hashes session IDs. Anonymous calls without stable identity remain isolated. The actor hint is only for dedicated single-user sources.
- Writers pre-create the current month and two future months on startup and refresh during writes. The default partition accepts unplanned dates. Do not drop a partition with outstanding jobs. Plan a separate retention policy for intents, sessions and catalogs.
- Redaction is best effort. Free text, identifiers, model output and tool schemas can contain sensitive information. Use level 0 for metadata-only deployments and keep the database and dashboard private. This is a single-operator dashboard with shared secrets. Multi-user SSO, OAuth discovery, authorization code exchange and delegated refresh are outside this release.

## Implementation references

The [Inspector source at e2a07b2](https://github.com/modelcontextprotocol/inspector/tree/e2a07b2019bc885bc5a36b4a13eb3b37a0d87b0a) was reviewed for its npm launcher, [host and token conventions](https://github.com/modelcontextprotocol/inspector/blob/e2a07b2019bc885bc5a36b4a13eb3b37a0d87b0a/docs/environment-variables.md) and [browser bootstrap](https://github.com/modelcontextprotocol/inspector/blob/e2a07b2019bc885bc5a36b4a13eb3b37a0d87b0a/clients/web/server/inject-auth-token.ts). EM-4 uses the x-mcp-remote-auth bearer header with a manual dashboard login and keeps the token out of served HTML. Its gateway is separate. See the MCP [transports](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports), [authorization](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization) and [security guidance](https://modelcontextprotocol.io/specification/2025-11-25/basic/security_best_practices). The UI uses the [shadcn/ui registry](https://ui.shadcn.com/docs/installation/vite), New York v4 Button, Badge, Dialog, Input and Table with local EM-4 tokens, typography, chart and layouts. The component license is included.
