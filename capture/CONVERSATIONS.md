# Conversation explorer

After rebuilding the UI, open **Conversations**. Pick a topic in **Top requests** to see matching threads. Open one to inspect the original request, follow-ups, tool activity and replies. Expand a tool row for status and elapsed time. Search matches the opening preview, topic and server. The separate Intent explorer tab keeps individual decisions available.

## What an owner can see

* **Recorded** requires an authorized host application to submit text per turn. The host provides a conversation ID and a 1-based turn number. Text is redacted on a best-effort basis and clipped to 4,000 characters per message. A follow-up with no invocation is still a turn.
* **Test chat** uses the same host path with simulated user messages. The owner can switch datasets. Test conversations are excluded from recorded and inferred topic rankings.
* **Inferred** uses only analyzed MCP events. Grouping uses a shared tenant, server and observed stream. HTTP actor and client metadata can link calls across changing session IDs. A gap of at least 30 minutes starts a separate session. Concurrent tabs or a shared credential can still produce false joins. These sessions may differ from real chat boundaries. There is no access to a verbatim question, reply or question without a tool call through a passive proxy. Unknown requests retain the observed tools.

The dashboard counts each conversation once, according to its first question. It counts subsequent turns as follow-ups, even if the subject changes. This measures conversations, not distinct people. The index uses the most recent 2,000 recorded messages and 2,000 passive decisions for the selected deployment scope. Partial recorded threads missing turn 1 are omitted. The detail request retrieves all recorded turns by key, constrained again by the server's configured tenant and source. The server returns opening previews in the index and fetches replies on demand.

Set MCP_CAPTURE_TOPICS on the dashboard to the path of a JSON object mapping owner-defined topic names to lists of phrases. See [the Hebrew and English example](checks/topics.json). First case-insensitive substring match wins. Without a match, identical normalized opening questions group together. Passive sessions use likely goals when available and fall back to an explicitly observed activity category. Topic rules do not participate in intent scoring.

## Integrating the host

Use one capture context per application. Get actor, tenant, conversation and permission from trusted application state. Use a stable secret MCP_CAPTURE_SALT across hosts and restarts. Enable consent only for authorized text capture. Disable it by default. Treat retained content as sensitive, restrict dashboard access and include mcp_messages in deletion and retention procedures. Explicit text consent is independent of the event payload level and event sampling.

```python
async def answer(host, agent, dispatch, request):
    turn = host.turn(
        request.server, request.conversation_id, request.turn_number,
        request.question, actor=request.user_id,
        consent=request.allow_transcript, simulated=request.is_lab,
    )
    async def invoke(name, arguments):
        return await turn.call(dispatch, name, arguments)

    reply = None
    try:
        reply = await agent(request.question, invoke)
        return reply
    finally:
        turn.finish(reply)
```

Hosts that already invoke tools can call turn.record(name, arguments, started, ended, failed) with actual Unix timestamps instead. Do not use both hooks for the same invocation. Use one turn per question per server. Finish once after awaiting all tool calls. The first stored message for a given scoped conversation and ordinal wins. Duplicate dispatches can still create duplicate tool events.

mcp_messages stores the dialogue and minimal operation metadata separately from mcp_events and mcp_intents. The scoped opaque message key links to stream_key for host-supplied turns. Transcript text is excluded from the inference input. The bounded queue can lose telemetry on overload. Message and event writes are separate batches, so operation counts alone do not prove event durability.

## Live exercise

On December 17, 2026, nine scripted Hebrew conversations drove 30 connector calls across Notion, Spaces and GitHub. The 28 questions included 19 follow-ups. Two follow-ups used only the preceding context. Each connector invocation was timed and its status recorded at the host boundary. Two edits to dedicated test notes were checked by reading them back. No provider response bodies, private IDs or user transcripts are in this repository.

| Topic | Conversations |
| --- | ---: |
| Checkout incidents | 3 |
| Release readiness | 3 |
| Load and capacity | 2 |
| Local setup | 1 |

The ranking reflects the selected scenarios and configured phrase rules. It does not estimate customer demand or measure prompt recovery accuracy. The integration ran on SQLite. Tests cover passive grouping, consent, zero-call follow-ups, redaction and isolation by tenant, actor and server.

## Conversation reconstruction

After ingestion, run the worker for passive sessions. Host-linked conversations use the supplied turn numbers directly. The following offline batch explicitly authorizes sending scoped evidence to the configured model through the existing Anthropic SDK or Claude CLI adapter.

```sh
python -m mcp_capture reconstruct --tenant "$TENANT" --server-name "$SERVER" \
  --propose --model "$MCP_INSIGHT_MODEL"
```

The first pass counts tools and links repeated arguments, changed fields, failed attempts followed by success and values that appeared in earlier results. A substring match can be coincidental. The agent sees short previews and may inspect up to eight fields in each of two rounds, drawn only from stored arguments, results and matching tool schemas. It cannot execute tools. It has no query for transcript text or previous estimates. A tool may itself echo a question or personal data. Redaction is best effort. Capture applies redaction at L1–3. Earlier records retain the policy in force at ingestion. Use only approved data and model endpoints.

