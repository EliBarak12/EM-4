"""Create, read and verify a disposable incident report through the official stdio server."""

import asyncio
import os
import sys
import tempfile
from pathlib import Path

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client


async def main():
    with tempfile.TemporaryDirectory() as root:
        folder = Path(root) / "incidents"
        path = folder / "checkout.md"
        body = "# Checkout incident drill\nSynthetic latency dropped from 800 ms to 240 ms."
        server = StdioServerParameters(
            command=sys.executable,
            args=[
                "-m",
                "mcp_capture",
                "stdio",
                "--tenant",
                "studio",
                "--server-name",
                "Filesystem",
                "--",
                "npx",
                "-y",
                "@modelcontextprotocol/server-filesystem@2.4.3",
                root,
            ],
            env=dict(os.environ),
        )
        async with stdio_client(server) as (read, write), ClientSession(read, write) as client:
            await client.initialize()
            catalog = await client.list_tools()
            for name, args in [
                ("create_directory", {"path": str(folder)}),
                ("write_file", {"path": str(path), "content": body}),
                ("read_text_file", {"path": str(path)}),
            ]:
                assert any(t.name == name for t in catalog.tools)
                response = await client.call_tool(name, args)
                assert not response.isError
            assert body in response.content[0].text and path.read_text() == body
            print("Verified", len(catalog.tools), "tools and 3 calls")


if __name__ == "__main__":
    asyncio.run(main())
