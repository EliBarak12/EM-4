"""Group the opening request once per conversation. Keep subsequent questions in context."""

import hashlib
import json
import os
import re
from pathlib import Path

from .insight import IDLE_S, _json, _ts

LIMIT = 2000


def topics():
    path = os.getenv("MCP_CAPTURE_TOPICS")
    if not path:
        return {}
    rules = json.loads(Path(path).read_text(encoding="utf8"))
    if not isinstance(rules, dict) or not all(
        label.strip()
        and isinstance(words, list)
        and words
        and all(isinstance(w, str) and w.strip() for w in words)
        for label, words in rules.items()
    ):
        raise ValueError("Expected topic names mapped to lists of phrases")
    return rules


def classify(text, rules, fallback):
    simplified = re.sub(r"\s+", " ", text or "").strip().casefold()
    for label, phrases in rules.items():
        if any(phrase.casefold() in simplified for phrase in phrases):
            return label
    return fallback


def scope(cfg):
    if cfg.server_name:
        return "tenant=? AND server_name=?", [cfg.tenant, cfg.server_name]
    return "tenant=?", [cfg.tenant]


def inferred(store, cfg, *, evidence=False, timing=None):
    where, args = scope(cfg)
    fields = (
        "NULL,NULL,NULL,NULL,NULL,event_ids"
        if evidence
        else "intent_status,intent,category,tool_names,n_errors,evidence"
    )
    rows = store.q(
        f"""SELECT turn_key, server_name, ts_start, ts_end, actor_id, stream_key,
                       {fields}
                       FROM mcp_intents WHERE {where}
                       AND (stream_key IS NULL OR substr(stream_key,1,4) <> 'msg_')
                       ORDER BY ts_start DESC,turn_key DESC LIMIT ?""",
        [*args, LIMIT + 1],
    )
    batches = {}
    sessions = {}
    for (
        key,
        server,
        ts,
        end,
        actor,
        stream,
        status,
        goal,
        category,
        names,
        errors,
        reason,
    ) in reversed(rows[:LIMIT]):
        # Actor fallback alone can conflate unrelated browser tabs or users on a service account.
        linked = stream and stream not in (actor, "anon", "?")
        identity = (server, actor, stream) if linked else (server, actor, stream, key)
        start = _ts(ts)
        if identity not in sessions or (start - sessions[identity][1]).total_seconds() >= IDLE_S:
            cid = hashlib.sha256(json.dumps([cfg.tenant, server, actor, stream, key]).encode()).hexdigest()
            sessions[identity] = (cid, start)
            batches[cid] = []
        cid, last = sessions[identity]
        sessions[identity] = (cid, max(last, _ts(end) if end else start))
        if evidence:
            if timing is not None:
                timing.setdefault(cid, ("inferred", start, []))[2].append(_ts(end) if end else start)
            batches[cid].append((len(batches[cid]) + 1, None, _json(reason) or []))
            continue
        calls = _json(names) or []
        batches[cid].append(
            dict(
                server=server,
                turn_key=key,
                source="inferred",
                ordinal=len(batches[cid]) + 1,
                at=start.isoformat(),
                question=goal if status == "likely" else None,
                answer=None,
                reason=reason,
                category=category or "Other",
                operations=[{"name": name} for name in calls],
                errors=errors or 0,
            )
        )
    return batches, len(rows) > LIMIT


def summary(cid, turns, rules):
    first = turns[0]
    passive = first["source"] == "inferred"
    question = first["question"]
    if passive:
        label = (
            classify(question, rules, question or ("Observed · " + first["category"]))
            if question
            else "Observed · " + first["category"]
        )
        preview = question or " → ".join(o["name"] for o in first["operations"]) or "Unknown request"
    else:
        # Unmatched opening questions are grouped by exact normalised text only.
        label = classify(
            question,
            rules,
            re.sub(r"\s+", " ", question).strip().casefold().rstrip("?.!"),
        )
        preview = question
    return dict(
        id=cid,
        server=first["server"],
        source=first["source"],
        topic=label or "Unclassified",
        preview=preview[:160],
        at=turns[-1]["at"],
        turns=len(turns),
        calls=sum(len(t["operations"]) for t in turns),
        errors=sum(t["errors"] for t in turns),
    )


def conversations(store, cfg, detail=None):
    where, args = scope(cfg)
    fields = "conversation_key,server_name,source,ordinal,ts_start,question,operations"
    if detail:
        fields += ",answer,message_key"
        where += " AND conversation_key=?"
        args.append(detail)
    # Bound the index. A detail lookup reads the entire selected thread by its scoped key.
    sql = f"SELECT {fields} FROM mcp_messages WHERE {where}"
    if detail:
        sql += " ORDER BY ordinal"
    else:
        sql += " ORDER BY ts_start DESC,message_key DESC LIMIT ?"
        args.append(LIMIT + 1)
    rows = store.q(sql, args)
    batches = {}
    for row in rows if detail else rows[:LIMIT]:
        cid, server, source, ordinal, ts, question, ops = row[:7]
        ops = _json(ops)
        batches.setdefault(cid, []).append(
            dict(
                server=server,
                source=source,
                ordinal=ordinal,
                at=_ts(ts).isoformat(),
                question=question,
                answer=row[7] if detail else None,
                _message_key=row[8] if detail else None,
                operations=ops,
                errors=sum(bool(op.get("failed")) for op in ops),
            )
        )
    if detail:
        turns = batches.get(detail) or inferred(store, cfg)[0].get(detail)
        if turns:
            rows = store.q(
                """SELECT estimates FROM mcp_reconstructions
                            WHERE tenant=? AND server_name=? AND conversation_key=?""",
                (cfg.tenant, turns[0]["server"], detail),
            )
            if rows and turns[0]["source"] != "inferred":
                estimates = _json(rows[0][0])
                if set(estimates) == {str(t["ordinal"]) for t in turns}:
                    for t in turns:
                        t["estimate"] = estimates[str(t["ordinal"])]
            for turn in turns:
                message_key = turn.pop("_message_key", None)
                if message_key:
                    matches = store.q(
                        "SELECT turn_key FROM mcp_intents WHERE tenant=? AND server_name=? AND stream_key=? LIMIT 2",
                        (cfg.tenant, turn["server"], message_key),
                    )
                    if len(matches) == 1:
                        turn["turn_key"] = matches[0][0]
                if turn.get("turn_key"):
                    decision = store.q(
                        "SELECT estimate FROM mcp_turn_estimates WHERE tenant=? AND server_name=? AND turn_key=?",
                        (cfg.tenant, turn["server"], turn["turn_key"]),
                    )
                    if decision:
                        turn["estimate"] = _json(decision[0][0])
                if turn.get("estimate"):
                    turn["estimate"].pop("attempted_goal", None)
        return turns
    passive, limited = inferred(store, cfg)
    rules = topics()
    index = []
    for cid, turns in {**batches, **passive}.items():
        turns.sort(key=lambda t: t["ordinal"])
        if turns[0]["ordinal"] != 1:
            continue
        index.append(summary(cid, turns, rules))
    index.sort(key=lambda i: _ts(i["at"]), reverse=True)
    return dict(threads=index, limited=limited or len(rows) > LIMIT)
