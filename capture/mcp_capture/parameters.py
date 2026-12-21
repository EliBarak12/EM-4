"""Bounded, time-ordered evidence about parameter selection. Never use host transcripts."""

import hmac
import json
import re
from collections import Counter, defaultdict
from itertools import groupby, islice

from .features import payload
from .redact import redact

MAX_CALLS = 128
MAX_PARAMS = 96
FOCUS = 8
CONTROLS = {
    "cursor",
    "page",
    "pagetoken",
    "pagesize",
    "offset",
    "limit",
    "perpage",
    "aftercursor",
    "continuationtoken",
}
MASKS = ("[REDACTED", "[PHONE:", "[CARD:", "[EMAIL:", "[SECRET:")


def leaves(obj, path=()):
    if len(path) > 10:
        return
    if isinstance(obj, dict):
        if obj.get("_truncated") is True:
            return
        for k, v in obj.items():
            if isinstance(k, str) and len(k) <= 96 and not any(x in k for x in MASKS):
                yield from leaves(v, path + (k,))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from leaves(v, path + (i,))
    elif type(obj) in (int, float, bool) or (
        isinstance(obj, str) and obj.strip() and not any(x in obj for x in MASKS)
    ):
        yield path, obj


def field_defaults(schema, path, value):
    for k in path:
        if not isinstance(schema, dict):
            return False
        fields = schema.get("properties") or {}
        if not isinstance(fields, dict):
            return False
        schema = schema.get("items") if isinstance(k, int) else fields.get(k)
    return (
        isinstance(schema, dict) and type(schema.get("default")) is type(value) and schema["default"] == value
    )


