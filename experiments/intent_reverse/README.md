# Experiment: reverse user intent from an MCP server's own logs

**Rule:** no extra schema fields, no feedback tool. Only what any MCP server naturally sees on each `tools/call`:
caller token, client name, tool, arguments, result, error, timing.

## Setup
- `garage_server.py`: mock garage MCP server (MCP Python SDK 2.x, Streamable HTTP) with fake customers, cars, parts,
  prices and slots. 11 tools. It logs passively to `logs/calls.jsonl`.
- `scenarios.py`: 18 simulated users with 20 **hidden** goals. 7 are fully servable, 7 partly, 6 not at all
  (cancel, reschedule, weekend booking, warranty, recall, registration...).
- `run_agents.py`: real agents through `claude -p`. A customer agent (Haiku 5.5) knows the hidden goal. A front-desk
  agent (Sonnet 5.5) sees only the MCP tools. Each user has its own bearer token. Agent cost: $1.22.
- `infer.py`: 4 methods that read only the log and the tool catalog.
- `evaluate.py`: a blind judge (method names shuffled) compares the predictions with the hidden goals.

```bash
python garage_server.py --port 8771 --log logs/calls.jsonl &
python run_agents.py 8771          # plays all scenarios
python infer.py && python evaluate.py
```

## Results (n = 20 goals, one run)

| Method | What it reads | Intent (0-2) | Specific need found | Served vs not right | Unmet need named |
|---|---|---|---|---|---|
| M1 tool dashboard | most specific tool name | 0.55 | 0% | 30% | 0% |
| M3 LLM, names only | tool names + timing | 1.00 | 5% | 35% | 0% |
| M4 LLM, full trace | + arguments + results | 1.45 | 45% | 40% | 29% |
| **M5 goal recognition** | + computed signals + P(goal given calls) | **1.60** | **60%** | **75%** | **43%** |

Intent score by servability (M5): fully served 2.00 · partial 1.29 · not servable 1.57.
Task split: M5 split 2-goal users correctly in 1 of 2 cases. It merged "price, then book" into one task, which is reasonable.
M1's 89% only reflects that it always predicts one task.

## Findings
1. **Arguments and results matter most** (M3 → M4: +0.45). Tool names alone only tell you the area.
2. **Behaviour signals plus goal-recognition framing matter next** (M4 → M5: +0.15 intent, +35 pts served-vs-not).
3. **Calls come in bursts.** Calls inside one agent turn are under 1 s apart; a 5-30 s pause means the user wrote again.
   So the server can count conversation turns from timing alone, with no session ID needed.
4. **Workarounds give the intent away.** When the agent works around a missing tool, the trace shows exactly what
   was wanted:
   - reschedule → booked a new slot while the old one stayed (a double booking)
   - new customer → repeated "plate not found" errors
   - warranty → read the recent brake invoice, then booked paid diagnostics

   M5 got all of these right.
5. **Clean refusals leave almost nothing.** Discount, financing, cheaper parts, home pickup and recall each ended as a
   *read-only dead end*. The agent read some context, said "I can't", and no write followed. The server can tell
   *that* a need went unmet (75% right), but often not *which* need.
6. **What the client already knows never reaches the server.** The agent's system prompt said the garage is open
   Sun-Thu, so it never searched for a Saturday slot, and the weekend demand left no trace.
7. **M5 over-reads.** It sometimes invents an extra task or an unmet need (for example "is the service due?").
   It needs a confidence threshold before showing results.

## Recommended method
1. Capture each call passively, keyed by the user (hash of the auth token): arguments, result, error and time.
2. Split into turns by time bursts, and into tasks when the entity, service or kind of action changes.
3. Compute signals: dead ends, empty results, errors, repeats with changed arguments, workaround writes, reads with no
   write after them.
4. Use goal recognition per task. List candidate goals, including ones the catalog can't serve, then rank them by how
   well they explain the trace.
5. **Next step to test:** aggregate across users. One dead end is ambiguous, but 300 dead ends after `quote_repair`
   and `get_invoice` form a cluster that can be named and counted.

Limits: small sample, one run, mock domain, and the agents and the judge are both Claude models. Treat the numbers as
direction, not precision.
