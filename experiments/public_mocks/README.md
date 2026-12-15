# Two public mock MCP servers behind EM-4

Local smoke test only. No provider credentials, external workspaces, message sends or LLM required. Package installation uses the network. The lab runs these public projects locally.

- [Backlot](https://github.com/brekkylab/backlot), PyPI 0.1.2. isolated.py starts its bundled data on a fresh loopback port with telemetry disabled. Its generated MCP interface for Slack, Linear and Notion is distinct from the hosted vendor catalogs.
- [SMB Sandbox](https://github.com/teamshift-io/smb-sandbox), npm @teamshift/sandbox-mcp 0.1.0. The demo selects five toolsets with home-services seed 42. It starts a fictional business, including customers, jobs and invoices.

From experiments/public_mocks on Linux with Python 3.12, Node 24 and uv installed, keep the sibling project capture directory in place. The client and Backlot require separate Python environments for MCP SDK versions 1 and 2.

```sh
uv venv --python 3.12 client
uv pip install --python client/bin/python mcp==1.29.0 'httpx>=0.27' 'starlette>=0.37' 'uvicorn>=0.30'
uv venv --python 3.12 env
uv pip install --python env/bin/python -r backlot.lock
npm ci --ignore-scripts --no-audit --no-fund
client/bin/python demo.py
```

Expected 52 tools on Backlot (21 Slack, 19 Linear, 12 Notion) and 40 on SMB Sandbox. The script verifies that 6 and 5 read-only calls respectively reached SQLite, in order with their arguments, no protocol errors or truncation, and nonempty results. It writes captured catalogs and traces in output/. Generated IDs can vary. The sample directory in the download contains a real run on synthetic data.

Known issue: EM-4 redaction can replace numeric timestamps in the embedded JSON text of slack_conversations_list with unquoted PHONE or CARD placeholders. The runner reports that problem and checks structuredContent where available. Captured payloads are left intact. No production changes or intent score are part of this test.
