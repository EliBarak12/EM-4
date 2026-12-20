"""Offline, read-only evaluation of isolated, timed labs. Never print prompts or payloads."""

import argparse
import json
import os
from collections import Counter
from datetime import datetime, timezone

from mcp_capture.insight import Store, _json, _ts


def timestamp(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Ground truth needs timezone-aware timestamps")
    return parsed


def evaluate(store, tenant, server, truth):
    """Compare windows against exact event sets. Reject overlapping windows."""
    windows = [(timestamp(r["start"]), timestamp(r["end"])) for r in truth]
    if not windows or any(a >= b for a, b in windows):
        raise ValueError("Expected nonempty ordered time ranges")
    if any(a[1] > b[0] for a, b in zip(windows, windows[1:])):
        raise ValueError("Use one isolated run with nonoverlapping chronological windows")
    args = [tenant, server]
    sql = """SELECT event_id,ts_start FROM mcp_events WHERE tenant=? AND server_name=?
        AND mcp_method_name='tools/call'"""
    if any("actor_id" in r for r in truth):
        actors = {r.get("actor_id") for r in truth}
        if len(actors) != 1 or not all(actors):
            raise ValueError("Use a single captured actor_id per run")
        sql += " AND actor_id=?"
        args.append(actors.pop())
    args.extend(
        [windows[0][0], windows[-1][1]]
        if store.pg
        else [
            _ts(x).astimezone(timezone.utc).isoformat(timespec="milliseconds")
            for x in (windows[0][0], windows[-1][1])
        ]
    )
    captured = store.q(sql + " AND ts_start>=? AND ts_start<? ORDER BY ts_start", args)
    expected = [set() for _ in windows]
    outside = i = 0
    for eid, at in captured:
        ts = _ts(at)
        while i < len(windows) and ts >= windows[i][1]:
            i += 1
        if i < len(windows) and ts >= windows[i][0]:
            expected[i].add(str(eid))
        else:
            outside += 1
    turns = store.q(
        """SELECT i.event_ids,i.intent_status,i.intent,e.estimate FROM mcp_intents i
        LEFT JOIN mcp_turn_estimates e ON i.tenant=e.tenant AND i.server_name=e.server_name
        AND i.turn_key=e.turn_key WHERE i.tenant=? AND i.server_name=? AND i.ts_end>=? AND i.ts_start<?""",
        [tenant, server, *args[-2:]],
    )
    by_event = {}
    for ids, status, goal, estimate in turns:
        events = set(_json(ids))
        for eid in events:
            by_event.setdefault(eid, []).append((events, status, goal, _json(estimate) or {}))
    counts = Counter(
        windows=len(windows),
        observed_calls=len(captured),
        between_windows=outside,
        no_observed_calls=0,
        exact_groups=0,
        split_or_merged=0,
        missing_analysis=0,
    )
    for ids, label in zip(expected, truth):
        if "expected_calls" in label and len(ids) != label["expected_calls"]:
            counts["call_count_mismatch"] += 1
        if not ids:
            counts["no_observed_calls"] += 1
            continue
        if any(eid not in by_event for eid in ids):
            counts["missing_analysis"] += 1
            continue
        matches = by_event[next(iter(ids))]
        if any(len(by_event[eid]) != 1 for eid in ids) or matches[0][0] != ids:
            counts["split_or_merged"] += 1
            continue
        counts["exact_groups"] += 1
        _, status, goal, decision = matches[0]
        for kind, state, text in (
            ("worker", status, goal),
            ("estimate", decision.get("status"), decision.get("goal")),
        ):
            counts[kind + "_" + (state or "missing")] += 1
            accepted = label.get("accepted_goals")
            if state == "likely" and isinstance(accepted, list) and accepted:
                counts[kind + "_graded_likely"] += 1
                counts[kind + "_exact_goal"] += int(text in accepted)
    return dict(counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenant", required=True)
    parser.add_argument("--server-name", required=True)
    parser.add_argument("truth")
    options = parser.parse_args()
    db = Store(os.environ["MCP_CAPTURE_SINK"], read_only=True)
    try:
        with open(options.truth, encoding="utf8") as source:
            print(
                json.dumps(
                    evaluate(db, options.tenant, options.server_name, json.load(source)), sort_keys=True
                )
            )
    finally:
        db.db.close()
