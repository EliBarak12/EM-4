"""Public decision contract for passive traces. Scores are policy inputs, not calibrated odds."""

MESSAGES = {
    "no_hypotheses": "No candidate goals were supplied.",
    "proposal_failed": "Candidate generation failed. Retry the analysis.",
    "uncertain_grouping": "These calls may belong to different requests.",
    "single_hypothesis": "There is no alternative goal to compare.",
    "shared_trace": "Multiple goals explain the same calls.",
    "no_match": "The observed sequence does not match the proposed workflows.",
    "weak_evidence": "No goal has enough support.",
    "sensitive_to_assumptions": "Changing the assumed agent behavior changes the decision.",
    "missing_evidence": "A tool response is missing or a payload was truncated.",
    "single_call": "One call is insufficient under this policy.",
    "no_distinctive_call": "No completed call distinguishes this goal from the alternatives.",
    "distinctive_arguments": "A completed call matches discriminating argument values.",
    "distinctive_call": "The observed calls favor this goal under both agent behavior assumptions.",
}


def decide(report, calls, alternative=None):
    """Refuse unsupported attribution. Never infer permission, satisfaction or completion."""

    def finish(code, goal=None, support=None):
        report.update(
            intent_status="likely" if goal else "unknown",
            intent_display=goal or "We don’t know",
            likely_goal=goal,
            reason_code=code,
            reason=MESSAGES[code],
            supporting_calls=support or [],
            user_authorization="unknown",
            task_completion="unknown",
        )
        return report

    if report["source"] == "proposal_failed":
        return finish("proposal_failed")
    if report.get("grouping_uncertain") or (
        len(calls) > 1 and any(c.stream in ("", "anon", None) and not c.actor for c in calls)
    ):
        return finish("uncertain_grouping")
    if not report["history"]:
        return finish("no_hypotheses")
    if any(c.ts_end is None or (c.truncated and not c.args) for c in calls):
        return finish("missing_evidence")
    plans = report["candidates"]
    if len(plans) < 2:
        return finish("single_hypothesis")
    # A result may be cut even when its inputs remain complete. Never use
    # truncated argument previews as evidence or absence as a discriminator.
    last = calls[-1]
    if (
        not last.is_error
        and isinstance(last.args, dict)
        and not last.args.get("_truncated")
        and all(p["steps"] == [c.tool for c in calls] and p.get("arguments") for p in plans)
    ):
        fields = set.intersection(*(set(p["arguments"]) for p in plans))
        if fields:
            matches = [
                p
                for p in plans
                if all(
                    k in last.args and type(last.args[k]) is type(v) and last.args[k] == v
                    for k, v in p["arguments"].items()
                )
            ]
            if len(matches) == 1 and all(
                p is matches[0] or any(p["arguments"][k] != matches[0]["arguments"][k] for k in fields)
                for p in plans
            ):
                return finish("distinctive_arguments", matches[0]["goal"], [len(calls)])
    final = report["history"][-1]
    weights = final["weights"]
    if final["other"] > max(weights):
        return finish("no_match")
    if weights.count(max(weights)) > 1:
        return finish("shared_trace")
    if len(calls) == 1:
        return finish("single_call")
    top = final["leading_goal"]
    if not top:
        return finish("weak_evidence")
    if top != alternative:
        return finish("sensitive_to_assumptions")
    winner = next(p for p in plans if p["goal"] == top)
    expected = winner.get("arguments")
    if expected and (
        last.tool != winner["steps"][-1]
        or last.is_error
        or not isinstance(last.args, dict)
        or last.args.get("_truncated")
        or any(
            k not in last.args or type(last.args[k]) is not type(v) or last.args[k] != v
            for k, v in expected.items()
        )
    ):
        return finish("weak_evidence")
    # For every rival, require an observed step on the winning path absent from that rival.
    # A missing later action, failed attempt or arbitrary model score cannot suffice.
    position = 0
    matched = []
    for i, c in enumerate(calls, 1):
        if position < len(winner["steps"]) and c.tool == winner["steps"][position] and not c.is_error:
            matched.append((i, c.tool))
            position += 1
    support = set()
    for plan in plans:
        if plan is winner:
            continue
        unique = [i for i, name in matched if name not in plan["steps"]]
        if not unique:
            return finish("no_distinctive_call")
        support.add(unique[0])
    return finish("distinctive_call", top, sorted(support))
