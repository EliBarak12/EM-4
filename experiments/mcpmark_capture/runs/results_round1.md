# Experiment 4 results: real MCP servers (MCPMark) behind mcp-capture

Tasks: 100 (60 filesystem, 40 postgres). verify.py pass: 82/100. Tool calls captured: 1327.

## Intent: how much of the real request each formula recovers (blind judge vs task description)

| formula | captured fields used | requirement recall | score 0-3 | score>=2 (right task) | score=3 (specific) | infer cost/session |
|---|---|---|---|---|---|---|
| I1_names | tool names | 3% | 0.65 | 0% | 0% | $0.007 |
| I2_args | names+args | 58% | 2.51 | 99% | 52% | $0.013 |
| I3_full | names+args+results | 59% | 2.57 | 100% | 57% | $0.026 |
| I4_effects | writes full, reads brief | 65% | 2.65 | 99% | 66% | $0.014 |
| I5_steps | names+args+results | 41% | 2.09 | 88% | 21% | $0.028 |
| I6_goalrec | + tool catalog | 63% | 2.68 | 100% | 68% | $0.032 |

filesystem recall: I1_names 4%, I2_args 60%, I3_full 62%, I4_effects 65%, I5_steps 46%, I6_goalrec 67%

postgres recall: I1_names 2%, I2_args 55%, I3_full 54%, I4_effects 66%, I5_steps 35%, I6_goalrec 57%

## Outcome: did the session achieve the request? (truth = verify.py)

| predictor | balanced acc | AUC | needs |
|---|---|---|---|
| I1_names (LLM) | 56% | 0.47 | LLM over captured rows |
| I2_args (LLM) | 61% | 0.66 | LLM over captured rows |
| I3_full (LLM) | 60% | 0.65 | LLM over captured rows |
| I4_effects (LLM) | 52% | 0.58 | LLM over captured rows |
| I5_steps (LLM) | 54% | 0.64 | LLM over captured rows |
| I6_goalrec (LLM) | 54% | 0.62 | LLM over captured rows |
| no error in session | 53% | 0.54 | is_error |
| read-after-last-write (self-check) | 55% | 0.55 | tool names + write classification |
| fewer calls | 66% | 0.65 | count |
| logistic on 7 cheap features (LOO) | 53% | 0.57 | no LLM |
| ensemble I2_args + logistic | 57% | 0.63 | both |
