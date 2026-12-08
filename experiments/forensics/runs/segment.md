# Turn segmentation of stateless MCP call streams

95 conversations, 664 server-logged calls, 151 true user-turn boundaries between calls (only turns that produced calls count; a turn answered without tools is invisible).

| formula | needs | precision | recall | F1 | Pk (lower=better) | WindowDiff | exact #turns |
|---|---|---|---|---|---|---|---|
| T1 idle gap > 30 min | timestamps | 0% | 0% | 0.00 | 0.36 | 0.36 | 17% |
| T1 idle gap > 60 s | timestamps | 0% | 0% | 0.00 | 0.36 | 0.36 | 17% |
| T1 idle gap > 10 s | timestamps | 100% | 60% | 0.75 | 0.13 | 0.13 | 51% |
| T1 idle gap > 3 s | timestamps | 96% | 100% | 0.98 | 0.01 | 0.02 | 94% |
| T2 log-gap mixture (threshold 0.1 s, no labels) | timestamps | 42% | 100% | 0.59 | 0.42 | 0.49 | 22% |
| T2' burst-aware mixture: drop parallel calls (<0.5 s) first (threshold 3.0 s, no labels) | timestamps | 96% | 100% | 0.98 | 0.01 | 0.02 | 94% |
| C1 argument provenance: any never-seen value | args + results | 29% | 60% | 0.39 | 0.51 | 0.58 | 25% |
| C1 provenance: >=50% values never seen | args + results | 26% | 45% | 0.33 | 0.51 | 0.55 | 23% |
| C1' entity provenance: a never-seen entity (id/name/email) | args + results | 29% | 60% | 0.39 | 0.51 | 0.57 | 21% |
| C2 lexical shift > 0.8 | args | 37% | 61% | 0.46 | 0.43 | 0.47 | 26% |
| C3 restart (discovery after write) or repeat | tool names + args | 32% | 7% | 0.12 | 0.36 | 0.36 | 20% |
| J logistic: time + content (LOSO) | timestamps + args + results | 99% | 100% | 1.00 | 0.00 | 0.00 | 99% |
| J- logistic: content only, no time (LOSO) | args + results | 60% | 40% | 0.48 | 0.30 | 0.31 | 31% |
| stress: T2 mixture, slow agent (threshold 6 s) | timestamps | 38% | 100% | 0.55 | 0.46 | 0.58 | 17% |
| stress: J time + content, slow agent | timestamps + args + results | 82% | 73% | 0.77 | 0.15 | 0.16 | 54% |

P(new user turn | signal) on the real data:

| signal | P(boundary) | n |
|---|---|---|
| no signal (base rate) | 27% | 569 |
| a never-seen argument value | 29% | 313 |
| all argument values already seen | 24% | 256 |
| a never-seen ENTITY (id/name/email/path) | 29% | 309 |
| no new entity | 23% | 260 |
| parallel burst (gap < 0.5 s) | 0% | 284 |
| discovery tool right after a write | 35% | 20 |
| exact repeat of an earlier call | 27% | 15 |
| previous call errored | 27% | 26 |
