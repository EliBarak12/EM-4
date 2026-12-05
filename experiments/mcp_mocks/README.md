# Experiment 2: reverse intent on mocks of 4 real MCP servers

Question: **from arguments (and only what the server sees), how much of the user's real intent can we recover?**
And how does that compare with **what really happened** in the conversation?

Rule: same as experiment 1. No extra schema fields, no feedback tool.

## What was mocked
Four MCP servers this session is connected to. Each mock keeps the real tool names and parameter names, with fake data:

| Server | Tools mocked |
|---|---|
| Gmail | search_threads, get_thread, get_message, download_gmail_attachment, create_draft, send_message, reply, forward, list_labels, create_label, label_thread, trash_thread |
| Agents-shop | search_products, get_product, check_size_availability, check_price, find_reviews, find_similar, add_to_cart, view_cart, remove_from_cart, love_item, list_categories, set_my_sizes |
| Notion | notion-search, -fetch, -create-pages, -update-page, -query-data-sources, -create-comment, -get-comments, -get-users, -move-pages, -duplicate-page, -calendar-list-events, -calendar-create-events |
| Salary survey | get_salary, compare_salaries, get_distribution, get_equity_grant, list_filters, about_survey (real Hebrew enums) |

Descriptions are shortened, and state is kept per caller token.

**The integration is one line** (`capture.py`, SDK middleware; tool schemas don't change):
```python
server.middleware.append(IntentCapture("logs/calls.jsonl", server="gmail"))
```

## Run
```bash
python serve.py gmail 8781 & python serve.py shop 8782 & python serve.py notion 8783 & python serve.py salary 8784 &
python run_agents.py          # 32 users, real agents (Haiku user, Sonnet assistant), $3.29
python infer.py               # M1-M6 from logs only
python reality.py             # ground truth: what really happened, read from the transcripts
python evaluate.py            # blind judge, methods shuffled -> runs/results.md
```

## Results (32 users, 33 goals, 181 tool calls, one run)

| Method | What it reads | Intent (0-2) | Specific need | Outcome = real | Served vs not | Unmet need named |
|---|---|---|---|---|---|---|
| M1 dashboard | most specific tool | 0.09 | 0% | 27% | 30% | 0% |
| M3 | tool names + timing | 0.88 | 0% | 33% | 33% | 0% |
| **M2** | **+ arguments** | **1.33** | **36%** | 42% | 42% | 13% |
| M4 | + results | 1.45 | 52% | 45% | 48% | 39% |
| M5 | + signals, goal recognition | 1.45 | 52% | 55% | 58% | 48% |
| **M6** | M5's data, **all users of the server at once** | 1.42 | 48% | 52% | **67%** | **65%** |

M6's clusters of unmet demand, checked against the needs that really went unmet: Gmail 4/6, Notion 3/4, salary 5/6,
shop 3/7. That is 15 of 23 real unmet needs covered; 6 of the 22 reported clusters were spurious.

Intent score by server (M5): Gmail 1.67, Notion 1.62, salary 1.25, shop 1.25.

## Findings

1. **Arguments are the single biggest step.** Going from tool names to arguments (M3 → M2) moves the intent score
   from 0.88 to 1.33, and the share of goals where the specific need was found from 0% to 36%. Tool names alone never
   found a specific need.

2. **Arguments are the intent *projected onto the schema*. The part that doesn't fit the schema is lost before it reaches the server.**
   The agent translates the user's words into whatever the tools accept:
   - "What does **Google Israel** pay?" → `company_type=foreign, company_size=5000+`
   - "Israel vs **Berlin**" → `location="office abroad"`
   - "PM salary **trend 2024→2026**" → a plain `get_salary(role=PM)`. It looks like a normal, served request.

   So **schemas with free text leak the most intent** (Gmail queries, email bodies, label names, page titles: Gmail
   scored highest). **Enum-only schemas leak the least** (salary scored lowest).

3. **Workarounds give the intent away, mostly through free-text arguments the agent writes.**
   - snooze → `create_label("Follow up Monday")`
   - price alert → `check_price` then `love_item`
   - teammate reminder → calendar event + comment
   - Google pay → the proxy filter "foreign 5000+"

   M5 and M6 decoded these. M2 (arguments only) described the actions literally.

4. **Single-user methods can't tell "served" from "gave up" well (42-58%). The population view can (67%).**
   One dead end is ambiguous. The same dead end across users (label-then-trash, `love_item` after `check_price`,
   dropped filters) gets a meaning. M6 named the unmet part in 65% of really-unmet goals, against 48% for M5.

5. **What was designed is not what happened.** Of 7 goals designed as "no tool for this", 6 ended as *partial*. The
   agent always found something to do: a label, a draft, a proxy filter. Of 14 "fully servable" goals, 5 ended partial.
   Ground truth must come from the real conversation, and so must any benchmark of this product.

6. **Invisible demand.**
   - S06 ("track my order") made **zero** calls: the agent saw no order tool and answered by itself.
   - P08 (trend) looked fully served.

   Demand that doesn't fit the catalog is partly invisible to any server-side method. Only the population gaps
   (M6) hint at it.

7. **Results can mislead.** In N04 ("export OKRs as PDF"), the page content mentioned that a KR changed, so M5/M6
   decided the user was investigating that edit (score 0). M2, which saw no results, was closer. Results help on
   average (+0.12) but can pull the inference toward whatever was interesting in the data.

## The formula that came out of it

```
intent(user, task) ≈ argmax_G  P(G) · P(args | G) · P(results-driven moves | G) · P(sequence signals | G)
                                 └ population prior: what this pattern means across all users (M6)
```
In practice, per server:
1. **Capture:** one middleware line. Log the token hash, tool, arguments, result, error and time.
2. **Turns and tasks:** split into turns by time bursts (calls under 1 s apart = one agent turn). Start a new task
   when the object changes (thread, product, page, filter group).
3. **Read arguments first.** Free-text arguments (queries, bodies, names, titles) state the goal directly. For enums,
   watch for **proxy values** and **dropped filters**.
4. **Gap signals:**
   - dead ends: a read with no write after it
   - workarounds: a write that only approximates something
   - retries with changed arguments
   - empty results
   - filters the server dropped
5. **Population pass (M6)** over all users of the server, to give the ambiguous patterns a meaning and count them →
   the report of unmet demand for the MCP owner.

Limits: one run, small n, mocks, and Claude models act as users, assistant and judge. Treat the numbers as
direction, not precision.
