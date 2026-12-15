# EM-4 · MCP Capture

What did the agent do? What might the user have asked for? Which parts are unknowable from the server?

[MCP Capture](capture/README.md) records tool traffic through an HTTP proxy or stdio wrapper. The experimental [intent lab](experiments/intent_lab/README.md) compares possible user goals and shows what evidence changed their ranking. Neither a tool call nor an inferred goal proves permission.

Run the four-call launch example locally with Python 3.10+ and the MCP Python SDK installed.

```sh
python experiments/intent_lab/demo.py
```

The demo uses a temporary SQLite database and a simulated Git server. It never changes your repository. For evidence and limits, see the [research report](experiments/intent_lab/RESEARCH.md), [matched pilot](experiments/intent_lab/pilot.md) and [timing stress test](experiments/intent_lab/boundary_results.md).
