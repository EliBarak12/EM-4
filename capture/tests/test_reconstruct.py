import asyncio
import json
from dataclasses import replace

from mcp_capture.config import Config
from mcp_capture.conversations import conversations
from mcp_capture.insight import Store
from mcp_capture.middleware import capture
from mcp_capture.reconstruct import aggregate, evidence, investigate, run, threads
from mcp_capture.worker import run as worker


async def test_blind_thread(tmp_path):
    cfg = Config(sink="sqlite:///" + str(tmp_path / "test.db"), tenant="a", level=3)
    async with capture(cfg) as host:
        for server in ("files", "other"):
            for n, (tool, args, result) in enumerate(
                [
                    (
                        "search",
                        {"query": "incident", "password": "hidden"},
                        "incident.md",
                    ),
                    ("read", {"path": "incident.md"}, "hello"),
                    ("read", {"path": "incident.md"}, "hello"),
                    ("read", {"path": "report.md"}, "hi"),
                ],
                1,
            ):
                t = host.turn(server, "s", n, "oracle", actor="tester", consent=True)

                async def invoke(name, arguments, result=result):
                    return {
                        "content": [{"type": "text", "text": result}],
                        "extra": "never",
                    }

                await t.call(invoke, tool, args)
                t.finish("answertext")
            host.turn(server, "s", 5, "empty", actor="tester", consent=True).finish()
    cfg.server_name = "files"
    s = Store(cfg.sink)
    [(cid, items)] = list(threads(s, cfg))
    assert not list(threads(s, replace(cfg, tenant="b")))
    trace = evidence(s, cfg, items)
    brief, _ = aggregate(trace)
    assert brief["turns"]["2"][0]["value_in_result"] == {"path": "1.1"}
    assert brief["turns"]["4"][0]["changed"] == ["path"]
    seen = []

    async def ask(prompt):
        assert not any(x in prompt for x in ("oracle", "answertext", "hidden", "never"))
        seen.append(prompt)
        if len(seen) == 1:
            return {"lookup": [f"{n}.1.arguments" for n in range(1, 5)]}
        return {
            "turns": {
                str(i): {"status": "likely", "goal": "test", "call": ref, "quote": q}
                for i, (ref, q) in enumerate(
                    [
                        ("1.1", "incident"),
                        ("1.1", "incident"),
                        ("3.1", "incident.md"),
                        ("4.1", "invented"),
                        ("1.1", "incident"),
                    ],
                    1,
                )
            }
        }

    assert await run(s, cfg, "m", ask) == {"likely": 1, "partial": 1, "unknown": 3}
    assert (await run(s, cfg, "m", ask))["cached_threads"] == 1
    assert len(seen) == 2
    assert conversations(s, cfg, cid)[0]["estimate"]["status"] == "likely"
    assert (
        "estimate"
        not in conversations(
            s,
            replace(cfg, server_name="other"),
            next(threads(s, replace(cfg, server_name="other")))[0],
        )[0]
    )

    async def bad(prompt):
        return {"lookup": ["99.1.arguments"]}

    assert await investigate(trace, cfg, bad) is None

    async def loop(prompt):
        seen.append(prompt)
        return {"lookup": ["1.1.arguments"]}

    assert await investigate(trace, cfg, loop) is None
    assert len(seen) == 5
    s.db.close()


async def test_passive(tmp_path):
    cfg = Config(
        sink="sqlite:///" + str(tmp_path / "test.db"),
        tenant="a",
        level=0,
        server_name="docs",
    )
    async with capture(cfg) as host:
        host.record(
            "docs",
            "find",
            {"path": "secret"},
            100,
            101,
            session="x",
            actor="u",
            observed_result={"structuredContent": {"name": "hidden"}},
        )
    await asyncio.sleep(0.04)
    await worker(cfg, once=True, gap=0.01)
    s = Store(cfg.sink)
    [(cid, items)] = list(threads(s, cfg))
    assert "hidden" not in json.dumps(evidence(s, cfg, items))
    assert await run(s, cfg, "m", None) == {"unknown": 1}
    assert conversations(s, cfg, cid)[0]["estimate"]["status"] == "unknown"
    s.db.close()


async def test_contrast_requires_citations_and_separate_cache(tmp_path):
    cfg = Config(
        sink="sqlite:///" + str(tmp_path / "m.db"),
        tenant="lab",
        server_name="sql",
        level=1,
    )
    async with capture(cfg) as host:
        t = host.turn("sql", "s", 1, "hidden", actor="a", consent=True)
        t.record("read_query", {"query": "SELECT status FROM issues"}, 100, 101)
        t.finish()
    store = Store(cfg.sink)
    prompts = []

    async def ask(prompt):
        prompts.append(prompt)
        if len(prompts) % 2:
            return {"lookup": ["1.1.arguments"]}
        return {
            "turns": {
                "1": {
                    "goal": "What is the status?",
                    "status": "likely",
                    "call": "1.1",
                    "quote": "status",
                }
            }
        }

    assert await run(store, cfg, "model", ask) == {"likely": 1}
    assert await run(store, cfg, "model", ask, strategy="contrast") == {"likely": 1}
    assert (
        len(prompts) == 4
        and "competing user goals" in prompts[2]
        and "competing user goals" not in prompts[0]
    )
    assert "hidden" not in prompts[2]
    assert (await run(store, cfg, "model", ask, strategy="contrast"))[
        "cached_threads"
    ] == 1
    store.db.close()
