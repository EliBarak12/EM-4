# Experiment 4: real MCP servers behind `mcp-capture`, which intent formula works?

Earlier experiments used mock servers I wrote. This one uses **the real servers and data of the MCPMark benchmark**
(eval-sys/mcpmark) with the production capture in front of them, and **programmatic ground truth** for both intent
(the task text) and outcome (MCPMark's `verify.py` on the final server state).

## Setup

| piece | what |
|---|---|
| servers | `@modelcontextprotocol/server-filesystem@2025.12.18` (stdio, 14 tools) and `postgres-mcp==0.3.0` (stdio, 9 tools), unmodified |
| data | MCPMark states: 10 filesystem folders (papers, legal docs, student DB, repos …) and 5 Postgres DBs (chinook, dvdrental, employees, lego, sports), mock data, fresh copy per task |
| capture | `python -m mcp_capture stdio --sink postgresql://… --level 3 --actor <session> -- <server cmd>` (see `/capture`) |
| users | 50 MCPMark tasks (all easy + 2 standard per category); the task text is the user's message |
| assistants | same 50 tasks twice: Sonnet (46/50 pass, $8.66) and Haiku (36/50 pass, $2.33) → 100 sessions, 82 pass |
| captured | 1,867 events, 1,327 tool calls, 2.28 M tokens of arguments+results, 9,606 PII redactions |

The intent formulas read **only the capture database** (`infer.py`): no transcript, no task text, no assistant reply.
The sandbox path, which contains the task id, is masked before the formulas see it.

Scoring (`evaluate.py`): a blind judge (Opus) gets the task description and all 7 reconstructions shuffled, lists the
task's concrete requirements, and marks which each reconstruction recovered (requirement recall) plus a 0–3 score.
Outcome predictions are scored against `verify.py`.

```
python run.py                      # Sonnet cohort      COHORT=haiku MODEL=claude-haiku-5-5 python run.py
python infer.py && python evaluate.py && python stats.py
```

## Results: intent

| formula | captured fields it needs | requirement recall | right task (score ≥2) | specific (score 3) | LLM cost / session |
|---|---|---|---|---|---|
| I1 names | tool names only | 2% | 0% | 0% | $0.007 |
| I2 args | + arguments | 57% | 99% | 51% | $0.013 |
| I3 full | + results | 57% | 100% | 58% | $0.026 |
| **I4 effects** | **writes in full, reads abbreviated** | **63%** | 99% | 67% | **$0.014** |
| I5 steps (IntentMiner-style) | names+args+results | 40% | 89% | 24% | $0.028 |
| I6 goal recognition | + tool catalog | 61% | 100% | 69% | $0.032 |
| I7 goal rec. over effects | catalog + I4 view (added after round 1) | 58% | 98% | 58% | $0.020 |

Paired bootstrap (`runs/stats.md`): I4 beats I1, I2, I3, I5, I7 (all p ≤ 0.003); I4 vs I6 is a tie (+2.1%, CI −1.2…+5.4)
at less than half the cost. Adding results to arguments did not help (I3 vs I2: +0.5%, not significant).
Round 1 (6 formulas, independent judge pass, `runs/results_round1.md`) gave the same ranking within ±2 points.

Stable across slices (`runs/results.md`): filesystem 63% / postgres 62% for I4; Sonnet vs Haiku sessions 63% / 63%;
passed vs failed sessions 62% / 65%.

**What this means**

1. **Arguments are the field that matters.** Names alone recover nothing specific (2%). Adding arguments jumps to 57%
   and the right task in 99% of sessions. This is why the capture stores `gen_ai.tool.call.arguments` (opt-in in OTel).
2. **The writes are the intent.** Showing the state-changing calls in full and the reads only briefly beats showing
   everything (+5.5 points over I3). Reads are the assistant's exploration; writes are what the user asked for.
   Classifying a call as a write is a cheap rule (tool name, or a non-SELECT SQL statement).
3. **Results add almost nothing for intent** (I3 ≈ I2), so for intent alone, capture level 1–2 (args, no results) is enough,
   which is the privacy-friendly choice. Results are still needed for outcome and for product analytics.
4. **Per-step labelling hurts** (I5, 40%): summarising each step first loses the concrete values (file names, IDs, numbers)
   that the requirements consist of.
5. **The ceiling is ~60–65%.** The missing part is mostly constraints that leave no trace in a call: formatting rules,
   "don't touch X", the exact wording of a report the agent then wrote differently. Failed sessions are not harder to
   read (65%), because the agent's attempt still shows what it was trying to do. What a failed session hides is *why* it failed.

## Results: outcome (did the user get what they asked for?)

| predictor | balanced acc | AUC |
|---|---|---|
| I2 args (LLM judges success from the trace) | 61% | 0.66 |
| I3 full | 60% | 0.65 |
| fewer calls (no LLM) | 66% | 0.65 |
| logistic on 7 cheap features, leave-one-out | 53% | 0.57 |
| no error in session | 53% | 0.54 |

Outcome is **much harder than intent** from server-side logs. 18 of the 100 sessions failed, mostly silently: a missing
trailing newline, a wrong rounding, one column off. Every call succeeded and the trace looks clean. The best signal is weak
(AUC ≈ 0.65) and a simple call count does as well as an LLM. Server-side telemetry tells you **what users want** far better
than **whether they got it**. Outcome needs another source: a later correction in the same session or a re-run.

## What the capture database shows on its own (no LLM)

| tool | calls | avg ms | p95 ms | arg tokens | result tokens | error % |
|---|---|---|---|---|---|---|
| filesystem read_text_file | 307 | 3.0 | 8.5 | 72 | 3,483 | 1.3 |
| postgres execute_sql | 254 | 207.9 | 795.5 | 190 | 1,084 | 0 |
| filesystem create_directory | 199 | 1.5 | 2.5 | 64 | 63 | **37.7** |
| filesystem read_multiple_files | 51 | 8.0 | 24.5 | 998 | 10,535 | 0 |

`create_directory` fails 38% of the time with "Parent directory does not exist". That is 75 errors from 8 sessions,
which retry until they create the parents one by one. It shows up from one SQL query over the capture, and it is exactly
what a server owner would fix (create parents, or say so in the tool description). The token columns show where context
budget goes: `read_multiple_files` averages 10.5k result tokens per call.

## Recommended production formula

```
per session (mcp_session_id / actor + 30 min idle gap):
  1. classify calls: write = state-changing tool or non-read SQL; read = everything else
  2. render writes with full arguments, reads as tool + short args (I4)
  3. one LLM call → {intent, requirements[]}               ≈ $0.014 / session with a mid-size model
  4. population layer: cluster intents across sessions (as in Exp. 2/3) → what users want, how often
  outcome: keep as a weak signal (call count, retries, errors); do not trust it per session
```

Limits: 100 sessions, single-request tasks (no multi-turn users), two servers, one judge model. The assistants are LLM
agents doing benchmark tasks, not real users.
