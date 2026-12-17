# EM-4 · MCP Capture
[Conversation explorer and host integration](capture/CONVERSATIONS.md)

[Self-host the dashboard and intent worker](capture/SELF_HOST.md) · [Live checks and load results](capture/checks/RESULTS.md)

What did the agent do? What might the user have asked for? Which parts are unknowable from the server?

[MCP Capture](capture/README.md) records tool traffic through an HTTP proxy or stdio wrapper. The experimental [intent lab](experiments/intent_lab/README.md) compares possible user goals and shows what evidence changed their ranking. Neither a tool call nor an inferred goal proves permission.

Open the [interactive banking demo](experiments/intent_lab/bank_demo.html) locally in your browser, or replay its synthetic events with Python 3.10+.

```sh
python experiments/intent_lab/bank_demo.py
```

The first two calls fit both spending review and recurring payments. MCP Capture answers **We don’t know**. A successful third call distinguishes the two predefined workflows. A failed third call leaves intent unknown. The demo uses the capture tap, temporary SQLite storage and the read-only analyzer. It requires no user data or model. For evidence and limits, see the [research report](experiments/intent_lab/RESEARCH.md), [matched pilot](experiments/intent_lab/pilot.md) and [timing stress test](experiments/intent_lab/boundary_results.md).

[Blind two-agent experiment](experiments/blind_replay/README.md) compares the original user messages with prompt reconstructions from real SQLite and Time server calls on synthetic data.
