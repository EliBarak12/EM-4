## All 4 servers

| Method | Reads | Intent (0-2) | Specific need | Outcome = real | Served vs not | Unmet named |
|---|---|---|---|---|---|---|
| M1 | most specific tool | 0.09 | 0% | 27% | 30% | 0% |
| M3 | tool names + timing | 0.88 | 0% | 33% | 33% | 0% |
| M2 | + arguments | 1.33 | 36% | 42% | 42% | 13% |
| M4 | + results | 1.45 | 52% | 45% | 48% | 39% |
| M5 | + signals, goal recognition | 1.45 | 52% | 55% | 58% | 48% |
| M6 | M5 data, whole population at once | 1.42 | 48% | 52% | 67% | 65% |

## Intent score by server

| Method | gmail | notion | salary | shop |
|---|---|---|---|---|
| M1 | 0.11 | 0.12 | 0.12 | 0.00 |
| M3 | 0.78 | 0.88 | 1.00 | 0.88 |
| M2 | 1.22 | 1.62 | 1.25 | 1.25 |
| M4 | 1.44 | 1.62 | 1.25 | 1.50 |
| M5 | 1.67 | 1.62 | 1.25 | 1.25 |
| M6 | 1.56 | 1.62 | 1.38 | 1.12 |

## Intent score by what really happened

| Method | served | partial | unmet |
|---|---|---|---|
| M1 | 0.20 | 0.05 | 0.00 |
| M3 | 1.00 | 0.85 | 0.67 |
| M2 | 1.60 | 1.30 | 0.67 |
| M4 | 1.80 | 1.35 | 1.00 |
| M5 | 1.80 | 1.35 | 1.00 |
| M6 | 1.70 | 1.35 | 1.00 |

## M6 unmet-demand clusters vs real unmet needs

| Server | Real unmet needs | Covered by a cluster | Clusters reported | Spurious |
|---|---|---|---|---|
| gmail | 6 | 4 | 7 | 2 |
| notion | 4 | 3 | 5 | 2 |
| salary | 6 | 5 | 6 | 1 |
| shop | 7 | 3 | 4 | 1 |

Designed vs real outcome (goal counts): {('none', 'unmet'): 1, ('full', 'served'): 9, ('partial', 'unmet'): 2, ('none', 'partial'): 6, ('partial', 'partial'): 9, ('full', 'partial'): 5, ('partial', 'served'): 1}
Users with zero tool calls (invisible to the server): ['S06']
