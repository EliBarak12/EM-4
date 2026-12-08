# What else the capture reveals (Experiment 4: 100 real MCPMark sessions)

## A. Which model is the client running? (Sonnet vs Haiku, same 50 tasks, leave-one-task-out)

| features | accuracy per session | paired: picks the Haiku run of the two |
|---|---|---|
| timing only | 70% | 84% |
| call style only | 62% | 84% |
| timing + style | 64% | 80% |

Means (Haiku vs Sonnet), log-scaled where noted:

| feature | Haiku | Sonnet |
|---|---|---|
| med_gap | 0.89 | 1.08 |
| p90_gap | 1.77 | 1.59 |
| parallel | 0.15 | 0.08 |
| dur | 2.90 | 2.54 |
| n | 2.33 | 1.98 |
| arg_tok | 4.76 | 4.77 |
| res_tok | 8.25 | 7.95 |
| err | 0.01 | 0.01 |
| distinct | 0.45 | 0.54 |
| multi_read | 0.07 | 0.07 |
| writes | 0.29 | 0.38 |

## B. Process mining of call order

Strongest dependencies (Heuristics Miner, count >= 5):

| a -> b | count | dependency |
|---|---|---|
| read_multiple_files -> write_file | 16 | 0.94 |
| directory_tree -> read_multiple_files | 13 | 0.93 |
| create_directory -> write_file | 10 | 0.91 |
| create_directory -> move_file | 8 | 0.89 |
| create_directory! -> create_directory | 8 | 0.89 |
| directory_tree -> read_text_file | 6 | 0.86 |
| list_schemas -> list_objects | 6 | 0.86 |
| list_directory -> write_file | 5 | 0.83 |
| list_directory -> read_text_file | 5 | 0.83 |
| directory_tree -> list_directory_with_sizes | 5 | 0.83 |
| list_objects -> execute_sql | 11 | 0.77 |
| get_object_details -> execute_sql | 8 | 0.70 |

Self-loops (same tool repeatedly):

| tool | a->a count | loop measure |
|---|---|---|
| read_text_file | 265 | 1.00 |
| execute_sql | 205 | 1.00 |
| create_directory | 106 | 0.99 |
| move_file | 95 | 0.99 |
| list_directory_with_sizes | 88 | 0.99 |
| create_directory! | 67 | 0.99 |
| get_file_info | 55 | 0.98 |
| write_file | 46 | 0.98 |

After an error the assistant called: {'same tool again': 80, 'different tool': 1}


Patterns that go with FAILED tasks (base failure rate 18%; '!' = call returned an error):

| pattern | sessions | failure rate | lift |
|---|---|---|---|
| list_allowed_directories | 5 | 60% | 3.3x |
| create_directory -> write_file | 10 | 50% | 2.8x |
| directory_tree -> read_text_file | 6 | 50% | 2.8x |
| get_file_info -> get_file_info | 7 | 43% | 2.4x |
| write_file -> write_file | 12 | 42% | 2.3x |
| read_multiple_files -> read_multiple_files | 5 | 40% | 2.2x |
| list_directory -> read_multiple_files | 5 | 40% | 2.2x |
| create_directory | 18 | 39% | 2.2x |
| directory_tree -> read_multiple_files | 13 | 38% | 2.1x |
| create_directory! -> create_directory! | 8 | 38% | 2.1x |