The agent must cite evidence from an opened field on the current turn. The validator checks text matches, not semantic entailment. Repeated identical arguments, result-only citations and truncated calls support at most a partial estimate. No calls or metadata alone yield unknown. The dashboard shows these estimates separately in the conversation detail. The original topic index and intent decisions are unchanged.

The batch considers the latest 2,000 messages and 2,000 passive decisions per scope, up to 20 contiguous turns, 64 calls per turn and 128 calls per conversation. Longer conversations are omitted. A 60,000 character prompt cap and 2,000 character lookups bound model input. The latest complete result is cached per tenant, server and conversation in mcp_reconstructions using model, prompt version and evidence. Re-run after new events. Apply the same access and deletion policy as for events. No incremental processing or throughput guarantee for this batch.

### Paired pilot, December 17, 2026

Three scripted conversations exercised a real local Filesystem MCP server in a temporary directory. Twelve questions generated eleven calls including a failed read. Two isolated agents used the same numbered turns, field previews, lookup budget and validator. Only one saw the derived tool counts, repeated values, argument changes, result matches and recovery indicators. Both used one lookup round per conversation via a local test adapter. The deployment provider was not exercised.

| Input | Likely | Partial | Unknown |
| --- | ---: | ---: | ---: |
| Calls and previews | 6 | 5 | 1 |
| Calls, previews and derived links | 6 | 5 | 1 |

Both agents assigned the same status on each turn. A file read identified the document but left the specific question about a rollback threshold unresolved. A question answered without a tool call remained unknown. These are decision counts, not accuracy measurements. This small sample showed no gain from derived links. On the separate earlier metadata-only dataset, the input gate abstained on all 28 questions without invoking a model.

### Cross-conversation history

The reconstruction batch now walks the selected tenant and server in chronological order. It maintains separate counts for simulations, recorded chats and inferred sessions. Only conversations whose last observed timestamp precedes the target's first timestamp contribute. These are observations in the bounded batch window. Late events and missing calls may change the counts on the next run.

For each tool, a prior conversation votes once at its first occurrence. The vote is the first tool of the immediately following turn. An absent or empty next turn stays in the denominator. For a current turn's final tool, show up to three next tools with at least three supporting conversations. Only tool names and counts enter the historical context. The current conversation still needs its own evidence. Changing the supplied counts invalidates cached estimates. The dashboard displays the snapshot used during reconstruction.

In a December 17 paired exercise, five scripted chats used eleven live GitHub connector calls. Three of the four earlier chats went from a file read to a commit lookup. Two isolated agents reconstructed the fifth chat with and without these counts using the local test adapter. Both marked all three requests partial. Both identified the test file read and missed that the question targeted its imports. One held-out chat cannot establish a change in accuracy.

### Comparing possible goals

Append `--strategy contrast` to the reconstruct command to compare two candidate goals and narrow the estimate to shared evidence when they cannot be distinguished. The default remains `standard`. The strategy participates in cache invalidation. A successful rerun replaces the latest estimates for that conversation. The [paired evaluation](checks/semantic/README.md) describes the differences between the offline reader test and the validated SQL probe.

### Incremental reconstruction

See [field fixes](FIELD_FIXES.md) for aggregate-first inference, per-turn evidence, version checks and the scoped observations MCP server.

Run `mcp-capture init-db` before upgrading services. Use the same stable `MCP_CAPTURE_SALT` on every worker and the gateway for a deployment. Existing rows gain nullable columns and acquire profiles only when processed again. The incremental command reuses a likely plan when available. Otherwise, it gives the reader current argument paths, possible links to earlier results, and prior route counts. These additions apply to the incremental path. The batch command above keeps its own behavior.

- The worker writes a profile on `mcp_intents` for completed turns of up to 128 calls. It stores tool names, paths, signals and keyed fingerprints of redacted values. Treat profiles and estimates as sensitive. Paths may include dynamic keys. Keep simulated traffic in a separate tenant from production.
- The reader considers up to 32 completed prior turns for a trusted user and 128 for the client, all within the same tenant and server. Missing client names share a bucket. A missing user ID disables personal comparisons. A linked host conversation takes priority over other conversations by the same user. A stream can contain several conversations. A missing catalogued field is an observation about the last call to the same tool in each turn. Its cause is uncertain.
- Route counts collapse consecutive calls to the same tool. Individual events remain available. The reader gets route and prefix counts after three earlier examples. A common value requires at least three distinct trusted users with matching tool, path and typed value. Prior raw values and fingerprints stay out of the model context. Counts alone cannot justify a goal.
- The worker scans up to 24 argument leaves per call and profiles up to 96 per turn. The first hint uses current evidence. Later hints prioritize changes, nested operation inputs and distinct values. The reader can issue `{"lookup":["focus"]}` to open up to eight current values of at most 512 serialized characters each. It may inspect other fields in a second round. Evidence consisting only of a recognized default, paging control, opaque identifier or result match caps the estimate at partial. Longer values and uncovered paths may still need a full field lookup.
- The observations MCP tool `get_turn_context(turn_key)` returns aggregate counts, current paths and signals, including catalogued names of omitted fields. It exposes no argument values or fingerprints. The incremental reader accesses the same context directly. See [the measured limits](checks/PARAMETER_RESULTS.md).
