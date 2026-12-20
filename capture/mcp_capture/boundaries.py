"""Causal estimates of new user turns in a time-ordered MCP stream.

The fallback needs no labels. Its probabilities express a timing prior, not
calibration on humans. A split is a grouping decision, never authorization.
Adjacent gaps alone cannot untangle interleaved threads on one credential.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from statistics import median
from typing import TYPE_CHECKING, Sequence

if TYPE_CHECKING:
    from .insight import Call


@dataclass(frozen=True)
class Boundary:
    """Decision immediately BEFORE the next event. Reasons contain no payloads."""

    probability: float
    split: bool
    uncertain: bool
    gap_s: float
    reason: str


def _estimate(previous: Call, current: Call, gap: float, center: float) -> Boundary:
    # A log-logistic CDF. Odds multiply by four as idle time doubles.
    # Additional factors are weak continuation priors, not learned coefficients.
    odds = min(gap / center, 1e100) ** 2
    reason = "idle_gap"
    if previous.is_error:
        odds *= 0.5
        reason = "possible_recovery"
    elif current.tool == previous.tool:
        odds *= 0.75
        reason = "same_tool"
    p = odds / (1.0 + odds)
    # Would a twofold change in the time scale reverse the decision?
    uncertain = 0.25 <= odds <= 4.0
    if previous.ts_end is None or previous.ts_end < previous.ts:
        # Actual idle time is unknown. The observed start-to-start gap
        # is only an upper bound.
        uncertain = True
        reason = "missing_completion"
    return Boundary(p, p >= 0.5, uncertain, gap, reason)


def infer_boundaries(
    stream: Sequence[Call], *, center_s: float = math.sqrt(2 * 20), idle_s: float = 1800.0
) -> list[Boundary]:
    """Return n-1 decisions for n > 0. Only previous gaps affect the time scale.

    center_s sets even odds for a different tool with no preceding error.
    Default anchor is the geometric midpoint between hypothetical 2 s model
    and 20 s user pauses. Treat these as assumptions to validate per client.
    """
    if not (1e-6 <= center_s < idle_s and math.isfinite(idle_s)):
        raise ValueError("expected 1 microsecond <= center_s < idle_s < infinity")
    if not stream:
        return []
    decisions = []
    recent: deque[float] = deque(maxlen=32)
    # A long-running tool can outlive several shorter concurrent calls.
    busy_until = stream[0].ts
    previous = stream[0]
    for current in stream[1:]:
        if current.ts < previous.ts:
            raise ValueError("events must be sorted by start time")
        busy_until = max(busy_until, previous.ts, previous.ts_end or previous.ts)
        gap = max(0.0, (current.ts - busy_until).total_seconds())
        changed = (previous.tenant, previous.server, previous.stream, previous.actor) != (
            current.tenant,
            current.server,
            current.stream,
            current.actor,
        )
        anonymous = current.stream in ("anon", "", None) and not current.actor
        if changed or anonymous:
            # Conservative isolation is policy, not proof of a new user message.
            b = Boundary(0.5, True, True, gap, "isolate_source")
            recent.clear()
            busy_until = current.ts
        elif gap >= idle_s:
            b = Boundary(1.0, True, False, gap, "idle_timeout")
            recent.clear()
        elif current.ts < busy_until:
            b = Boundary(0.0, False, False, 0.0, "overlap")
        else:
            # Geometric shrinkage with four prior observations, capped to
            # avoid a single session dominating. Ignore parallel bursts.
            center = center_s
            if recent:
                ratio = max(0.5, min(4.0, median(recent) / center_s))
                center *= ratio ** (len(recent) / (4 + len(recent)))
            b = _estimate(previous, current, gap, center)
            if gap >= 0.5 and previous.ts_end and previous.ts_end >= previous.ts:
                recent.append(gap)
        decisions.append(b)
        previous = current
    return decisions


def split_by_boundaries(stream: Sequence[Call], boundaries: Sequence[Boundary]) -> list[list[Call]]:
    """Partition the stream without dropping or reordering events."""
    if len(boundaries) != max(0, len(stream) - 1):
        raise ValueError("expected one boundary decision per adjacent pair")
    turns = [[stream[0]]] if stream else []
    for boundary, call in zip(boundaries, stream[1:]):
        if boundary.split:
            turns.append([call])
        else:
            turns[-1].append(call)
    return turns


def client_gap(store, first, fallback=12.0):
    """Estimate the valley between short and long gaps using older calls only."""
    if not first.client:
        return fallback
    rows = store.q(
        """SELECT capture_stream,ts_start,ts_end FROM mcp_events
         WHERE tenant=? AND server_name=? AND client_name=? AND ts_start<?
         AND mcp_method_name='tools/call' AND capture_stream<>'anon'
         ORDER BY ts_start DESC LIMIT 512""",
        (
            first.tenant,
            first.server,
            first.client,
            first.ts if store.pg else first.ts.isoformat(timespec="milliseconds"),
        ),
    )
    from .insight import _ts

    busy = {}
    samples = []
    for key, ts, end in reversed(rows):
        start = _ts(ts)
        if key in busy:
            delta = (start - busy[key]).total_seconds()
            if 0.5 <= delta < 120:
                samples.append(delta)
        busy[key] = max(busy.get(key, start), _ts(end) if end else start)
    if len(samples) < 30:
        return fallback
    short = [s for s in samples if s < fallback]
    long = [s for s in samples if s >= fallback]
    if min(len(short), len(long)) < 5 or median(long) < 3 * median(short):
        return fallback
    return min(25.0, max(8.0, math.sqrt(median(short) * median(long))))
