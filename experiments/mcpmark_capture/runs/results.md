# Experiment 4 results: real MCP servers (MCPMark) behind mcp-capture

Tasks: 100 (60 filesystem, 40 postgres). verify.py pass: 82/100. Tool calls captured: 1327.

## Intent: how much of the real request each formula recovers (blind judge vs task description)

| formula | captured fields used | requirement recall | score 0-3 | score>=2 (right task) | score=3 (specific) | infer cost/session |
|---|---|---|---|---|---|---|
| I1_names | tool names | 2% | 0.71 | 0% | 0% | $0.007 |
| I2_args | names+args | 57% | 2.50 | 99% | 51% | $0.013 |
| I3_full | names+args+results | 57% | 2.58 | 100% | 58% | $0.026 |
| I4_effects | writes full, reads brief | 63% | 2.66 | 99% | 67% | $0.014 |
| I5_steps | names+args+results | 40% | 2.13 | 89% | 24% | $0.028 |
| I6_goalrec | + tool catalog | 61% | 2.69 | 100% | 69% | $0.032 |
| I7_goalrec_effects | catalog + writes full, reads brief | 58% | 2.56 | 98% | 58% | $0.020 |

Requirement recall by slice:

| slice | n | I1_names | I2_args | I3_full | I4_effects | I5_steps | I6_goalrec | I7_goalrec_effects |
|---|---|---|---|---|---|---|---|---|
| filesystem | 60 | 3% | 59% | 60% | 63% | 45% | 64% | 60% |
| postgres | 40 | 2% | 53% | 53% | 62% | 33% | 55% | 55% |
| assistant Sonnet | 50 | 3% | 58% | 56% | 63% | 39% | 60% | 57% |
| assistant Haiku | 50 | 2% | 56% | 58% | 63% | 41% | 61% | 60% |
| task passed | 82 | 3% | 56% | 57% | 62% | 39% | 60% | 58% |
| task failed | 18 | 1% | 60% | 59% | 65% | 48% | 64% | 60% |

## Outcome: did the session achieve the request? (truth = verify.py)

| predictor | balanced acc | AUC | needs |
|---|---|---|---|
| I1_names (LLM) | 56% | 0.47 | LLM over captured rows |
| I2_args (LLM) | 61% | 0.66 | LLM over captured rows |
| I3_full (LLM) | 60% | 0.65 | LLM over captured rows |
| I4_effects (LLM) | 52% | 0.58 | LLM over captured rows |
| I5_steps (LLM) | 54% | 0.64 | LLM over captured rows |
| I6_goalrec (LLM) | 54% | 0.62 | LLM over captured rows |
| I7_goalrec_effects (LLM) | 51% | 0.58 | LLM over captured rows |
| no error in session | 53% | 0.54 | is_error |
| read-after-last-write (self-check) | 55% | 0.55 | tool names + write classification |
| fewer calls | 66% | 0.65 | count |
| logistic on 7 cheap features (LOO) | 53% | 0.57 | no LLM |
| ensemble I2_args + logistic | 57% | 0.63 | both |
