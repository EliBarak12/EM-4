"""Read-only, public MCP probes through the actual EM-4 ASGI proxy. No user data."""

import asyncio
import json
import os

import httpx

from mcp_capture.config import Config
from mcp_capture.http_proxy import SSEParser, build_app

SERVERS = {
    "DeepWiki": (
        "https://mcp.deepwiki.com/mcp",
        [
            ("read_wiki_structure", {"repoName": "modelcontextprotocol/inspector"}),
            ("read_wiki_contents", {"repoName": "modelcontextprotocol/inspector"}),
        ],
    ),
    "Microsoft Learn": (
        "https://learn.microsoft.com/api/mcp",
        [
            ("microsoft_docs_search", {"query": "Azure Container Apps health probes"}),
            (
                "microsoft_docs_fetch",
                {"url": "https://learn.microsoft.com/en-us/azure/container-apps/health-probes"},
            ),
        ],
    ),
    "Cloudflare": (
        "https://docs.mcp.cloudflare.com/mcp",
        [
            ("search_cloudflare_documentation", {"query": "Workers observability logs"}),
        ],
    ),
}


async def probe(name, url, ops):
    cfg = Config(level=1, tenant="studio", server_name=name, actor_hint="public-probe")
    app = build_app(url, cfg)
    headers = {
        "accept": "application/json, text/event-stream",
        "authorization": "Bearer " + os.environ["MCP_CAPTURE_PROXY_TOKEN"],
    }
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://localhost", headers=headers
        ) as client,
    ):

        async def send(method, params, i=None):
            packet = {"jsonrpc": "2.0", "method": method, "params": params}
            if i is not None:
                packet["id"] = i
            r = await client.post("/mcp", json=packet)
            r.raise_for_status()
            if "mcp-session-id" in r.headers:
                client.headers["mcp-session-id"] = r.headers["mcp-session-id"]
            if i is None:
                return
            if "event-stream" in r.headers.get("content-type", ""):
                msg = next(m for m in map(json.loads, SSEParser().feed(r.content)) if m.get("id") == i)
            else:
                msg = r.json()
            assert msg["id"] == i and "result" in msg, str(msg.get("error"))[:150]
            return msg["result"]

        info = await send(
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "em4-test", "version": "0.2"},
            },
            1,
        )
        print(name, info["serverInfo"])
        client.headers["mcp-protocol-version"] = info["protocolVersion"]
        await send("notifications/initialized", {})
        catalog = (await send("tools/list", {}, 2))["tools"]
        names = [t["name"] for t in catalog]
        print(name, names)
        for i, (tool, args) in enumerate(ops, 3):
            assert tool in names, tool
            res = await send("tools/call", {"name": tool, "arguments": args}, i)
            print(name, tool, len(str(res)), "error", bool(res.get("isError")))
            assert res.get("content") and not res.get("isError"), str(res)[:180]


async def main():
    import secrets

    assert not os.getenv("MCP_CAPTURE_UPSTREAM_TOKEN")
    os.environ["MCP_CAPTURE_PROXY_TOKEN"] = secrets.token_hex(32)
    results = await asyncio.gather(*(probe(name, *s) for name, s in SERVERS.items()), return_exceptions=True)
    for name, result in zip(SERVERS, results):
        if result:
            print(name, repr(result))
    assert not any(results)


if __name__ == "__main__":
    asyncio.run(main())
