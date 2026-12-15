# Which requirements survived the trace?

The new approach does not establish an improvement over I6. In the exploratory revision it recovered one fewer requirement and added eight fewer unsupported claims. Those counts are sensitive to the judge. In particular, a tool may reveal context from the preceding conversation that the current user message leaves implicit.

## Replaying the stricter decision policy

The single-goal counts below describe the earlier ranking rule. The current `--revised` replay applies the stricter decision policy to the same saved proposals. It gives **0 likely goals in 11 turns**. Eight traces tied, two had no successful step unique to the leading goal and one had only a single call. The possible-requirement scores are unchanged. Accuracy among accepted predictions cannot be estimated with zero accepted cases. This pilot should not be used to tune and validate the rule on the same sample.

## Design

For each of 11 mock services we selected one tool-visible turn by minimum SHA-256 of the stream/turn key with seed 71. We supplied known turn boundaries and identical tools, arguments and error flags to both arms. We withheld results, earlier conversation, original messages and reference labels. These are simulated calls with recorded arguments, not an exact replay of redacted level 1 capture. The original 190-session benchmark used different tasks, inputs, models and scoring criteria.

Two separate ChatGPT agent contexts received only their assigned prompts, one batch of 11 per arm. The original I6 prompt is A. B requested alternative plans and possible claims with evidence. Each response was required to follow the per-case schema. We replay the new answers through the actual proposal validator and sequential ranker. This does not benchmark the configured Claude API or its response parsing. No fresh inference tokens, API cost or production latency are available from these archived answers.

The reference was written from the 11 user messages before reading their predictions. There are 53 numbered requirements in [pilot_truth.json](pilot_truth.json). A third model context saw the messages, frozen references and X/Y lists. The order was flipped using the low bit of the case hash. Labels were hidden, though style can reveal the method. The evaluator counted a requirement once, split mixed claims and listed extra concrete requests, including unrequested implementation steps. A request for a review can be recognizable without recovering the user’s constraints. Hedging a specific extra claim does not erase it.

The comparison scores I6's requirements array against the new possible requirements, including turns where the ranker abstained. It does not grade the prose summary, user authorization, rank correctness or task completion. Extra means unsupported by that user message. It need not be false about the system. Earlier messages may resolve some extras. A single model reviewer cannot settle these borderline cases.

## First pass

The first instruction to omit identifiers suppressed useful object references. The generator also converted too many intermediate operations into requested work.

| Server | Reference | I6 hits | I6 extra | New hits | New extra | Single goal shown |
|---|---:|---:|---:|---:|---:|---|
| airbnb | 5 | 5 | 3 | 4 | 2 | no |
| filesystem | 3 | 2 | 5 | 1 | 4 | no |
| github | 6 | 3 | 2 | 0 | 4 | no |
| linear | 5 | 0 | 1 | 1 | 1 | no |
| postgres | 5 | 0 | 8 | 1 | 10 | no |
| sentry | 3 | 1 | 4 | 0 | 3 | no |
| stripe | 6 | 1 | 5 | 0 | 3 | no |
| atlassian | 4 | 3 | 12 | 2 | 9 | no |
| slack | 6 | 0 | 3 | 0 | 2 | no |
| brave | 4 | 3 | 7 | 2 | 7 | no |
| gcal | 6 | 5 | 5 | 3 | 6 | no |

- I6 matched 23/53 with 55 extra. Precision 29.5%, recall 43.4%, F1 35.1%.
- New matched 14/53 with 51 extra. Precision 21.5%, recall 26.4%, F1 23.7%.
- Valid proposals 11/11. A single goal was shown on 0/11 turns.
- New minus I6 precision -7.9 pp [-17.7, -0.5].
- New minus I6 recall -17.0 pp [-30.2, -3.6].
- New minus I6 F1 -11.4 pp [-21.8, -2.0].

## Exploratory revision

C preserves non-sensitive task references and asks for common claims across the alternatives. The same proposal agent and evaluator revisited the sample after the initial results. The revision was scored separately and the original I6 grades were retained. This comparison is for development only. The revised prompt is the one implemented in the experimental command.

| Server | Reference | I6 hits | I6 extra | New hits | New extra | Single goal shown |
|---|---:|---:|---:|---:|---:|---|
| airbnb | 5 | 5 | 3 | 5 | 3 | no |
| filesystem | 3 | 2 | 5 | 1 | 5 | yes |
| github | 6 | 3 | 2 | 2 | 3 | no |
| linear | 5 | 0 | 1 | 1 | 1 | no |
| postgres | 5 | 0 | 8 | 1 | 4 | no |
| sentry | 3 | 1 | 4 | 1 | 2 | no |
| stripe | 6 | 1 | 5 | 1 | 3 | no |
| atlassian | 4 | 3 | 12 | 3 | 11 | yes |
| slack | 6 | 0 | 3 | 0 | 1 | no |
| brave | 4 | 3 | 7 | 3 | 8 | no |
| gcal | 6 | 5 | 5 | 4 | 6 | yes |

- I6 matched 23/53 with 55 extra. Precision 29.5%, recall 43.4%, F1 35.1%.
- New matched 22/53 with 47 extra. Precision 31.9%, recall 41.5%, F1 36.1%.
- Valid proposals 11/11. A single goal was shown on 3/11 turns.
- New minus I6 precision +2.4 pp [-4.2, +10.8].
- New minus I6 recall -1.9 pp [-10.0, +6.1].
- New minus I6 F1 +1.0 pp [-6.2, +8.5].

## Read the failures

- Linear showed the due date update for WEB-215. The user also requested moving two issues between cycles. Those moves did not appear in the calls. Both arms missed them.
- The Slack trace shows an agenda search. Both missed the reminder and pin request. The trace alone does not identify why someone searched for an agenda.
- For the lodging request the tool included a year and an adult guest count. Those are valid execution parameters. Neither was explicit in the original message.

Intervals are paired percentile bootstrap intervals across 11 sampled turns, 10,000 draws, seed 71. They omit prompt selection, generation and judging variance. The pilot is a diagnostic, with one case per service. It cannot establish product performance.

Run `python experiments/intent_lab/pilot.py` and repeat with `--revised` to replay the stored outputs and scores. To reproduce the prompt packets use `--pack DIR`. Isolate the A, B and C files from each other and keep refs.json private to the evaluator. `--mask FILE` recreates paired lists. [Outputs](pilot_outputs.json), [initial grades](pilot_grades.json) and [revision grades](pilot_revision.json) are available for inspection.