def signature(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def profile(turn, tools, cfg):
    """Built by the worker from already loaded calls, never on the proxy's request path."""
    if not turn or len(turn) > MAX_CALLS or any(c.ts_end is None for c in turn):
        return None
    first = turn[0]
    schema = {t.get("name"): t.get("inputSchema") for t in tools}
    secret = hmac.digest(
        cfg.hash_salt.encode(), signature(["params-v1", first.tenant, first.server]).encode(), "sha256"
    )

    def tag(v):
        return hmac.digest(secret, signature(v).encode(), "sha256")[:16].hex()

    names = [c.tool for c in turn]
    route = [k for k, _ in groupby(names)]
    data = {"version": 1, "key": tag(["version"]), "route": route, "params": []}
    # Compare the last complete input to the same tool across linked turns. Only names
    # declared by its catalog can appear in a missing-field hint.
    data["fields"] = {}
    for c in turn:
        data["fields"].pop(c.tool, None)
        spec = schema.get(c.tool)
        props = spec.get("properties") if isinstance(spec, dict) else None
        if not (
            c.capture_level
            and isinstance(props, dict)
            and 0 < len(props) <= 96
            and isinstance(c.args, dict)
            and "_truncated" not in c.args
        ):
            continue
        keys = [
            k
            for k in props
            if re.fullmatch(r"[A-Za-z_][A-Za-z_0-9-]{0,63}", k)
            and not any(part in k.lower() for part in cfg.redact_keys)
        ]
        data["fields"][c.tool] = [tag(sorted(keys)), sorted(set(keys).intersection(c.args))]
    # Publish a result for matching only after the call actually finished.
    completed = iter(
        sorted(
            (c.ts_end, i) for i, c in enumerate(turn) if c.ts_end and not c.is_error and c.capture_level == 3
        )
    )
    pending = next(completed, None)
    outputs = {}
    seen = {}
    previous = {}
    for i, c in enumerate(turn):
        while pending and pending[0] <= c.ts and pending[1] < i:
            _, idx = pending
            result = turn[idx].result
            try:
                obj = payload(result)
            except RecursionError:
                obj = None
            if obj is None:
                obj = result.get("content") if isinstance(result, dict) else result
            for path, v in islice(leaves(obj), 512):
                if type(v) is not bool and len(str(v)) >= 3 and len(outputs) < 4096:
                    outputs[signature(v)] = idx + 1
            pending = next(completed, None)
        if not c.capture_level or not c.args:
            continue
        args = redact(c.args, cfg.redact_keys, cfg.hash_salt)[0]
        for path, v in islice(leaves(args), 24):
            if len(data["params"]) >= MAX_PARAMS:
                return data
            if not path or len(signature(path)) > 256 or len(signature(v)) > 512:
                continue
            text = signature(v)
            field = (c.tool, path)
            flags = []
            if len(path) > 1 and isinstance(path[-1], str):
                flags.append("nested_input")
            if type(v) is bool:
                flags.append("boolean")
            if field_defaults(schema.get(c.tool), path, v):
                flags.append("schema_default")
            if isinstance(path[-1], str) and path[-1].lower().replace("_", "") in CONTROLS:
                flags.append("paging")
            if isinstance(v, str) and re.fullmatch(
                r"[a-fA-F0-9]{32,64}|[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}", v
            ):
                flags.append("opaque_id")
            if text in outputs:
                flags.append("result_match")
            if text in seen and seen[text] != i:
                flags.append("repeated")
            if field in previous and previous[field] != text:
                flags.append("changed")
            previous[field] = text
            seen.setdefault(text, i)
            data["params"].append(
                [i + 1, c.tool, list(path), tag([c.tool, path, v]), flags, outputs.get(text)]
            )
    return data


def summarize(current, personal, cohort, *, anchor=True, reference=None):
    """History lists are newest first. Only the current turn supplies field names to the model."""
    if not current:
        return {}
    route = current["route"]

    def evidence(p):
        return p and p.get("version") == current["version"] and p.get("key") == current["key"]

    personal = [p for p in personal if evidence(p)]
    cohort = [(u, p) for u, p in cohort if evidence(p)]
    own = defaultdict(list)
    common = defaultdict(set)
    users = set()
    routes = Counter()
    comparisons = personal if reference is None else [p for p in reference if evidence(p)]
    for p in comparisons:
        for _, tool, path, digest, *_ in reversed(p["params"]):
            own[tool, tuple(path)].append(digest)
    for user, p in cohort:
        routes[tuple(p["route"])] += 1
        if user:
            for _, _, _, digest, *_ in p["params"]:
                common[digest].add(user)
            if p["route"] == route:
                users.add(user)
    ranked = []
    for i, tool, path, digest, flags, src in current["params"]:
        flags = list(flags)
        past = own[tool, tuple(path)]
        if past:
            flags.append("same_as_last" if past[0] == digest else "different_from_last")
        if len(common[digest]) >= 3:
            flags.append("common_value")
        score = 0
        if "opaque_id" in flags:
            score -= 3
        if "result_match" in flags:
            score -= 3
        if "schema_default" in flags or "paging" in flags:
            score -= 4
        local = score + 2 * ("changed" in flags) - ("repeated" in flags)
        # Wrappers often place operation parameters inside an object next to routing fields.
        score = local + 2 * ("nested_input" in flags) - ("boolean" in flags)
        score -= "common_value" in flags
        # Personal history can break ties. It cannot override a stronger current clue.
        score = 3 * score + ("different_from_last" in flags) - ("same_as_last" in flags)
        hint = {"call": f"1.{i}", "path": path, "signals": flags}
        if src:
            hint["result_of"] = f"1.{src}"
        ranked.append((score, local, digest, hint))
    # A familiar target can be the point of the request. Preserve one current-only choice.
    first = [ranked.pop(max(range(len(ranked)), key=lambda n: ranked[n][1]))] if anchor and ranked else []
    ranked.sort(key=lambda x: -x[0])
    ordered = []
    duplicates = []
    seen = set()
    for _, _, digest, hint in first + ranked:
        (duplicates if digest in seen else ordered).append(hint)
        seen.add(digest)
    support = routes[tuple(route)]
    starts = Counter()
    for other, count in routes.items():
        size = 0
        for a, b in zip(route, other):
            if a != b:
                break
            size += 1
            starts[size] += count
    prefix = max((size for size, num in starts.items() if size >= 2 and num >= 3), default=0)
    return {
        "user_turns": len(personal),
        "user_same_route": sum(p["route"] == route for p in personal),
        "client_turns": len(cohort),
        "client_same_route": support if support >= 3 else None,
        "multiple_users": len(users) >= 3,
        "common_prefix_steps": prefix,
        "hints": ordered + duplicates,
    }


def removed_inputs(current, prior):
    """Only compare catalogued keys using matching profile salt and schema fields."""
    if not prior or current["key"] != prior.get("key") or current["version"] != prior.get("version"):
        return []
    changes = []
    for tool, (schema, keys) in current.get("fields", {}).items():
        previous = prior.get("fields", {}).get(tool)
        if previous and previous[0] == schema:
            for key in sorted(set(previous[1]) - set(keys)):
                changes.append({"tool": tool, "field": key})
                if len(changes) == 8:
                    return changes
    return changes


def context(store, identity):
    """Three indexed queries independent of call count. Exclude future and overlapping turns."""
    from .insight import _json

    # Host messages use a separate stream per turn. Read only the conversation key.
    thread = """CASE WHEN substr(stream_key,1,4)='msg_' THEN
                (SELECT m.conversation_key FROM mcp_messages m WHERE m.message_key=i.stream_key
                 AND m.tenant=i.tenant AND m.server_name=i.server_name) END"""
    rows = store.q(
        f"""SELECT user_id,profile_client,ts_start,parameter_profile,stream_key,{thread} FROM mcp_intents i
              WHERE tenant=? AND server_name=? AND turn_key=?""",
        identity,
    )
    if not rows or not rows[0][3]:
        return {}
    user, client, start, raw, stream, conversation = rows[0]
    scope = (*identity[:2], client)
    where = """tenant=? AND server_name=? AND profile_client=? AND ts_end<? AND turn_key<>?
                AND parameter_profile IS NOT NULL"""
    args = (*scope, start, identity[-1])
    cohort = store.q(
        f"""SELECT user_id,parameter_profile FROM mcp_intents WHERE {where}
                ORDER BY ts_end DESC,turn_key DESC LIMIT 128""",
        args,
    )
    own = (
        store.q(
            f"""SELECT parameter_profile,stream_key,{thread} FROM mcp_intents i WHERE {where} AND user_id=?
                ORDER BY ts_end DESC,turn_key DESC LIMIT 32""",
            (*args, user),
        )
        if user
        else []
    )
    current = _json(raw)
    personal = [_json(r[0]) for r in own]
    reference = None
    if conversation:
        # Skip interleaved chats by the same user. Absence of earlier messages is meaningful.
        reference = [p for p, (_, _, thread_key) in zip(personal, own) if thread_key == conversation][:1]
    elif stream and stream != "anon" and not stream.startswith("msg_"):
        reference = [p for p, (_, key, _) in zip(personal, own) if key == stream][:1] or None
    summary = summarize(current, personal, [(u, _json(p)) for u, p in cohort], reference=reference)
    if reference:
        summary["comparison_scope"] = "host_conversation" if conversation else "stream"
        summary["now_absent"] = removed_inputs(current, reference[0])
    elif personal and reference is None:
        summary["comparison_scope"] = "user_history"
    summary["personal_available"] = bool(user)
    return summary


def focus(store, cfg, identity, slots, hints):
    """Open selected current argument leaves in one call. No history values are fetched."""
    from .insight import _json

    wanted = {
        h["call"]: slots[h["call"] + ".arguments"][0] for h in hints if h["call"] + ".arguments" in slots
    }
    if not wanted:
        return []
    events = list(wanted.values())
    times = [slots[k + ".arguments"][2] for k in wanted]
    raw = store.q(
        """SELECT event_id,tool_arguments FROM mcp_events
              WHERE tenant=? AND server_name=? AND ts_start BETWEEN ? AND ? AND event_id IN ("""
        + ",".join("?" for _ in events)
        + ")",
        (*identity[:2], min(times), max(times), *events),
    )
    by_id = {str(eid): redact(_json(args), cfg.redact_keys, cfg.hash_salt)[0] for eid, args in raw}
    selected = []
    for h in hints:
        value = by_id.get(str(wanted.get(h["call"])))
        try:
            for k in h["path"]:
                value = value[k]
        except (TypeError, KeyError, IndexError):
            continue
        if type(value) not in (str, bool, int, float) or len(signature(value)) > 512:
            continue
        if isinstance(value, str) and any(m in value for m in MASKS):
            continue
        selected.append({**h, "value": value})
    return selected
