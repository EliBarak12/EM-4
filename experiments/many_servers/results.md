# Intent recovery across 11 real MCP servers

190 sessions: 90 on 9 servers set up here + 100 MCPMark sessions (filesystem, postgres). Truth = the user's request text, never seen by the formulas. Sessions with no tool call count as 0 (invisible).

| server | sessions | no tool call | I1_names | I2_args | I3_full | I4_effects | I6_goalrec | ADAPT | right task (I6 score>=2) | sessions with a write |
|---|---|---|---|---|---|---|---|---|---|---|
| duckdb | 10 | 0 | 0% | 77% | 73% | 57% | 77% | 77% | 90% | 10% |
| excel | 10 | 0 | 3% | 61% | 63% | 60% | 68% | 68% | 90% | 50% |
| fetch | 10 | 0 | 0% | 26% | 33% | 30% | 39% | 39% | 80% | 0% |
| filesystem (MCPMark) | 60 | 0 | 3% | 59% | 60% | 63% | 64% | 63% | 98% | 100% |
| git | 10 | 0 | 9% | 33% | 40% | 33% | 42% | 42% | 80% | 10% |
| memory | 10 | 0 | 9% | 45% | 61% | 50% | 70% | 71% | 100% | 50% |
| playwright | 10 | 0 | 1% | 35% | 49% | 33% | 48% | 33% | 80% | 100% |
| postgres (MCPMark) | 40 | 0 | 2% | 53% | 53% | 62% | 55% | 62% | 98% | 100% |
| redis | 10 | 0 | 10% | 50% | 54% | 50% | 57% | 47% | 100% | 80% |
| sqlite | 10 | 0 | 0% | 68% | 67% | 64% | 70% | 73% | 90% | 20% |
| time | 10 | 0 | 3% | 67% | 67% | 67% | 68% | 68% | 100% | 0% |
| **average over servers** | | | **4%** | **52%** | **56%** | **52%** | **60%** | **59%** | **91%** | |
| average over sessions | 190 | | 3% | 54% | 57% | 56% | 60% | 60% | 94% | |

ADAPT = I4_effects when the session made a state-changing call, else I6_goalrec (rule chosen after seeing that I4 dropped on these read-heavy servers; not validated on held-out data, and it does not beat I6 overall).

Best single formula per server: duckdb: I2_args, excel: ADAPT, fetch: I6_goalrec, filesystem (MCPMark): I6_goalrec, git: I6_goalrec, memory: ADAPT, playwright: I3_full, postgres (MCPMark): I4_effects, redis: I6_goalrec, sqlite: ADAPT, time: I6_goalrec
