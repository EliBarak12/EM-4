import { useEffect, useState } from "react";
import {
  ArrowLeft,
  ChevronRight,
  MessageSquareText,
  MessagesSquare,
  Layers3,
  Workflow,
  CornerDownRight,
  Search,
  CheckCircle2,
  AlertCircle,
  ChevronsLeft,
  ChevronsRight,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import "./conversations.css";

type Thread = {
  id: string;
  server: string;
  source: "simulation" | "transcript" | "inferred";
  topic: string;
  preview: string;
  at: string;
  turns: number;
  calls: number;
  errors: number;
};
type Message = {
  estimate?: {
    status: "unknown" | "likely" | "partial";
    goal: string | null;
    call?: string;
    field?: string;
    history?: {
      after: string;
      threads: number;
      next: { tool: string; count: number }[];
    };
  };
  ordinal: number;
  question: string | null;
  answer: string | null;
  at: string;
  reason?: string;
  errors: number;
  operations: { name: string; ms?: number; failed?: boolean }[];
};
export type Inbox = { threads: Thread[]; limited: boolean };
const source = {
  simulation: "Test chat",
  transcript: "Recorded",
  inferred: "Inferred",
};
const colors = ["#5747da", "#10896e", "#277eaf", "#be6a20", "#ae558d"];
const time = (at: string) =>
  new Date(at).toLocaleTimeString("en-GB", {
    hour: "2-digit",
    minute: "2-digit",
  });
const date = (at: string) =>
  new Date(at).toLocaleDateString("en-GB", { month: "short", day: "numeric" });
function Transcript({
  thread,
  token,
  back,
}: {
  thread: Thread;
  token: string;
  back: () => void;
}) {
  const [messages, show] = useState<Message[]>([]),
    [error, fail] = useState(false);
  const inferred = thread.source === "inferred";
  useEffect(() => {
    const ctrl = new AbortController();
    fetch("/api/conversations/" + thread.id, {
      headers: { "x-mcp-remote-auth": "Bearer " + token },
      signal: ctrl.signal,
    })
      .then((res) => {
        if (!res.ok) throw Error();
        return res.json();
      })
      .then(show)
      .catch(() => {
        if (!ctrl.signal.aborted) fail(true);
      });
    return () => ctrl.abort();
  }, [thread.id, thread.turns, token]);
  return (
    <section className="panel transcript">
      <div className="readerhead">
        <Button
          size="icon-sm"
          variant="outline"
          aria-label="Back to conversations"
          onClick={back}
        >
          <ArrowLeft />
        </Button>
        <div>
          <h2>{thread.topic}</h2>
          <p>
            {thread.server} · {date(thread.at)} · {thread.turns} turns ·{" "}
            {thread.calls} calls
          </p>
        </div>
        <Badge variant="secondary">{source[thread.source]}</Badge>
      </div>
      <div className="origin">
        {inferred
          ? "Reconstructed from tools. Wording, turn boundaries and follow-ups are estimates."
          : thread.source === "simulation"
            ? "Scripted test conversation with recorded tool activity."
            : "Text supplied by the host application. Sensitive details may be masked."}
      </div>
      {error ? (
        <p role="alert">
          Conversation unavailable. Return to the list and refresh.
        </p>
      ) : !messages.length ? (
        <div className="empty">Loading conversation…</div>
      ) : (
        messages.map((m, i) => (
          <article className="exchange" key={m.ordinal}>
            <div className="chatlabel">
              {i > 0 ? (
                <CornerDownRight size={14} />
              ) : (
                <MessageSquareText size={14} />
              )}{" "}
              {inferred ? "Possible " : ""}
              {m.ordinal === 1
                ? "Opening request"
                : "Follow-up " + (m.ordinal - 1)}{" "}
              <time>{time(m.at)}</time>
            </div>
            <div className="question" dir="auto">
              {m.question || "Unknown request"}
            </div>
            {m.operations.length ? (
              <details className="oplog">
                <summary>
                  <Workflow size={14} />
                  {m.operations.length === 1
                    ? m.operations[0].name
                    : m.operations.length + " tool calls"}
                  {m.errors > 0 && <em>{m.errors} failed</em>}
                  <ChevronRight size={13} />
                </summary>
                {m.operations.map((op, k) => (
                  <div key={k}>
                    {op.failed === true ? (
                      <AlertCircle color="#bb345b" size={14} />
                    ) : op.failed === false ? (
                      <CheckCircle2 color="#11866b" size={14} />
                    ) : null}
                    <code>{op.name}</code>
                    {op.ms != null && <span>{op.ms} ms</span>}
                  </div>
                ))}
              </details>
            ) : (
              <div className="nocalls">No tool calls</div>
            )}
            {m.estimate && (
              <div className="answer">
                <span>Agent estimate · {m.estimate.status}</span>
                <div dir="auto">{m.estimate.goal || "Insufficient evidence"}</div>
                {m.estimate.call && (
                  <small>Call {m.estimate.call} · {m.estimate.field}</small>
                )}
              </div>
            )}
            {m.estimate?.history && (
              <aside className="prior-pattern">
                <strong>Earlier conversations · same server</strong>
                <p>After the first <code>{m.estimate.history.after}</code>, the next turn started with</p>
                {m.estimate.history.next.map(({ tool, count }) => (
                  <div key={tool}>
                    <code>{tool}</code>
                    <meter min={0} max={m.estimate!.history!.threads} value={count} />
                    <b>{count} of {m.estimate!.history!.threads}</b>
                  </div>
                ))}
                <small>Historical frequency only. The estimate uses this conversation’s evidence.</small>
              </aside>
            )}
            {inferred ? (
              <p className="unknownreason">
                {m.reason} Assistant reply unavailable.
              </p>
            ) : (
              <div className="answer">
                <span>Assistant</span>
                <div dir="auto">{m.answer || "No reply recorded"}</div>
              </div>
            )}
          </article>
        ))
      )}
    </section>
  );
}

export function Conversations({
  inbox,
  token,
}: {
  inbox: Inbox;
  token: string;
}) {
  const [topic, choose] = useState(""),
    [server, scope] = useState(""),
    [query, search] = useState(""),
    [id, open] = useState(""),
    [page, go] = useState(0);
  const [kind, setKind] = useState("");
  const types = Array.from(new Set(inbox.threads.map((t) => t.source))).sort();
  const active =
    types.find((t) => t === kind) ||
    types.find((t) => t === "transcript") ||
    types[0];
  const subset = inbox.threads.filter((t) => t.source === active);
  const items = subset.filter((t) => !server || t.server === server);
  const counts = new Map<string, number>();
  for (const t of items) counts.set(t.topic, (counts.get(t.topic) || 0) + 1);
  const groups = Array.from(counts).sort(
    ([a, x], [b, y]) => y - x || a.localeCompare(b),
  );
  const filtered = items.filter(
    (t) =>
      (!topic || t.topic === topic) &&
      [t.server, t.preview, t.topic]
        .join(" ")
        .toLowerCase()
        .includes(query.trim().toLowerCase()),
  );
  const current = items.find((t) => t.id === id);
  const pageNo = Math.min(
    page,
    Math.max(0, Math.ceil(filtered.length / 10) - 1),
  );
  const selectTopic = (name: string) => {
    choose(name);
    open("");
    go(0);
    search("");
  };
  const navigate = (key: string) => {
    open(key);
    window.scrollTo(0, 0);
  };
  const follow = items.reduce((n, t) => n + t.turns - 1, 0);
  return (
    <main className={"convos " + (current ? "reading" : "")}>
      <section className="heading">
        <div>
          <h1>Conversations</h1>
          <p>
            {inbox.limited ? "Recent activity · " : ""}
            {items.length}{" "}
            {active === "simulation"
              ? "test conversations"
              : active === "inferred"
                ? "inferred sessions"
                : "conversations"}{" "}
            · {follow}{" "}
            {active === "inferred" ? "possible follow-ups" : "follow-ups"} ·{" "}
            {items.reduce((n, t) => n + t.calls, 0)} tool calls
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {types.length > 1 && (
            <label className="pick">
              <select
                aria-label="Conversation type"
                value={active}
                onChange={(e) => {
                  setKind(e.target.value);
                  scope("");
                  selectTopic("");
                }}
              >
                {types.map((type) => (
                  <option key={type} value={type}>
                    {source[type]}
                  </option>
                ))}
              </select>
            </label>
          )}
          <label className="pick">
            <Layers3 size={15} />
            <select
              aria-label="Conversation source"
              value={server}
              onChange={(e) => {
                scope(e.target.value);
                selectTopic("");
              }}
            >
              <option value="">All sources</option>
              {Array.from(new Set(subset.map((t) => t.server)))
                .sort()
                .map((s) => (
                  <option key={s}>{s}</option>
                ))}
            </select>
          </label>
        </div>
      </section>
      <div className="inbox">
        <aside className="panel rankings">
          <h2>Top requests</h2>
          <p>Grouped by opening request</p>
          <button
            className="alltopics"
            aria-pressed={!topic}
            onClick={() => selectTopic("")}
          >
            <MessagesSquare size={16} /> All conversations <b>{items.length}</b>
          </button>
          <div className="topiclist">
            {groups.map(([name, n], i) => (
              <button
                key={name}
                aria-pressed={topic === name}
                onClick={() => selectTopic(name)}
                className="topicitem"
              >
                <strong dir="auto">{name}</strong>
                <b>{n}</b>
                <span>
                  <i
                    style={{
                      width: (100 * n) / items.length + "%",
                      background: colors[i % colors.length],
                    }}
                  />
                </span>
                <small>{Math.round((n * 100) / items.length)}%</small>
              </button>
            ))}
          </div>
          {items.some((t) => t.source === "inferred") && (
            <p className="smallnote">
              Inferred sessions are estimates. “Observed” groups describe tool
              activity only.
            </p>
          )}
        </aside>
        {current ? (
          <Transcript
            thread={current}
            key={current.id}
            token={token}
            back={() => navigate("")}
          />
        ) : (
          <section className="panel threadpanel">
            <div className="listhead">
              <h2>
                {topic || "Recent conversations"} <span>{filtered.length}</span>
              </h2>
              <label>
                <Search size={15} />
                <Input
                  aria-label="Search conversations"
                  type="search"
                  placeholder="Find a conversation"
                  value={query}
                  onChange={(e) => {
                    search(e.target.value);
                    go(0);
                  }}
                />
              </label>
            </div>
            {!filtered.length && (
              <div className="empty">
                <MessageSquareText />
                <h2>
                  {inbox.threads.length
                    ? "No matching conversations"
                    : "No conversations yet"}
                </h2>
                <p>Captured messages and analyzed sessions appear here.</p>
              </div>
            )}
            {filtered.slice(pageNo * 10, pageNo * 10 + 10).map((t) => (
              <button
                key={t.id}
                className="threaditem"
                onClick={() => navigate(t.id)}
              >
                <div className="threadmeta">
                  <b>{t.server}</b>
                  <span>{source[t.source]}</span>
                  <time>
                    {date(t.at)} · {time(t.at)}
                  </time>
                </div>
                <div className="snippet" dir="auto">
                  {t.preview}
                </div>
                <div className="threadstats">
                  <i
                    style={{
                      background:
                        colors[
                          groups.findIndex((g) => g[0] === t.topic) %
                            colors.length
                        ],
                    }}
                  />
                  <span>{t.topic}</span>
                  <CornerDownRight size={13} />
                  {t.turns - 1} follow-ups <ChevronRight size={16} />
                </div>
              </button>
            ))}
            {filtered.length > 10 && (
              <footer>
                Page {pageNo + 1} of {Math.ceil(filtered.length / 10)}
                <div>
                  <Button
                    size="icon-sm"
                    aria-label="Previous page"
                    variant="ghost"
                    disabled={!pageNo}
                    onClick={() => go(pageNo - 1)}
                  >
                    <ChevronsLeft />
                  </Button>
                  <Button
                    size="icon-sm"
                    aria-label="Next page"
                    variant="ghost"
                    disabled={(pageNo + 1) * 10 >= filtered.length}
                    onClick={() => go(pageNo + 1)}
                  >
                    <ChevronsRight />
                  </Button>
                </div>
              </footer>
            )}
          </section>
        )}
      </div>
    </main>
  );
}
