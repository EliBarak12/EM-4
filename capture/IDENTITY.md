# User identity in EM-4

MCP identifies the client application. It does not require an end-user identifier. [MCP 2026-07-28](https://blog.modelcontextprotocol.io/posts/2026-07-28/) removed protocol sessions. [HTTP authorization](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization) is optional. Earlier session IDs, JSON-RPC IDs and client names do not establish who made a request.

Run `mcp-capture init-db` against the selected capture database before upgrading readers. Existing records retain a null user ID. The new `user_id` on events, intent rows, dashboard intent data and observation tools is a pseudonym scoped to tenant, server, identity provider and subject. Use the same stable secret salt across replicas. Changes of issuer, source, salt or subject deliberately break linkage. Treat pseudonyms as sensitive information.

- `user_id` requires a trusted host or launcher assertion, or an explicitly configured signed end-user profile. A missing identity stays null. `mcp_identity_daily` counts known users, attributed calls and unattributed calls.
- `actor_id` is a technical grouping key. With user evidence it equals the user pseudonym. Otherwise it can represent an application, process, client-reported subject, token or hint. Existing actor totals in analytics include those cases. An opaque bearer alone no longer links multiple requests in the streaming worker. A shared bearer cannot distinguish users.
- `identity_source` and `identity_trust` on events expose the distinction. A verified principal can represent a service. No customer decisions or access checks should depend on a capture ID.

## Choose a source

For a host that already verified the end user, pass `user_id` to `Dispatcher.call`, `record` or `turn` using authenticated server state. This also supports opaque tokens resolved by the host. Keep `actor` for technical actors. With stdio, a trusted single-user launcher can set `MCP_CAPTURE_USER_ID` with an explicit server name and stable salt. Do not also set an actor hint. The wrapper removes capture environment variables from its child.

The optional HTTP profile accepts [RFC 9068](https://www.rfc-editor.org/rfc/rfc9068.html) JWT access tokens signed with RS256. Install `pip install '.[identity]'` or rebuild the container. Configure the verifier's own resource audience, exact issuer and pinned PEM public key. Mount the key read-only and restart on key rotation. The following values illustrate an issuer-specific contract. Replace them before use.

```sh
export MCP_CAPTURE_JWT_ISSUER=https://identity.example
export MCP_CAPTURE_JWT_AUDIENCE=https://gateway.example/mcp
export MCP_CAPTURE_JWT_PUBLIC_KEY_FILE=/run/keys/access-public.pem
export MCP_CAPTURE_JWT_USER_RULE=principal_type=user
```

The final setting is a configured equality check on a signed claim identifying delegated user tokens. No such universal claim exists. Leave it unset if the issuer makes no distinction. This keeps valid tokens at principal level. Client-credentials indicators and a subject equal to the client ID also suppress user attribution. Configure a stable salt and server name. JWT profile settings are opt-in and incomplete configurations fail startup. A missing or invalid token on this route produces HTTP 401.

The default source is the Authorization bearer. If gateway authentication already occupies Authorization, configure a dedicated X- header using `MCP_CAPTURE_IDENTITY_HEADER` and arrange for trusted ingress to supply a signed bearer assertion. Strip inbound copies at ingress. EM-4 blocks forwarding this identity credential. A separate upstream credential has its own access requirements. Keep endpoint authorization, scope checks, resource metadata and token issuance at the deployment's authorization boundary. The optional verifier alone does not implement a complete OAuth deployment.

## Client-reported correlation

Use only documented keys that the client supplies consistently. These options are off by default. For example, [OpenAI's plugin reference](https://developers.openai.com/plugins/reference) documents two optional fields for tool calls.

```sh
export MCP_CAPTURE_SUBJECT_META=openai/subject
export MCP_CAPTURE_CONVERSATION_META=openai/session
```

The first produces a client-reported actor with trust `reported` when better user evidence is absent. It cannot override a verified user. The second scopes the stream to a conversation. These values are pseudonymized on the individual request. A conversation can contain many user turns.

If the client also supplies a stable identifier shared by all calls for a single user message, set `MCP_CAPTURE_TURN_META` to its distinct namespaced key. The replay fixture uses `com.example/turn`, a synthetic extension. It is not a standard MCP field. Scope turn identifiers to an actor and a conversation, keep them unique and never substitute the per-call request ID. The streaming worker records grouping status `client_reported`. Without this signal, it estimates boundaries from timing. A host that already owns the conversation can use consented `turn` records for explicit message boundaries. No proxy can observe a question answered without a call.

See [paired measurements](checks/IDENTITY_RESULTS.md) for short-gap failures and evidence limits.
