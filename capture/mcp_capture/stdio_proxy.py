"""stdio wrapper: `mcp-capture stdio -- npx -y @modelcontextprotocol/server-filesystem /data`

The MCP client launches us instead of the server; we launch the server, relay stdin/stdout byte-for-byte, and tap
each newline-delimited JSON-RPC message after relaying it."""

from __future__ import annotations

import asyncio
import os
import sys
import uuid

from .config import Config
from .identity import pseudonym
from .sink import Sink
from .tap import Conn, Tap

LIMIT = 64 * 1024 * 1024  # max single message


async def _pump(reader: asyncio.StreamReader, write, tap: Tap, conn: Conn, from_client: bool, on_eof):
    while True:
        line = await reader.readline()
        if not line:
            await on_eof()
            return
        await write(line)              # 1) forward first
        if line.strip():
            tap.on_message(line, conn, from_client)  # 2) then observe


async def run(cmd: list[str], cfg: Config) -> int:
    sink = Sink(cfg.sink, cfg.queue_size, cfg.batch_size, cfg.flush_interval_s)
    tap = Tap(cfg, sink)
    conn = Conn(key=str(uuid.uuid4()), transport="pipe")
    conn.identity_source = "hint" if cfg.actor_hint else "process"
    conn.actor_id = tap.actor_from_credential(cfg.actor_hint or os.getenv("USER", "") + ":" + conn.key)

    if os.getenv("MCP_CAPTURE_USER_ID"):
        if not os.getenv("MCP_CAPTURE_SALT") or not cfg.server_name or cfg.actor_hint:
            raise ValueError("Launcher user ID needs a stable salt, named server and no actor hint")
        conn.identity_source = "launcher:user"
        conn.actor_id = pseudonym(cfg, cfg.server_name, "launcher", os.environ["MCP_CAPTURE_USER_ID"])

    await sink.start()
    env = {k: v for k, v in os.environ.items() if not k.startswith("MCP_CAPTURE_")}
    child = await asyncio.create_subprocess_exec(*cmd, env=env, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                                                 stderr=None, limit=LIMIT)
    loop = asyncio.get_running_loop()
    stdin = asyncio.StreamReader(limit=LIMIT)
    await loop.connect_read_pipe(lambda: asyncio.StreamReaderProtocol(stdin), sys.stdin)
    out = sys.stdout.buffer

    async def to_child(b: bytes):
        child.stdin.write(b)
        await child.stdin.drain()

    async def to_client(b: bytes):
        out.write(b)
        out.flush()

    async def client_eof():
        if child.stdin and not child.stdin.is_closing():
            child.stdin.close()

    async def child_eof():
        pass

    t1 = asyncio.create_task(_pump(stdin, to_child, tap, conn, True, client_eof))
    t2 = asyncio.create_task(_pump(child.stdout, to_client, tap, conn, False, child_eof))
    code = await child.wait()
    await asyncio.wait({t2}, timeout=2)
    t1.cancel()
    await sink.close()
    return code
