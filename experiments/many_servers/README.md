# Experiment 5: intent recovery on 11 real MCP servers

**Overall: from the capture alone, the best formula (I6, goal recognition with the tool catalog) recovers 60% of the
concrete requirements in a user's request and identifies the right task in 91% of sessions (average over 11 servers).**

## Setup

Nine more official / widely used MCP servers, unmodified, each on its own fresh copy of invented mock data
(`setup_data.py`), behind `mcp-capture` (tenant `many`, Postgres):

| server | package | mock data |
|---|---|---|
| sqlite | `mcp-server-sqlite` (with `mcp<2`) | outdoor-gear shop: 60 customers, 20 products, 300 orders, reviews |
| git | `mcp-server-git` | 20-commit Python repo, 4 authors, tags, feature branch, uncommitted change |
| memory | `@modelcontextprotocol/server-memory@2.2.3` | team / CRM knowledge graph |
| playwright | `@playwright/mcp@0.0.86` (headless Chromium) | local static store website |
| fetch | `mcp-server-fetch` | same local website |
| time | `mcp-server-time` | none (time zones) |
| excel | `excel-mcp-server` | finance.xlsx: budget, headcount, vendors |
| duckdb | `mcp-server-motherduck` | SaaS analytics: users, events, subscriptions |
| redis | `redis-mcp-server@0.5.1` (own redis-server per task) | sessions, leaderboard, stock, email queue, flags |

Plus the 100 MCPMark sessions of Experiment 4 (filesystem, postgres). 190 sessions in all.

Tasks: Opus wrote 10 realistic requests per server from the data description and tool list (`gen_tasks.py`, 2 of 10 in
Hebrew; lookups, analyses, changes). Sonnet did each one through the real server (`run.py`, $2.4 total). The seven
formulas of Experiment 4 read only the capture DB; a blind Opus judge compares each to the request text (`score.py`).

Setup bug found and fixed: the DuckDB file was first built with a newer DuckDB (2.0) than the server ships (1.5), so
every call failed. The capture made it visible at once (all calls returning the same IO error); the file is now built
with the server's own DuckDB and those 10 tasks were rerun.

## Results (`results.md`)

| server | I1 names | I2 args | I3 + results | I4 effects | **I6 goal rec.** | right task (I6) |
|---|---|---|---|---|---|---|
| duckdb | 0% | 77% | 73% | 57% | 77% | 90% |
| excel | 3% | 61% | 63% | 60% | 68% | 90% |
| fetch | 0% | 26% | 33% | 30% | 39% | 80% |
| filesystem (MCPMark) | 3% | 59% | 60% | 63% | 64% | 97% |
| git | 9% | 33% | 40% | 33% | 42% | 80% |
| memory | 9% | 45% | 61% | 50% | 70% | 100% |
| playwright | 1% | 35% | 49% | 33% | 48% | 80% |
| postgres (MCPMark) | 2% | 53% | 53% | 62% | 55% | 98% |
| redis | 10% | 50% | 54% | 50% | 57% | 90% |
| sqlite | 0% | 68% | 67% | 64% | 70% | 90% |
| time | 3% | 67% | 67% | 67% | 68% | 100% |
| **average over servers** | **4%** | **52%** | **56%** | **52%** | **60%** | **91%** |
| average over 190 sessions | 3% | 54% | 57% | 56% | 60% | 94% |

What changed from Experiment 4:

* **I6 is the best general formula** (60%), not I4. MCPMark tasks all change state, so the writes are the request.
  Here most tasks are lookups, and I4 abbreviates the reads, which hides the arguments that carry the intent.
  I4 stays best on postgres, where every session writes.
* A switch "I4 if the session wrote, else I6" (ADAPT, chosen after seeing these results) does not beat I6 (59%).
  It fails on playwright, where every click counts as a write but the page reads carry the intent.
* **What is recoverable depends on the server.** Query servers (duckdb, sqlite, excel, time) expose the request in the
  arguments: 68–77%. Browsing servers (fetch, playwright) and git expose only *where* the user looked: 39–48%.
* **What is never recoverable** is what never reaches the server: output format ("a markdown table with columns …",
  "sorted by price", "keep it short"), the reason ("I'm thinking of applying"), and the final judgement asked of the
  assistant. Example (fetch.03): the true request asks for a sorted table with flags; the logs show 20 page fetches,
  and I6 recovers "extract every product's details", 20% of the requirements but the right task.

Limits: 10 tasks per new server written by a model, one assistant model, single-message requests. Per-server numbers on
10 sessions have wide error bars (one session moves a row by up to 10 points); the averages are the robust figures.
