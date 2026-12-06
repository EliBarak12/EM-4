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

---

# Experiment 3: research formulas × 15 MCP servers

**Goal:** take the published formulas for "what did the user want, and did they get it", run them on many real MCP
server roles, and see which ones still work when all you have is the server's own log.

## What was added
- **11 more mocked servers** with the tool names and parameters of real MCP servers:
  GitHub, Slack, Stripe, Postgres, Filesystem, Linear, Google Calendar, Sentry, Brave Search, Airbnb,
  Atlassian (Jira + Confluence). See `specs/catalog.py`.
- **An LLM backend** (`sim_server.py`). Each server answers from a fixed fake world (`specs/<server>.json`), and each
  caller sees the effects of their own earlier writes. Capture is still the same one-line middleware.
- **66 more hidden-goal users** (`scenarios_v2.py`), generated per server: 2 fully servable, 2 partly, 2 not at all.
  That makes **97 users on 15 servers** in total, **664 tool calls**. Agent cost: $3.29 + $12.30.
- **Honest split:**
  - DEV = the 4 hand-built mocks (31 users with calls). Statistical models are trained here.
  - TEST = the 11 new servers (64 users with calls). These servers were never seen during training.
- **Timing:** gaps are now measured as idle time with server latency removed. The LLM backend takes about 10 s per call.

## Formulas tested (`formulas.py`)

| Id | Source | Idea, mapped to MCP logs |
|---|---|---|
| F1 | Hassan, Jones & Klinkner, WSDM 2010, "Beyond DCG" | Markov chain over actions, one chain for success and one for failure. Alphabet: S, Q=search, R=read, W=write, E=error, Z=empty, P=user wrote again, END. Predict by likelihood ratio. |
| F2 | Hassan, White, Dumais & Wang, WSDM 2014, "Struggling or Exploring?" | Struggle features: reformulations (args added/removed/changed), errors, empty results, turns, writes, dead end. Logistic regression. |
| F3 | Good vs bad abandonment (Microsoft Research line of work) | A session that ends without an action counts as "good" if the last turn was short, clean and returned an answer. |
| M5 | Ramírez & Geffner, AAAI 2010, goal recognition | Per-user LLM. Lists candidate goals (including off-catalog ones), then scores P(calls \| G)·P(G). |
| M6 | Anthropic Clio | All users of one server in one pass; clusters of unmet demand. |
| M7 | Baker, Saxe & Tenenbaum, Cognition 2009, inverse planning, with a **population prior** | Candidates and P(G) come from M6's population pass. For each candidate, the LLM scores how likely a rational assistant pursuing G is to produce this exact trace. |

## Results (`runs/results_all.md`)

Intent recovery, scored by a blind judge against what really happened:

| Method | DEV intent (0-2) | DEV specific need | TEST intent | TEST specific need | TEST unmet need named |
|---|---|---|---|---|---|
| M2 (args, no results) | 1.31 | 34% | 1.41 | 41% | 41% |
| M4 (args + results) | 1.47 | 47% | 1.44 | 45% | 45% |
| **M5 goal recognition** | **1.47** | **50%** | **1.57** | **57%** | **55%** |
| M6 population (Clio) | 1.34 | 38% | 1.51 | 51% | 53% |
| M7 inverse planning + population prior | 1.41 | 44% | 1.48 | 48% | 53% |

Was the user fully served? (user level, 17 of 64 test users fully served, so balanced accuracy is the fair number):

| Method | DEV balanced acc | TEST balanced acc |
|---|---|---|
| F1 Markov (Hassan 2010) | 70% | **51%** |
| F2 struggle logit (Hassan 2014) | 65% | **51%** |
| F3 abandonment rule | 50% | 52% |
| F1 / F2 leave-one-server-out | 33% / 50% | 44% / 50% |
| M4 | 61% | 61% |
| **M5** | 66% | **71%** |
| M6 | 70% | 59% |
| M7 | 73% | 57% |
| Majority vote M5+M6+M7 / M5+M7+F2 | 70% / 73% | 58% / 62% |

## Findings

