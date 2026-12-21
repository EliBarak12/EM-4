"""Evidence isolation, temporal direction and reconstruction through the capture pipeline."""

import json
from datetime import datetime, timedelta, timezone
from dataclasses import replace

import pytest

from mcp_capture import parameters, worker
from mcp_capture.config import Config
from mcp_capture.insight import Call, Store
from mcp_capture.middleware import capture
from mcp_capture.reconstruct import incremental, validate


@pytest.fixture
def cfg(tmp_path):
    return Config(
        sink="sqlite:///" + str(tmp_path / "capture.db"),
        server_name="docs",
        tenant="lab",
        level=3,
        hash_salt="fixed",
    )


def call(n, name, args, result=None):
    start = datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=n)
    return Call(
        str(n),
        "lab",
        "docs",
        "stream",
        "test",
        start,
        start + timedelta(milliseconds=500),
        name,
        args,
        result,
        False,
        3,
    )


def test_parameter_lineage(cfg):
    result = {"content": [{"type": "text", "text": json.dumps({"doc": "ABC-7", "count": 312})}]}
    first = call(0, "find", {"query": "orange"}, result)
    second = call(
        1,
        "get",
        {
            "ref": {"items": ["ABC-7", 312, "312"]},
            "page_size": 30,
            "format": "html",
            "token": "hidden",
            "uuid": "a" * 40,
        },
    )
    third = call(2, "get", {"ref": {"items": ["ABC-7"]}, "format": "text"})
    tools = [{"name": "get", "inputSchema": {"properties": {"format": {"default": "html"}}}}]
    profile = parameters.profile([first, second, third], tools, cfg)
    assert profile["route"] == ["find", "get"]
    assert all(v not in json.dumps(profile) for v in ["orange", "hidden", "ABC-7", "html", "token"])
    hints = parameters.summarize(profile, [], [])["hints"]
    h = {(item["call"], tuple(item["path"])): item for item in hints}
    assert h["1.2", ("ref", "items", 0)]["result_of"] == "1.1"
    assert h["1.2", ("ref", "items", 1)]["signals"] == ["result_match"]
    assert h["1.2", ("ref", "items", 2)]["signals"] == []
    assert h["1.2", ("page_size",)]["signals"] == ["paging"]
    assert h["1.2", ("format",)]["signals"] == ["schema_default"]
    assert h["1.2", ("uuid",)]["signals"] == ["opaque_id"]
    assert h["1.3", ("format",)]["signals"] == ["changed"]
    assert "repeated" in h["1.3", ("ref", "items", 0)]["signals"]
    for prior in [
        replace(first, ts_end=second.ts_end),
        replace(first, is_error=True),
        replace(first, capture_level=2),
    ]:
        p = parameters.profile([prior, second], tools, cfg)
        assert all("result_match" not in row[4] for row in p["params"])
    assert parameters.profile([replace(first, ts_end=None)], tools, cfg) is None
    assert parameters.profile([replace(first, capture_level=0)], tools, cfg)["params"] == []


def test_route_counts_and_stable_first_choice(cfg):
    def trace(q, last, salt="fixed"):
        return parameters.profile(
            [
                call(0, "search", {"scope": "books", "sort": "date", "q": q}),
                call(1, "open", {}),
                call(2, last, {}),
            ],
            [],
            replace(cfg, hash_salt=salt),
        )

    current = trace("today", "read")
    prior = trace("yesterday", "read")
    others = [(str(i), prior) for i in range(3)]
    changed = trace("today", "save")
    result = parameters.summarize(current, [prior, trace("today", "read", "different")], others)
    assert result["user_turns"] == result["user_same_route"] == 1
    assert result["client_same_route"] == 3 and result["multiple_users"]
    assert result["hints"][0]["path"] == ["scope"]
    assert result["hints"][0]["signals"] == ["same_as_last", "common_value"]
    assert result["hints"][1]["signals"] == ["different_from_last"]
    result = parameters.summarize(changed, [], [("one", prior)] * 3)
    assert result["common_prefix_steps"] == 2 and result["client_same_route"] is None
    assert not result["multiple_users"] and all(not h["signals"] for h in result["hints"])


async def test_independent_histories_and_bounded_queries(cfg):
    for scope in (replace(cfg, tenant="other"), replace(cfg, server_name="alien"), cfg):
        async with capture(scope) as host:
            for n, user in enumerate(("a", "b", "c", "d", "a", "a", None, None)):
                start = 100 * (n + 1)
                host.record(
                    scope.server_name,
                    "find",
                    {"q": "old" if n != 4 else "now"},
                    start,
                    551 if n == 3 else start + 1,
                    user_id=user,
                    actor=None if user else "shared",
                )
        await worker.run(scope, once=True)
    store = Store(cfg.sink)
    try:
        keys = store.q(
            "SELECT turn_key,parameter_profile FROM mcp_intents WHERE tenant='lab' AND server_name='docs' ORDER BY ts_start"
        )
        assert len(keys) == 8
        assert all("old" not in p and "now" not in p for _, p in keys)
        sql = []
        store.db.set_trace_callback(sql.append)
        target = ("lab", "docs", keys[4][0])
        data = parameters.context(store, target)
        assert len(sql) == 3
        assert data["personal_available"] and data["user_turns"] == 1
        assert data["client_turns"] == 3 and data["multiple_users"]
        assert data["hints"][0]["signals"] == ["different_from_last"]
        anonymous = parameters.context(store, ("lab", "docs", keys[-1][0]))
        assert not anonymous["personal_available"] and anonymous["user_turns"] == 0
        assert anonymous["hints"][0]["signals"] == ["common_value"]
        store.db.execute("UPDATE mcp_intents SET profile_client='another' WHERE turn_key=?", (keys[0][0],))
        after = parameters.context(store, target)
        assert after["user_turns"] == 0 and after["client_turns"] == 2
        assert not after["multiple_users"]
        assert not parameters.context(store, ("other", "docs", keys[4][0]))
    finally:
        store.db.close()


