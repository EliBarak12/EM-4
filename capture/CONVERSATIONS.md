# Conversation explorer

After rebuilding the UI, open **Conversations**. Pick a topic in **Top requests** to see matching threads. Open one to inspect the original request, follow-ups, tool activity and replies. Expand a tool row for status and elapsed time. Search matches the opening preview, topic and server. The separate Intent explorer tab keeps individual decisions available.

## What an owner can see

* **Recorded** requires an authorized host application to submit text per turn. The host provides a conversation ID and a 1-based turn number. Text is redacted on a best-effort basis and clipped to 4,000 characters per message. A follow-up with no invocation is still a turn.
* **Test chat** uses the same host path with simulated user messages. The owner can switch datasets. Test conversations are excluded from recorded and inferred topic rankings.
* **Inferred** uses only analyzed MCP events. A shared session, server, tenant and actor are required to group multiple inferred turns. A gap of at least 30 minutes starts a separate session. An actor alone never joins multiple inferred turns. These sessions may differ from real chat boundaries. There is no access to a verbatim question, reply or question without a tool call through a passive proxy. Unknown requests retain the observed tools.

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
