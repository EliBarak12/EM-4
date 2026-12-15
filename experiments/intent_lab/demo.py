"""Run the launch example through a real stdio MCP connection in a temporary test directory.

Requires the MCP Python SDK. The server is a deterministic fixture. No actual Git writes.
"""
import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CAPTURE = HERE.parents[1] / "capture"
sys.path.insert(0, str(CAPTURE))


def server():
    from mcp.server.fastmcp import FastMCP
    app = FastMCP("demo")

    @app.tool()
    def git_status() -> dict:
        return {"modified": ["demo.py"]}

    @app.tool()
    def git_diff_unstaged(path: str) -> dict:
        return {"path": path, "change": "+# Example"}

    @app.tool()
    def git_add(path: str) -> dict:
        return {"staged": path}

    @app.tool()
    def git_commit(message: str) -> dict:
        return {"commit": "demo123", "message": message}

    app.run(transport="stdio")


async def demo():
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client
    from mcp_capture.recognition import reports

    profiles = json.loads((HERE / "plans.json").read_text(encoding="utf8"))
    with tempfile.TemporaryDirectory() as temp:
        sink = "sqlite:///" + str(Path(temp) / "demo.db")
        params = StdioServerParameters(
            command=sys.executable, cwd=str(CAPTURE), env={**os.environ, "PYTHONPATH": str(CAPTURE)},
            args=["-m", "mcp_capture", "stdio", "--sink", sink, "--server-name", "git",
                  "--actor", "demo", "--level", "3", "--", sys.executable, str(Path(__file__).resolve()), "--fixture"])
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as client:
                await client.initialize()
                await client.list_tools()
                for tool, args in [("git_status", {}), ("git_diff_unstaged", {"path": "demo.py"}),
                                   ("git_add", {"path": "demo.py"}), ("git_commit", {"message": "Example"})]:
                    result = await client.call_tool(tool, args)
                    if result.isError:
                        raise RuntimeError(tool + " failed")
        rows = [r async for r in reports(sink, profiles=profiles)]
        assert len(rows) == 1, "expected one turn"
        row = rows[0]
        assert len(row["history"]) == 4 and row["history"][1]["leading_goal"] is None
        assert row["likely_goal"] == "Commit changes" and row["task_completion"] == "unknown"
        for obs, step in zip(row["observed"], row["history"]):
            print(f"{obs['tool']:<20} {step['weights']}  {step['leading_goal'] or 'ambiguous'}")
        print("Task completion:", row["task_completion"], " | user authorization:", row["user_authorization"])


if __name__ == "__main__":
    if sys.argv[1:] == ["--fixture"]:
        server()
    else:
        asyncio.run(demo())
