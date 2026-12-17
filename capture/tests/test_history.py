from mcp_capture.config import Config
from mcp_capture.history import walk
from mcp_capture.insight import Store
from mcp_capture.middleware import capture
from mcp_capture.reconstruct import history, run


def test_walk_forward():
    path = [["read"], ["inspect"], ["read"], ["inspect"]]
    records = [(i, i + 1, "simulation", str(i), [], path) for i in [1, 3, 5, 7, 9]]
    records += [
        (0, 9, "simulation", "overlap", [], path),
        (2, 4, "transcript", "real", [], path),
    ]
    output = {cid: p for cid, _, p in walk(records)}
    assert not output["5"]
    assert output["7"] == {
        "1": {"after": "read", "threads": 3, "next": [{"tool": "inspect", "count": 3}]},
        "2": {"after": "inspect", "threads": 3, "next": [{"tool": "read", "count": 3}]},
    }
    assert output["9"]["1"]["threads"] == 4


async def test_scoped_history_and_cache(tmp_path):
    cfg = Config(sink="sqlite:///" + str(tmp_path / "lab.db"), tenant="lab", level=1)
    async with capture(cfg) as host:
        for i in range(7):
            for j, name in enumerate(["find", "open"]):
                server = "other" if i == 0 else "docs"
                t = host.turn(
                    server,
                    str(i),
                    j + 1,
                    "original",
                    actor="actor",
                    consent=True,
                    simulated=i != 1,
                    started=i * 10 + j,
                )
                t.record(
                    name, {"path": "private" + str(i)}, i * 10 + j, i * 10 + j + 0.1
                )
                t.finish("answer")
    cfg.server_name = "docs"
    s = Store(cfg.sink)
    records = list(history(s, cfg))
    assert len(records) == 6
    assert records[-1][2]["1"]["threads"] == 4
    prompts = []

    async def ask(p):
        prompts.append(p)
        return {"turns": {"1": {"status": "unknown"}, "2": {"status": "unknown"}}}

    await run(s, cfg, "model", ask)
    assert "private5" not in prompts[-1] and "private6" in prompts[-1]
    assert '"threads": 4' in prompts[-1]
    assert (await run(s, cfg, "model", ask))["cached_threads"] == 6
    s.db.execute("DELETE FROM mcp_messages WHERE conversation_key=?", (records[1][0],))
    prompts.clear()
    await run(s, cfg, "model", ask)
    assert len(prompts) == 2 and '"threads": 3' in prompts[-1]
    s.db.close()
