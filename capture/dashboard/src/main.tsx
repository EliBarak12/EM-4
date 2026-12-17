import { useState, useEffect, useCallback } from "react";
import { createRoot } from "react-dom/client";
import {
  Activity,
  ArrowRight,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  CircleHelp,
  Layers,
  LogOut,
  RefreshCw,
  Search,
  Server,
  SlidersHorizontal,
  X,
  Workflow,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import {
  Dialog,
  DialogContent,
  DialogTitle,
  DialogDescription,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import {
  Table,
  TableBody,
  TableHead,
  TableHeader,
  TableRow,
  TableCell,
} from "@/components/ui/table";
import "@fontsource-variable/inter/index.css";
import "./style.css";
import { Conversations, type Inbox } from "./Conversations";

type Turn = {
  turn_key: string;
  server_name: string;
  ts_start: string;
  intent_status: "likely" | "unknown";
  intent: string | null;
  category: string;
  n_calls: number;
  n_errors: number;
  tool_names: string[];
  supporting_calls: number[];
  possible_requirements: { claim: string; calls: number[] }[];
  unknowns: string[];
  evidence: string;
  model: string;
};
type Data = {
  inbox: Inbox;
  items: Turn[];
  limited: boolean;
  pending: number;
  retries: number;
};
const palette: Record<string, string> = {
  Search: "#6356dc",
  Read: "#328ebb",
  Create: "#14a487",
  Update: "#df9135",
  Delete: "#dc5376",
  Communicate: "#9a66d4",
  Other: "#95a0b8",
};
const stamp = (t: string) =>
  new Date(t).toLocaleString("en-GB", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
const title = (r: Turn) => {
  if (r.intent) return r.intent;
  const labels = Array.from(
    new Set(
      r.tool_names.map((t) => t.replaceAll("_", " ").replace(/^notion /, "")),
    ),
  );
  const raw = labels.slice(0, 3).join(" → ") || "Unclassified activity";
  return (
    raw[0].toUpperCase() +
    raw.slice(1) +
    (labels.length > 3 ? " +" + (labels.length - 3) : "")
  );
};
function Mark() {
  return (
    <span className="mark">
      <svg
        viewBox="0 0 36 36"
        fill="none"
        stroke="currentColor"
        strokeWidth={3.2}
        strokeLinecap="round"
      >
        <path d="M6 14l11-6h12M6 21l11-6h10M6 28l11-6h7" />
        <circle cx="28" cy="27" r="2" fill="currentColor" stroke="none" />
      </svg>
    </span>
  );
}
function Status({ row }: { row: Turn }) {
  return row.intent_status === "likely" ? (
    <Badge className="likely">
      <CheckCircle2 />
      Likely
    </Badge>
  ) : (
    <Badge className="unknown">
      <CircleHelp />
      Unknown
    </Badge>
  );
}
function Details({ row, onClose }: { row: Turn | null; onClose: () => void }) {
  return (
    <Dialog
      open={!!row}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
    >
      <DialogContent className="sheet">
        {row && (
          <>
            <div className="flex gap-2 items-center">
              <Status row={row} />
              <span>
                {row.server_name} · {stamp(row.ts_start)}
              </span>
            </div>
            <DialogTitle>
              {row.intent || "We don’t know the request"}
            </DialogTitle>
            <DialogDescription>
              {row.evidence ||
                "There is no supporting evidence for a specific request."}
            </DialogDescription>
            {row.possible_requirements.length > 0 && (
              <section>
                <h3>Possible requirements</h3>
                {row.possible_requirements.map((r, i) => (
                  <p key={i}>
                    {r.claim} · Calls {r.calls.join(", ")}
                  </p>
                ))}
              </section>
            )}
            {row.unknowns.length > 0 && (
              <section>
                <h3>Unresolved questions</h3>
                {row.unknowns.map((q, i) => (
                  <p key={i}>{q}</p>
                ))}
              </section>
            )}
            <h3>Observed tools</h3>
            <ol>
              {row.tool_names.map((t, i) => (
                <li key={i}>
                  <b>{i + 1}</b>
                  <code>{t}</code>
                  {row.supporting_calls.includes(i + 1) && (
                    <small>Supporting call</small>
                  )}
                </li>
              ))}
            </ol>
            <p>
              {row.n_errors} failed calls · {row.category} · {row.model}
            </p>
            <p>
              Categories describe activity. A likely goal is an inference. The
              original prompt and completion remain unverified.
            </p>
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}
function Explorer({ data }: { data: Data }) {
  const [server, setServer] = useState(""),
    [cat, setCat] = useState(""),
    [status, setStatus] = useState(""),
    [q, setQ] = useState(""),
    [page, setPage] = useState(0),
    [selected, select] = useState<Turn | null>(null);
  useEffect(() => {
    setPage(0);
  }, [server, status, q, cat]);
  const servers = Array.from(
    new Set(data.items.map((t) => t.server_name)),
  ).sort();
  const rows = data.items.filter((t) => !server || t.server_name === server);
  const groups = Object.keys(palette)
    .map((name) => ({
      name,
      n: rows.filter((t) => t.category === name).length,
    }))
    .filter((g) => g.n)
    .sort((a, b) => b.n - a.n);
  const filtered = rows.filter(
    (t) =>
      (!cat || cat === t.category) &&
      (!status || t.intent_status === status) &&
      [title(t), t.server_name, ...t.tool_names]
        .join(" ")
        .toLowerCase()
        .includes(q.trim().toLowerCase()),
  );
  const likely = rows.filter((t) => t.intent_status === "likely").length,
    calls = rows.reduce((s, t) => s + t.n_calls, 0);
  const size = 12,
    last = Math.max(0, Math.ceil(filtered.length / size) - 1),
    current = Math.min(last, page),
    offset = current * size;
  let progress = 0;
  const clear = () => {
    setQ("");
    setCat("");
    setStatus("");
    setServer("");
  };
  return (
    <main>
      <section className="heading">
        <div>
          <h1>Intent explorer</h1>
          <p>
            {data.limited ? "Latest 2,000 analyzed turns" : "Analyzed turns"}{" "}
            across {servers.length} sources
          </p>
        </div>
        <label className="pick">
          <Server size={16} />
          <select
            aria-label="Server"
            value={server}
            onChange={(e) => setServer(e.target.value)}
          >
            <option value="">All sources</option>
            {servers.map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
        </label>
      </section>
      <div className="summary">
        <section className="panel chart">
          <div className="panelHead">
            <h2>Activity by category</h2>
            {cat && <button onClick={() => setCat("")}>Clear</button>}
          </div>
          <div className="chartbody">
            <div className="donut">
              <svg
                viewBox="0 0 120 120"
                className="size-full -rotate-90"
                role="img"
                aria-label="Turns per activity category"
              >
                <circle
                  cx="60"
                  cy="60"
                  r="50"
                  fill="none"
                  stroke="#f0f1f6"
                  strokeWidth="15"
                />
                {groups.map(({ name, n }) => {
                  const x = progress;
                  progress += (n / rows.length) * 100;
                  return (
                    <circle
                      key={name}
                      cx="60"
                      cy="60"
                      r="50"
                      fill="none"
                      pathLength="100"
                      stroke={palette[name]}
                      strokeWidth="15"
                      strokeDasharray={
                        Math.max(
                          0.1,
                          progress - x - (groups.length === 1 ? 0 : 0.6),
                        ) + " 100"
                      }
                      strokeDashoffset={-x}
                      opacity={cat && cat !== name ? 0.25 : 1}
                    />
                  );
                })}
              </svg>
              <div>
                <strong>{rows.length.toLocaleString()}</strong>
                <p>Turns</p>
              </div>
            </div>
            <div className="legend">
              {groups.map(({ name, n }) => (
                <button
                  key={name}
                  aria-pressed={cat === name}
                  onClick={() => setCat(cat === name ? "" : name)}
                >
                  <i style={{ background: palette[name] }} />
                  {name}
                  <b>{n}</b>
                  <span>{Math.round((100 * n) / rows.length)}%</span>
                </button>
              ))}
              {!groups.length && <p>No activity yet</p>}
            </div>
          </div>
        </section>
        <section className="panel decisions">
          <div className="panelHead">
            <h2>Intent coverage</h2>
            <Activity size={18} />
          </div>
          <div className="metric">
            <strong>
              {rows.length
                ? Math.round((100 * likely) / rows.length) + "%"
                : "—"}
            </strong>
            <p>of turns have a likely goal</p>
          </div>
          <div className="meter">
            <div style={{ width: (100 * likely) / (rows.length || 1) + "%" }} />
          </div>
          <div className="counts">
            {[
              ["Likely", likely],
              ["Unknown", rows.length - likely],
              ["Tool calls", calls],
            ].map(([label, n], i) => (
              <button
                key={label}
                disabled={i === 2}
                onClick={() =>
                  setStatus(
                    status === String(label).toLowerCase()
                      ? ""
                      : String(label).toLowerCase(),
                  )
                }
              >
                <span>
                  <i
                    style={{ background: ["#14a487", "#b9bfd3", "#6356dc"][i] }}
                  />
                  {label}
                </span>
                <b>{n}</b>
              </button>
            ))}
          </div>
        </section>
      </div>
      <section className="panel ledger">
        <div className="toolbar">
          <h2>
            Requests <span>{filtered.length}</span>
          </h2>
          {cat && (
            <button className="tag" onClick={() => setCat("")}>
              {cat} <X size={14} />
            </button>
          )}
          <label className="find">
            <Search size={16} />
            <Input
              type="search"
              aria-label="Search requests"
              placeholder="Search requests"
              value={q}
              onChange={(e) => setQ(e.target.value)}
            />
          </label>
          <label className="pick">
            <SlidersHorizontal size={15} />
            <select
              aria-label="Status"
              value={status}
              onChange={(e) => setStatus(e.target.value)}
            >
              <option value="">All statuses</option>
              <option value="likely">Likely</option>
              <option value="unknown">Unknown</option>
            </select>
          </label>
        </div>
        {filtered.length ? (
          <Table>
            <TableHeader>
              <TableRow>
                {[
                  "Likely goal or observed tools",
                  "Source",
                  "Category",
                  "Status",
                  "Calls",
                  "Started",
                  "",
                ].map((h) => (
                  <TableHead key={h}>{h}</TableHead>
                ))}
              </TableRow>
            </TableHeader>
            <TableBody>
              {filtered.slice(offset, offset + size).map((r) => (
                <TableRow key={r.turn_key} onClick={() => select(r)}>
                  <TableCell>
                    <button
                      className="goal"
                      title={title(r)}
                      onClick={() => select(r)}
                    >
                      {title(r)}
                    </button>
                    <span className="mob">
                      {r.server_name} · {r.category} · {r.n_calls} calls
                    </span>
                  </TableCell>
                  <TableCell>{r.server_name}</TableCell>
                  <TableCell>
                    <span className="flex gap-2 items-center">
                      <i style={{ background: palette[r.category] }} />
                      {r.category}
                    </span>
                  </TableCell>
                  <TableCell>
                    <Status row={r} />
                  </TableCell>
                  <TableCell>{r.n_calls}</TableCell>
                  <TableCell>{stamp(r.ts_start)}</TableCell>
                  <TableCell>
                    <ChevronRight size={16} />
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        ) : (
          <div className="empty">
            <Workflow />
            <h2>
              {data.items.length
                ? "No matching requests"
                : "Waiting for analyzed turns"}
            </h2>
            {data.items.length ? (
              <Button variant="outline" onClick={clear}>
                Clear filters
              </Button>
            ) : (
              <p>
                Connect your MCP client and start the worker to see activity
                here.
              </p>
            )}
          </div>
        )}
        <footer>
          <span>
            {filtered.length ? offset + 1 : 0}–
            {Math.min(offset + size, filtered.length)} of {filtered.length}
          </span>
          <div className="flex gap-1">
            <Button
              size="icon-sm"
              variant="outline"
              aria-label="Previous"
              disabled={!current}
              onClick={() => setPage(current - 1)}
            >
              <ChevronLeft />
            </Button>
            <Button
              size="icon-sm"
              variant="outline"
              aria-label="Next"
              disabled={current === last}
              onClick={() => setPage(current + 1)}
            >
              <ChevronRight />
            </Button>
          </div>
        </footer>
      </section>
      <div className="foot">
        <Layers size={15} /> {data.pending} streams pending · {data.retries}{" "}
        retrying <span>Unknown rows show observed tools only.</span>
      </div>
      <Details row={selected} onClose={() => select(null)} />
    </main>
  );
}
function App() {
  const [chat, view] = useState(true);
  const [token, change] = useState(sessionStorage.getItem("em4") || ""),
    [data, set] = useState<Data | null>(null),
    [err, error] = useState(""),
    [busy, wait] = useState(false);
  const logout = useCallback(() => {
    sessionStorage.removeItem("em4");
    set(null);
    change("");
    error("");
  }, []);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    if (!token) return;
    let active = true;
    const ctrl = new AbortController();
    async function refresh() {
      wait(true);
      try {
        const res = await fetch("/api/intents", {
          headers: { "x-mcp-remote-auth": "Bearer " + token },
          signal: ctrl.signal,
        });
        if (!active) return;
        if (res.status === 401) {
          logout();
          error("Invalid token. Check the dashboard token and try again.");
          return;
        }
        if (!res.ok) throw Error();
        const next = await res.json();
        if (active) {
          set(next);
          sessionStorage.setItem("em4", token);
          error("");
        }
      } catch {
        if (active)
          error("Cannot refresh the dashboard. Check the server connection.");
      } finally {
        if (active) wait(false);
      }
    }
    refresh();
    const id = setInterval(refresh, 15000);
    return () => {
      active = false;
      ctrl.abort();
      clearInterval(id);
    };
  }, [token, tick, logout]);
  if (!data)
    return (
      <div className="login">
        <form
          className="panel"
          onSubmit={(e) => {
            e.preventDefault();
            change(String(new FormData(e.currentTarget).get("token")).trim());
            setTick((t) => t + 1);
          }}
        >
          <Mark />
          <h1>Connect to EM-4</h1>
          <p>Enter the dashboard token from your self-hosted instance.</p>
          <Input
            name="token"
            type="password"
            required
            aria-label="Dashboard token"
            autoComplete="off"
            placeholder="Dashboard token"
          />
          {err && <p role="alert">{err}</p>}
          <Button disabled={busy}>
            Connect <ArrowRight />
          </Button>
        </form>
      </div>
    );
  return (
    <>
      <header>
        <nav>
          <Mark />
          <b>EM-4</b>
          <span className="divider" />
          <span>MCP Capture</span>
          <div className="viewtabs">
            <button aria-pressed={chat} onClick={() => view(true)}>
              Conversations
            </button>
            <button aria-pressed={!chat} onClick={() => view(false)}>
              Intent explorer
            </button>
          </div>
          <span className="live">
            <i />
            {busy ? "Refreshing" : err ? "Stale" : "Auto-refresh"}
          </span>
          <Button
            size="icon-sm"
            variant="ghost"
            aria-label="Refresh"
            onClick={() => setTick((t) => t + 1)}
          >
            <RefreshCw />
          </Button>
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label="Disconnect"
            onClick={logout}
          >
            <LogOut />
          </Button>
        </nav>
      </header>
      {err && <p role="alert">{err}</p>}
      {chat ? (
        <Conversations inbox={data.inbox} token={token} />
      ) : (
        <Explorer data={data} />
      )}
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