1. **The classic behaviour formulas don't transfer across servers.**
   - The Markov success model and the struggle classifier reach 65-70% on the servers they were trained on, and
     **chance (51%) on new servers**.
   - Abstract action patterns (search, read, write, error) mean different things on Stripe than on Slack.
   - Web-search research could learn them because one product had millions of sessions. An MCP analytics product
     would have to learn them **per server, with volume**.
2. **The search-era signals flip sign for agents.**
   - Many writes predict *failure*: W→W appears 0 times in served sessions and 9 times in failed ones. In
     F2, more writes and more added or removed arguments also go with failure.
   - A human who acts has usually succeeded. An agent writes again when it is **working around** a missing capability
     (double bookings, label-then-trash, a second draft).
   - Repeated searches (Q→Q, 2 vs 13) and a new user turn followed by a search (P→Q, 0 vs 6) also mean struggle, as in
     the web-search papers.
3. **Per-user goal recognition (M5) is the best and most robust method.** It came out first on new servers for both
   intent (57% specific need, 55% unmet need named) and outcome (71% balanced accuracy). The gain comes from reading
   arguments and results under a "which goals, including off-catalog ones, explain this trace?" frame.
4. **A population prior only helps when there is a real population.**
   - M7 and M6 beat M5 on outcome on DEV, which had 8 users per server.
   - They lost on TEST, which had 6 users per server. The prior is built from a few noisy M6 guesses, and those errors
     spread to every user.
   - This matches the vendor tools, which need ≥100 traces before they cluster. **Use per-user M5 first; switch to
     population priors once a server has hundreds of sessions.**
5. **Arguments help, but free text matters less than I claimed in Experiment 2.**
   - Arguments alone (M2) already reach 41% specific need on new servers.
   - The share of free-text arguments per server correlates only weakly with recoverability (r = 0.31 for M2, 0.23 for
     M5).
   - Postgres (100% SQL) is not the easiest server. Airbnb and Stripe (structured arguments, many unservable needs
     such as booking, reviews and disputes) are the hardest.
6. **"Partly served" is the hard case and the common one.** 43 of 77 test goals really ended partial. Intent on those
   is 1.44 (M5), against 1.85 when served. The assistant gets the user something close enough, so the gap only shows
   in the details.
7. **Invisible demand:** 2 of 66 test users made **zero** calls ("remind me Dec 26" on Brave; "leave a review and get my
   deposit back" on Airbnb). The assistant knew from the catalog that it couldn't help. Across both experiments, 3 of
   97 users were invisible to any server-side method.

## Recommendation
1. **Ship M5** (per-user goal recognition over arguments, results and signals) as the default.
2. **Use statistical models only per server, once there is volume.** Use agent-aware features: many writes =
   workaround; repeated search after a new user turn = struggle.
3. **Turn on population priors (M6/M7) only above a few hundred sessions per server.**

**Sources**
- Hassan, Jones & Klinkner, ["Beyond DCG: User Behavior as a Predictor of a Successful Search"](https://www.microsoft.com/en-us/research/publication/beyond-dcg-user-behavior-predictor-successful-search/) (WSDM 2010)
- Hassan, White, Dumais & Wang, ["Struggling or Exploring? Disambiguating Long Search Sessions"](https://microsoft.com/en-us/research/wp-content/uploads/2016/02/HassanWSDM14.pdf) (WSDM 2014)
- Good abandonment: ["Detecting Good Abandonment in Mobile Search"](https://www.microsoft.com/en-us/research/?p=387131); ["Leaving So Soon?"](https://www.microsoft.com/en-us/research/?p=273555)
- Baker, Saxe & Tenenbaum, ["Action understanding as inverse planning"](https://dspace.mit.edu/bitstream/1721.1/60852/1/Saxe_Action%20understanding.pdf) (Cognition 2009)
- [Trajectory2Task](https://aclanthology.org/2026.acl-long.2037/) (ACL 2026): infeasible intents are the hardest category for tool agents
- Clustering by intent and vendor minimums: [DEV guide 2026](https://dev.to/shubhampalriwala/how-to-cluster-ai-chatbot-conversations-by-user-intent-and-which-tools-do-it-2026-o41)

**Limits:** one run, small n per server, an LLM-simulated backend, and Claude models as users, assistant, backend and
judge. Treat the numbers as direction, not precision.
