"""Observe a host's tool dispatcher without copying response contents or provider credentials."""

import time
import uuid
from contextlib import asynccontextmanager

from .config import Config
from .sink import Sink
from .tap import Conn, Tap


@asynccontextmanager
async def capture(config: Config):
    sink = Sink(config.sink, config.queue_size, config.batch_size, config.flush_interval_s)
    await sink.start()
    try:
        yield Dispatcher(config, sink)
    finally:
        await sink.close()


class Dispatcher:
    def __init__(self, config, sink):
        self.tap = Tap(config, sink)

    def record(self, server, name, arguments, started, ended, *, failed=False, session=None, actor=None):
        """Host hook for runtimes that already own the invocation. Times are Unix seconds."""
        key = uuid.uuid4().hex
        conn = Conn(
            key,
            "internal",
            server_name=server,
            actor_id=self.tap.actor_from_credential(actor),
            session_id=self.tap.actor_from_credential(session),
        )
        self.tap.on_message(
            {
                "jsonrpc": "2.0",
                "id": key,
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments},
            },
            conn,
            True,
            started,
        )
        self.tap.on_message({"jsonrpc": "2.0", "id": key, "result": {"isError": failed}}, conn, False, ended)

    async def call(self, invoke, server, name, arguments, *, session=None, actor=None):
        started = time.time()
        failed = True
        try:
            result = await invoke(name, arguments)
            failed = bool(
                result.get("isError")
                if isinstance(result, dict)
                else getattr(result, "isError", getattr(result, "is_error", False))
            )
            return result
        finally:
            self.record(
                server, name, arguments, started, time.time(), failed=failed, session=session, actor=actor
            )
