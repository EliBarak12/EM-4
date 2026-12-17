"""Same synthetic questions, broad versus selective calls on the archived SQLite MCP server."""

import asyncio
import hashlib
import sqlite3
import sys
import tempfile
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from mcp_capture.config import Config
from mcp_capture.middleware import capture

QUESTIONS = [
    [
        ("Who owns incident 73?", "owner", "id=73"),
        ("What is its severity?", "severity", "id=73"),
        ("What about the severity of incident 82?", "severity", "id=82"),
    ],
    [
        ("How many incidents are still open?", "COUNT(*)", "status='open'"),
        (
            "How many of those are critical?",
            "COUNT(*)",
            "status='open' AND severity='critical'",
        ),
        (
            "List the owners of those open critical incidents without duplicates.",
            "DISTINCT owner",
            "status='open' AND severity='critical'",
        ),
    ],
    [
        (
            "What is the average duration in minutes for resolved incidents?",
            "AVG(minutes)",
            "status='resolved'",
        ),
        ("And the longest duration among them?", "MAX(minutes)", "status='resolved'"),
        (
            "What are the IDs of resolved incidents lasting more than an hour?",
            "id",
            "status='resolved' AND minutes>60",
        ),
    ],
]


async def probe(src, output):
    body = src.read_bytes()
    assert (
        hashlib.sha1(b"blob %d\0" % len(body) + body).hexdigest()
        == "44913c817f6456b20db780f7cabba91795637328"
    )
    if output.exists():
        raise FileExistsError(output)
    cfg = Config(tenant="synthetic", sink=f"sqlite:///{output}", level=3)
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "lab.sqlite"
        with sqlite3.connect(path) as db:
            db.executescript("""CREATE TABLE incidents(id INTEGER, owner TEXT, severity TEXT, status TEXT, minutes INTEGER);
            INSERT INTO incidents VALUES
            (73,'Lime','critical','open',34),(82,'Lake','low','open',20),
            (90,'Lime','critical','open',24),(93,'Night','critical','resolved',85),
            (95,'Lake','low','resolved',15),(96,'Sky','low','resolved',70);""")
        cmd = "import asyncio,sqlite_server,sys;asyncio.run(sqlite_server.main(sys.argv[1]))"
        params = StdioServerParameters(
            command=sys.executable,
            args=["-c", cmd, str(path)],
            cwd=temp,
            env={"PYTHONPATH": str(src.parent)},
        )
        async with (
            stdio_client(params) as streams,
            ClientSession(*streams) as session,
            capture(cfg) as host,
        ):
            await session.initialize()
            for variant in ("broad", "selective"):
                for i, chat in enumerate(QUESTIONS):
                    for j, (question, projection, where) in enumerate(chat, 1):
                        turn = host.turn(
                            variant,
                            str(i),
                            j,
                            question,
                            actor="lab",
                            consent=True,
                            simulated=True,
                        )
                        fields = "*" if variant == "broad" else projection
                        query = f"SELECT {fields} FROM incidents WHERE {where}"
                        result = await turn.call(
                            session.call_tool, "read_query", {"query": query}
                        )
                        assert not result.isError
                        turn.finish()


if __name__ == "__main__":
    asyncio.run(probe(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()))
