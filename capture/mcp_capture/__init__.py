"""mcp-capture: passive, fail-open capture of MCP traffic (tool calls, arguments, results, latency, tokens).

Two deployment modes, same event model:
  * HTTP reverse proxy in front of a Streamable HTTP MCP server (`mcp-capture http ...`)
  * stdio wrapper around a local MCP server process (`mcp-capture stdio -- <command> ...`)

Event fields follow the OpenTelemetry GenAI/MCP semantic conventions (mcp.method.name, gen_ai.tool.name,
mcp.session.id, jsonrpc.request.id, gen_ai.tool.call.arguments / result, error.type, rpc.status_code, ...).
"""

__version__ = "0.1.0"
