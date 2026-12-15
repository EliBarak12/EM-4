"""Post-study review. Reports execution evidence separately from proposed user wording."""
import re

# A lexical warning, not a SQL parser. Skip quoted SQL text and comments.
SQL = re.compile(r"""--[^\n]*|/\*.*?\*/|'(?:''|[^'])*'|"(?:""|[^"])*"|`[^`]*`|\[[^\]]*\]|\bLIMIT\b""", re.I | re.S)


def cautions(view):
    out, conversions = [], []
    for i, c in enumerate(view["calls"],1):
        name, args = c["tool"], c["arguments"] or {}
        if c.get("error"):
            out.append({"kind":"failed_call", "calls":[i]})
        if name == "read_query" and isinstance(args.get("query"), str):
            query = args["query"]
            for match in SQL.finditer(query):
                if match[0].upper() != "LIMIT":
                    continue
                number = re.match(r"\s+(\d+)\s*(?:;\s*)?$", query[match.end():])
                out.append({"kind":"retrieval_limit","calls":[i],
                            "observed_cap":number[1] if number else None,"user_requested_count":None})
        if name == "convert_time":
            conversions.append(i)
            out.append({"kind":"zone_alias", "calls":[i],"source_zone":args.get("source_timezone"),
                        "target_zone":args.get("target_timezone"),"user_city":None})
    if len(conversions)>1:
        out.append({"kind":"ambiguous_turns","calls":conversions,"true_turn_count":None})
    return out


WORDS = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split()


def without_count(text, limits):
    """English-only post-study heuristic. Reject unrecognised phrasing or multiple limits."""
    if not text or len(limits)!=1 or limits[0] is None:
        return None
    cap = limits[0]
    alternatives=[re.escape(cap)]
    if cap in {str(i) for i in range(len(WORDS))}:
        alternatives.append(WORDS[int(cap)])
    token = "(?:" + "|".join(alternatives) + ")"
    pattern = re.compile(r"^(which |(?:show|list|find|get|give me) (?:the )?(?:top )?)"
                         +token+r" (?=[a-z])", re.I)
    match = pattern.match(text)
    if not match:
        return None
    tail=text[match.end():]
    if re.search(r"\b"+token+r"\b",tail,re.I):
        return None
    # Preserve semantic thresholds. Never delete a unit or digit from a predicate.
    if re.match(r"(?:or|to|and|times|percent|days?|months?|years?|weeks?|hours?|dollars?|stars?)\b",tail,re.I):
        return None
    return match[1]+"[quantity unknown] "+tail


def review(view, guess):
    warnings=cautions(view)
    tentative=[]
    for req in guess["requests"]:
        linked=[w for w in warnings if set(req["calls"]).intersection(w["calls"])]
        limits=[w["observed_cap"] for w in linked if w["kind"]=="retrieval_limit"]
        text=req["prompt"]
        if limits:
            text=without_count(text,limits)
        if any(w["kind"]=="failed_call" for w in linked):
            text=None
        tentative.append({"calls":req["calls"],"possible_request":text,
                          "status":"partial" if text else "unknown",
                          "proposed_boundary":req["boundary"],
                          "cautions":[w["kind"] for w in linked]})
    return {"exact_prompt":None,"true_turn_count":None,"requests":tentative,
            "observations":warnings,"unknown":guess["unknown"]}