@pytest.mark.parametrize("lookup", ["focus", "1.2.arguments"])
async def test_focus_and_full_lookup_limits(cfg, lookup):
    async with capture(cfg) as host:
        host.record("docs", "find", {"query": "prior-never-opened"}, 1, 2, user_id="member")
        host.record(
            "docs",
            "find",
            {"query": "blue sky", "secret": "private"},
            101,
            102,
            user_id="member",
            observed_result={"structuredContent": {"reference": "DOC-73"}},
        )
        host.record("docs", "read", {"id": "DOC-73"}, 103, 104, user_id="member")
    assert await worker.run(cfg, once=True) == 2
    store = Store(cfg.sink)

    async def ask(prompt):
        packet = json.loads(prompt.splitlines()[-1])
        if len(packet["summary"]["turns"]["1"]) == 1:
            return {"turns": {"1": {"status": "unknown"}}}
        assert "prior-never-opened" not in prompt and 'private"' not in prompt
        if not packet["opened"]:
            assert "blue sky" not in prompt and "DOC-73" not in prompt
            assert packet["summary"]["route_history"]["user_turns"] == 1
            return {"lookup": [lookup]}
        if lookup == "focus":
            assert [h["value"] for h in packet["opened"]["focus"]] == ["blue sky", "DOC-73"]
        return {
            "turns": {"1": {"goal": "Read a document", "quote": "DOC-73", "call": "1.2", "status": "likely"}}
        }

    try:
        assert await incremental(store, cfg, "stub", ask) == {"unknown": 1, "partial": 1}
        estimates = [json.loads(s) for (s,) in store.q("SELECT estimate FROM mcp_turn_estimates")]
        partial = next(e for e in estimates if e["status"] == "partial")
        assert partial["reason"] == "weak_parameter" and partial["argument_path"] == ["id"]
        assert await incremental(store, cfg, "stub", ask) == {}
    finally:
        store.db.close()


def test_focus_requires_value_and_call(cfg):
    brief = {"turns": {"1": [{"id": "1.1", "tool": "get", "failed": False, "truncated": False}]}}
    hint = {"call": "1.1", "path": ["year"], "value": 2026, "signals": []}
    for value, status in [(2026, "likely"), ("2026", "unknown"), ("year", "unknown")]:
        answer = {"1": {"status": "likely", "call": "1.1", "goal": "Look up year", "quote": value}}
        assert validate(brief, {"focus": [hint]}, answer, cfg)["1"]["status"] == status
    assert (
        validate(brief, {"focus": [dict(hint, call="1.2")]}, {"1": dict(answer["1"], quote=2026)}, cfg)["1"][
            "status"
        ]
        == "unknown"
    )


async def test_linked_followup_skips_interleaved_chat(cfg, monkeypatch):
    tools = [
        {"name": "find", "inputSchema": {"properties": {"topic": {}, "region": {}, "sort": {}, "secret": {}}}}
    ]
    monkeypatch.setattr(Store, "catalog", lambda *args: tools)
    async with capture(cfg) as host:
        for i, (thread, ordinal, args) in enumerate(
            [
                ("first", 1, {"topic": "alpha", "region": "west", "secret": "private", "undeclared": 77}),
                ("second", 1, {"topic": "beta", "sort": "name"}),
                ("first", 2, {"topic": "alpha"}),
            ]
        ):
            t = host.turn(
                "docs",
                thread,
                ordinal,
                "",
                user_id="member",
                consent=True,
                simulated=True,
                started=100 * i + 1,
            )
            t.record("find", args, 100 * i + 1, 100 * i + 2)
            t.finish()
    assert await worker.run(cfg, once=True) == 3
    store = Store(cfg.sink)
    try:
        _, second, follow = [
            parameters.context(store, ("lab", "docs", k))
            for (k,) in store.q("SELECT turn_key FROM mcp_intents ORDER BY ts_start")
        ]
        assert "now_absent" not in second
        assert not second["hints"][0]["signals"]
        assert follow["user_turns"] == 2
        assert follow["comparison_scope"] == "host_conversation"
        assert follow["now_absent"] == [{"tool": "find", "field": "region"}]
        assert follow["hints"][0]["signals"] == ["same_as_last"]
        assert "west" not in json.dumps(follow)
    finally:
        store.db.close()


async def test_followup_archive():
    from checks.followup_replay import replay

    paired = await replay("paired")
    external = await replay("external")
    assert (paired["linked"], paired["changed"], paired["invisible"]) == (5, 5, 2)
    assert (external["linked"], external["changed"], external["omission"], external["invisible"]) == (
        5,
        2,
        2,
        1,
    )
