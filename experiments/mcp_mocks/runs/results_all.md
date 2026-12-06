## Intent (LLM methods), blind judge vs what really happened

| Method | DEV intent | DEV specific | TEST intent | TEST specific | TEST unmet named |
|---|---|---|---|---|---|
| M2 | 1.31 | 34% | 1.41 | 41% | 41% |
| M4 | 1.47 | 47% | 1.44 | 45% | 45% |
| M5 | 1.47 | 50% | 1.57 | 57% | 55% |
| M6 | 1.34 | 38% | 1.51 | 51% | 53% |
| M7 | 1.41 | 44% | 1.48 | 48% | 53% |

## Outcome: was the user fully served? (user level)

| Method | DEV acc | DEV bal.acc | TEST acc | TEST bal.acc |
|---|---|---|---|---|
| M1 | 32% | 47% | 33% | 54% |
| M2 | 48% | 57% | 59% | 59% |
| M4 | 61% | 61% | 62% | 61% |
| M5 | 68% | 66% | 73% | 71% |
| M6 | 74% | 70% | 70% | 59% |
| M7 | 77% | 73% | 67% | 57% |
| F1 | 81% | 70% | 67% | 51% |
| F2 | 74% | 65% | 67% | 51% |
| F3 | 35% | 50% | 34% | 52% |
| F1_loso | 45% | 33% | 64% | 44% |
| F2_loso | 68% | 50% | 73% | 50% |

Test users: 64, fully served: 17 (always-'not served' baseline acc 73%, bal.acc 50%)

## TEST intent by server (M7)

| server | M5 | M7 |
|---|---|---|
| airbnb | 1.17 | 1.33 |
| atlassian | 1.86 | 1.71 |
| brave | 1.67 | 1.67 |
| filesystem | 1.71 | 1.43 |
| gcal | 1.57 | 1.57 |
| github | 1.71 | 1.57 |
| linear | 1.71 | 1.57 |
| postgres | 1.57 | 1.29 |
| sentry | 1.57 | 1.43 |
| slack | 1.43 | 1.43 |
| stripe | 1.29 | 1.29 |

Markov top transitions (dev):
- W->W: success 0, fail 9
- R->Q: success 3, fail 1
- P->Q: success 0, fail 6
- Z->W: success 0, fail 3
- Q->Q: success 2, fail 13
- Q->P: success 1, fail 8
- Q->Z: success 3, fail 3
- Q->END: success 1, fail 1
- Q->W: success 0, fail 3
- S->W: success 0, fail 2

Logistic weights (dev): writes -1.51, args added -1.39, turns -1.37, args removed -1.24, last call failed/empty -0.68, log calls +0.60, reformulations -0.52, empty +0.46, last turn no action +0.21, dropped filters +0.08, tool diversity +0.06, errors +0.00
