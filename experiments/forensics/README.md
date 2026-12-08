# Forensics: what more can be inferred from a stateless MCP call stream?

Many MCP servers are stateless: they see calls, not conversations. This experiment asks what else the order, timing,
arguments and results reveal: **where the user sent a new message, what each message said, which model runs the client,
and where sessions get stuck**. Every claim is scored against ground truth.

Data:
* **Turns**: the 95 multi-turn conversations of Experiment 3 (664 server-logged calls, 246 user messages that led to
  tool calls, 151 boundaries between calls). Truth = the assistant's Claude Code session files, which hold the timestamp
  and text of each user message (`truth.py` → `runs/streams.json`).
* **Fingerprinting / process mining**: the 100 Experiment 4 sessions on the real MCPMark servers, read from the
  `mcp-capture` Postgres DB (truth = which model ran it, and `verify.py`).

## Formulas used (from the literature)

| question | formula | source |
|---|---|---|
| where does a new session / message start? | fixed inactivity timeout (30 min web standard; ~1 h for user sessions) | Catledge & Pitkow 1995; [Halfaker et al. 2015](https://arxiv.org/abs/1411.2878v2) |
| same, without labels | 2-Gaussian mixture on log(gap), cut where both components are equally likely | [Halfaker et al.](https://arxiv.org/pdf/1411.2878); [Microsoft WWW 2017](https://microsoft.com/en-us/research/wp-content/uploads/2017/04/WWW2017.pdf) |
| same, timeouts are weak alone | classifier over time + lexical features of consecutive actions | [Jones & Klinkner, CIKM 2008](https://dmice.ohsu.edu/bedricks/courses/cs606-ir/papers/jones_2008.pdf) |
| online version | Bayesian online change-point detection, run-length posterior with hazard H(τ) | [Adams & MacKay 2007](https://arxiv.org/abs/0710.3742) |
| how good is a segmentation? | Pk, WindowDiff | Beeferman 1999; [Pevzner & Hearst 2002](https://bebop.berkeley.edu/papers/pevzner-01.pdf) |
| what process do sessions follow? | Heuristics Miner dependency (\|a>b\|−\|b>a\|)/(\|a>b\|+\|b>a\|+1), loop measure \|a>a\|/(\|a>a\|+1) | [Weijters et al.; streaming HM](https://arxiv.org/pdf/1212.6383) |
| which model / agent is it? | timing + action-trace fingerprinting | [LLM traffic fingerprinting](https://arxiv.org/pdf/2510.07176), [agent UI-trace fingerprinting](https://arxiv.org/pdf/2605.14786) |
| is this the same user as before? | Fellegi–Sunter match weight Σ log(m/u) over agreeing fields | [ABS record linkage](https://www.abs.gov.au/ausstats/abs@.nsf/Lookup/3302.0.55.004Chapter292011-2012) |
| where is the user? | hour-of-day activity profile vs time-zone baselines | [Twitter home-location work](https://arxiv.org/pdf/1403.2345) |
| new (ours) | **argument provenance**: an entity value never seen earlier in the stream (not in any argument or result) cannot have been derived by the assistant, so it came from the user | — |

## 1. Where did the user send a new message? (`segment.py` → `runs/segment.md`)

| formula | needs | F1 | Pk | exact #turns |
|---|---|---|---|---|
| idle gap > 30 min / 60 s (classic session timeout) | time | 0.00 | 0.36 | 17% |
| idle gap > 10 s | time | 0.75 | 0.13 | 51% |
| log-gap mixture, no labels | time | 0.59 | 0.42 | 22% |
| **burst-aware mixture**: drop parallel calls (<0.5 s), then mixture; no labels | time | **0.98** | **0.01** | **94%** |
| argument provenance (a never-seen entity) | args + results | 0.39 | 0.51 | 21% |
| lexical shift of arguments | args | 0.46 | 0.43 | 26% |
| logistic, time + content, leave-one-conversation-out | all | 1.00 | 0.00 | 99% |
| logistic, content only (no time) | args + results | 0.48 | 0.30 | 31% |
| **stress** (agent thinks log-normal median 8 s): mixture | time | 0.55 | 0.46 | 17% |
| **stress**: logistic time + content | all | 0.77 | 0.15 | 54% |

* **The session timeout used by web analytics fails completely** (0.00). Turns are seconds apart, not minutes.
* **Order and timing decide it.** The plain mixture fails because parallel tool calls make a third cluster near 0 s.
  Removing those bursts first gives a label-free threshold (3.0 s here) with F1 0.98. Capture `ts_start`/`ts_end`
  per call with millisecond precision. Without that, turns are not recoverable.
* **Content alone is weak** (F1 ≤ 0.48). Provenance turned out weaker than expected. A user message usually names several
  entities that the assistant then uses across several calls, so "new entity" fires inside turns too
  (P(boundary | new entity) 29% vs 23% base).
* **When time is ambiguous, content rescues part of it**: with a slow-thinking agent, time-only drops to 0.55 and
  time + content gets 0.77.
* Caveat: the users here are LLMs that answer in seconds. Real users read and type, which makes gaps between messages
  longer and segmentation easier. Reasoning models think longer, which makes it harder. The stress row covers that case.

## 2. Reconstruct the user's conversation (`reconstruct.py` → `runs/reconstruct.md`)

The model (Sonnet) gets the call stream and must write the user's messages. A blind judge (Opus) scores each real
message 0–3 against all 7 variants at once.

| variant | shown to the model | boundary F1 | exact #messages | message recovered (≥2) | specific (3) |
|---|---|---|---|---|---|
| R1 | calls + results | 0.30 | 27% | 72% | 26% |
| R2 | + timing | 0.41 | 29% | 67% | 26% |
| R3 | + timing + provenance tags | 0.27 | 22% | 69% | 26% |
| R2s | + timing, slow agent | 0.54 | 38% | 78% | 27% |
| R3s | + timing + provenance, slow agent | 0.46 | 35% | 71% | 25% |
| **R4** | **boundaries from the burst-aware formula, model writes the messages** | **0.98** | **94%** | **86%** | **37%** |
| R4s | same, slow agent | 0.81 | 51% | 88% | 37% |

* **The LLM is bad at finding boundaries on its own**, even with timing printed next to every call (F1 0.3–0.5).
  It reads the content and misses second-scale gaps.
* **Provenance tags did not help the LLM** (−2 to −7 points). Extra annotation is noise to it.
* **Hybrid = best**: the formula segments, the LLM writes. 86–88% of real messages recovered with the request and
  some specifics, 37% with most specifics, and the exact number of messages in 94% of conversations.
* What stays invisible: messages answered without tools ("thanks", "what does that mean?"), and wording, tone and
  constraints that never reach an argument.

## 3. Which model is the client running? (`extra.py` → `runs/extra.md`)

Same 50 MCPMark tasks run by Sonnet and Haiku, leave-one-task-out logistic regression:

| features | per-session accuracy | given both runs of a task, picks the Haiku one |
|---|---|---|
| timing only (gaps, parallelism, duration) | 70% | 84% |
| call style only (calls, tokens, tool mix) | 62% | 84% |

Haiku makes more calls, more parallel calls (15% vs 8%), and fewer writes per call. The server can tell agents apart
without any header. That is useful for product (which clients struggle) and a privacy fact to state in the policy.

## 4. Process mining of call order (`extra.py`)

* Strong paths: `directory_tree → read_multiple_files` (0.93), `read_multiple_files → write_file` (0.94),
  `list_objects → execute_sql` (0.77): the "orient, read, act" pattern.
* After an error the assistant calls **the same tool again 80 of 81 times**. Retry chains are a struggle signal and a
  tool-description fix (see the `create_directory` parent-directory errors in Experiment 4).
* Patterns that go with failed tasks (base failure 18%): starting with `list_allowed_directories` 60% (n=5),
  `write_file → write_file` 42% (n=12), `create_directory → write_file` 50% (n=10). The sample is small: treat these as
  hypotheses to monitor, not as findings.

## What to add to production

1. Keep millisecond `ts_start`/`ts_end` and order per connection (already in `mcp-capture`), and derive
   `gap_prev_ms`, `parallel_burst`, `turn_id` (burst-aware mixture fitted per server) in the sessionizer.
2. Reconstruct per turn, not per session: formula boundaries, then one LLM call per conversation to write the messages.
3. Store derived facts as columns: `turn_id`, `n_turns`, `retry_after_error`, `client_fingerprint` (timing/style
   cluster), `process_variant`.
4. Not tested here (no ground truth in this data): time-zone from hour-of-day, linking the same user across tokens
   (Fellegi–Sunter over client name, timezone, tool mix, entity overlap), BOCPD for online turn detection.
