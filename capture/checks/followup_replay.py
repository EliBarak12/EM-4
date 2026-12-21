"""Check parameter changes in two archived agent runs. No questions enter the processor."""

import asyncio
import json
import sqlite3
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from mcp_capture import parameters, worker
from mcp_capture.config import Config
from mcp_capture.insight import Store
from mcp_capture.middleware import capture
from mcp_capture.tap import Conn

DATA = Path(__file__).resolve().parents[2] / "experiments" / "blind_replay"


async def replay(source):
    directory = DATA / source / "data"

    def read(name):
        return json.loads((directory / (name + ".json")).read_text())

    packet = read("packet")
    mapping = read("private_map")
    follow = read("followactions1")
    follow_ids = set(read("follow"))
    counts = Counter(initial=len(mapping), followups=len(follow_ids))
    with TemporaryDirectory() as tmp:
        cfg = Config(
            tenant=source,
            server_name="",
            level=3,
            hash_salt="test-only",
            sink="sqlite:///" + tmp + "/test.db",
        )
        async with capture(cfg) as host:
            for server, tools in packet["catalogs"].items():
                host.tap._catalog(Conn(server, "internal", server_name=server), tools)
            for i, (qid, trace) in enumerate(mapping.items()):
                item = packet["traces"][trace]
                calls = item["calls"]
                size = len(follow[qid][1]) if qid in follow else 0
                split = len(calls) - size
                assert split > 0
                if size:
                    assert [c["tool"] for c in calls[split:]] == [c[0] for c in follow[qid][1]]
                # Provide known boundaries, one simulated user per thread, and a synthetic clock.
                for n, events in enumerate([calls[:split], calls[split:]], 1):
                    if n == 2 and qid not in follow_ids:
                        break
                    start = 1000 + 200 * i + 80 * n
                    t = host.turn(
                        item["server"], qid, n, "", user_id=qid, consent=True, simulated=True, started=start
                    )
                    for j, c in enumerate(events):
                        t.record(
                            c["tool"],
                            c["arguments"],
                            start + j,
                            start + j + 0.5,
                            failed=c["error"],
                            observed_result=c["result"],
                        )
                    t.finish()
                    counts["calls"] += len(events)
                    counts["invisible"] += not events
        # The catalog writer stamps wall time. Put each frozen catalog before the synthetic calls.
        with sqlite3.connect(tmp + "/test.db") as db:
            db.execute("UPDATE mcp_tool_catalogs SET first_seen='1970-01-01T00:00:00.000+00:00'")
        await worker.run(cfg, once=True)
        store = Store(cfg.sink)
        try:
            rows = store.q(
                """SELECT i.server_name,turn_key,ordinal FROM mcp_intents i
                        JOIN mcp_messages m ON i.stream_key=m.message_key
                        WHERE i.tenant=?""",
                (source,),
            )
            assert len(rows) == counts["initial"] + counts["followups"] - counts["invisible"]
            for server, turn, ordinal in rows:
                ctx = parameters.context(store, (source, server, turn))
                assert ctx["user_turns"] == ordinal - 1
                if ordinal == 1:
                    continue
                assert ctx["comparison_scope"] == "host_conversation"
                counts["linked"] += 1
                changed = any("different_from_last" in h["signals"] for h in ctx["hints"][: parameters.FOCUS])
                removed = bool(ctx["now_absent"])
                counts["changed"] += changed
                counts["omission"] += removed
                counts["neither"] += not changed and not removed
        finally:
            store.db.close()
    return dict(counts)


if __name__ == "__main__":
    for source in ("paired", "external"):
        print(source, asyncio.run(replay(source)))
