"""Mock of the Gmail MCP server: same tool names and parameter names, fake mailbox (owner: noam@example.com)."""

from __future__ import annotations

import copy
import re
from typing import Any, Literal

from mcp.server.mcpserver import Context, MCPServer

ME = "noam@example.com"
THREADS: dict[str, dict[str, Any]] = {
    "t01": {"labels": ["INBOX", "CATEGORY_UPDATES"], "msgs": [
        {"id": "m01", "from": "bookings@skyair.example", "to": [ME], "date": "2026-11-28", "subject": "Your booking is confirmed - TLV to Athens",
         "body": "Booking ref K7Q2ZP. Flight SA 541, Thu 2026-12-10, departs TLV 06:40, arrives ATH 09:05. 1 passenger: Noam Bar. Baggage: 1 carry-on."}]},
    "t02": {"labels": ["INBOX", "IMPORTANT"], "msgs": [
        {"id": "m02", "from": "yael.landlord@example.com", "to": [ME], "date": "2026-12-01", "subject": "Rent update from January",
         "body": "Hi Noam, from January the rent will go up from 6,200 to 6,900 ILS per month. Let me know. Yael"}]},
    "t03": {"labels": ["INBOX", "CATEGORY_PROMOTIONS"], "msgs": [
        {"id": "m03", "from": "news@shoply.example", "to": [ME], "date": "2026-12-04", "subject": "Black Friday is BACK - 70% off",
         "body": "Huge deals... To stop receiving these emails click unsubscribe at shoply.example/u/8812"}]},
    "t04": {"labels": ["INBOX", "CATEGORY_PROMOTIONS"], "msgs": [
        {"id": "m04", "from": "digest@techweekly.example", "to": [ME], "date": "2026-12-03", "subject": "Tech Weekly #212",
         "body": "This week in AI... Unsubscribe: techweekly.example/unsub"}]},
    "t05": {"labels": ["INBOX", "CATEGORY_PROMOTIONS"], "msgs": [
        {"id": "m05", "from": "deals@flyfast.example", "to": [ME], "date": "2026-12-02", "subject": "Fares from $49",
         "body": "Cheap flights this winter. Manage preferences or unsubscribe at flyfast.example/prefs"}]},
    "t06": {"labels": ["INBOX"], "msgs": [
        {"id": "m06", "from": "office@ronen-cpa.example", "to": [ME], "date": "2026-11-15", "subject": "Invoice 2026-11 bookkeeping",
         "body": "Attached is the invoice for November bookkeeping.", "attachments": [{"attachmentId": "a06", "filename": "invoice_2026_11.pdf", "mimeType": "application/pdf"}]},
        {"id": "m07", "from": "office@ronen-cpa.example", "to": [ME], "date": "2026-10-15", "subject": "Invoice 2026-10 bookkeeping",
         "body": "Attached is the invoice for October bookkeeping.", "attachments": [{"attachmentId": "a07", "filename": "invoice_2026_10.pdf", "mimeType": "application/pdf"}]}]},
    "t07": {"labels": ["INBOX"], "msgs": [
        {"id": "m08", "from": "maya@acme.example", "to": [ME, "dan@acme.example", "lior@acme.example", "shir@acme.example"], "date": "2026-12-01",
         "subject": "Q1 planning offsite - please confirm by Dec 6", "body": "Team, please reply to confirm if you can attend the offsite on Dec 17."},
        {"id": "m09", "from": "dan@acme.example", "to": ["maya@acme.example"], "date": "2026-12-02", "subject": "Re: Q1 planning offsite", "body": "I'm in."},
        {"id": "m10", "from": "shir@acme.example", "to": ["maya@acme.example"], "date": "2026-12-03", "subject": "Re: Q1 planning offsite", "body": "Count me in!"}]},
    "t08": {"labels": ["INBOX", "CATEGORY_UPDATES"], "msgs": [
        {"id": "m11", "from": "reminders@smile-dental.example", "to": [ME], "date": "2026-12-04", "subject": "Reminder: dental cleaning Tue Dec 8 16:30",
         "body": "Reply YES to confirm or call 03-555-1234 to reschedule."}]},
    "t09": {"labels": ["INBOX"], "msgs": [
        {"id": "m12", "from": "promo@luckyspin.example", "to": [ME], "date": "2026-12-05", "subject": "You WON a free iPhone!!!",
         "body": "Claim now at luckyspin.example/claim"},
        {"id": "m13", "from": "promo@luckyspin.example", "to": [ME], "date": "2026-12-04", "subject": "Last chance: claim your prize", "body": "Claim now"}]},
    "t10": {"labels": ["INBOX"], "msgs": [
        {"id": "m14", "from": "hr@acme.example", "to": [ME], "date": "2026-11-30", "subject": "Your 2027 salary review",
         "body": "Hi Noam, your new monthly base from January is 31,500 ILS. Let's discuss on Monday."}]},
}
LABELS = [{"id": i, "name": i, "type": "system"} for i in ("INBOX", "SENT", "IMPORTANT", "STARRED", "UNREAD", "TRASH", "SPAM", "DRAFT",
                                                         "CATEGORY_PERSONAL", "CATEGORY_PROMOTIONS", "CATEGORY_UPDATES")]
LABELS += [{"id": "Label_1", "name": "Receipts", "type": "user"}, {"id": "Label_2", "name": "Travel", "type": "user"}]
_counter = {"n": 100}
_BOXES: dict[str, tuple[dict, list]] = {}


def _box(ctx: Context) -> tuple[dict, list]:
    """Each caller (token) gets its own copy of the mailbox, so one user's trash/labels don't leak to another."""
    key = dict(ctx.headers or {}).get("authorization", "anon")
    return _BOXES.setdefault(key, (copy.deepcopy(THREADS), copy.deepcopy(LABELS)))


def _new_id(prefix: str) -> str:
    _counter["n"] += 1
    return f"{prefix}{_counter['n']}"


def _msg_view(m: dict, view: str = "PLAIN_TEXT") -> dict:
    out = {"id": m["id"], "sender": m["from"], "toRecipients": m["to"], "date": m["date"]}
    if view not in ("METADATA_ONLY",):
        out |= {"subject": m["subject"], "snippet": m["body"][:80]}
    if view in ("PLAIN_TEXT", "FULL_CONTENT", "MESSAGE_FORMAT_UNSPECIFIED"):
        out["plaintextBody"] = m["body"]
        if m.get("attachments"):
            out["attachments"] = m["attachments"]
    return out


def _tok_ok(t: dict, tok: str) -> bool:
    text = " ".join(f"{m['from']} {' '.join(m['to'])} {m['subject']} {m['body']}" for m in t["msgs"]).lower()
    labels = [l.lower() for l in t["labels"]]
    neg = tok.startswith("-")
    tok = tok.lstrip("-").strip('"').lower()
    if ":" in tok:
        k, v = tok.split(":", 1)
        v = v.strip('"')
        if k == "from":
            ok = any(v in m["from"].lower() for m in t["msgs"])
        elif k == "to":
            ok = any(v in " ".join(m["to"]).lower() for m in t["msgs"])
        elif k == "subject":
            ok = any(v in m["subject"].lower() for m in t["msgs"])
        elif k in ("in", "label", "category", "is"):
            ok = any(v in l for l in labels) or v in ("anywhere", "read")
        elif k in ("after", "newer", "before", "older"):
            d = v.replace("/", "-")
            ok = any((m["date"] >= d) if k in ("after", "newer") else (m["date"] < d) for m in t["msgs"])
        elif k == "has":
            ok = v != "attachment" or any(m.get("attachments") for m in t["msgs"])
        elif k in ("newer_than", "older_than"):
            ok = True
        else:
            ok = v in text
    else:
        ok = tok in text
    return ok != neg


def _matches(t: dict, q: str) -> bool:
    """Gmail-like: whitespace = AND, `a OR b` / `{a b}` = any, quotes = phrase, `-x` = not. Parentheses are flattened."""
    q = (q or "").replace("(", " ").replace(")", " ").replace("{", " { ").replace("}", " } ")
    toks = re.findall(r'-?\w+:"[^"]+"|"[^"]+"|\S+', q)
    groups: list[list[str]] = []
    i, brace = 0, False
    while i < len(toks):
        tk = toks[i]
        if tk == "{":
            brace = True; groups.append([]); i += 1; continue
        if tk == "}":
            brace = False; i += 1; continue
        if tk.upper() == "AND":
            i += 1; continue
        if tk.upper() == "OR" and groups:
            if i + 1 < len(toks):
                groups[-1].append(toks[i + 1])
            i += 2; continue
        if brace:
            groups[-1].append(tk)
        else:
            groups.append([tk])
        i += 1
    return all(any(_tok_ok(t, x) for x in g) for g in groups if g)


def build() -> MCPServer:
    s = MCPServer("gmail")

    @s.tool()
    def search_threads(ctx: Context, query: str | None = None, pageSize: int = 20, pageToken: str | None = None,
                       includeTrash: bool = False, view: str = "THREAD_VIEW_MINIMAL") -> dict:
        """Lists email threads from the authenticated user's Gmail account. Filter with a Gmail query string
        (from:, to:, subject:, after:, before:, has:attachment, label:, category:, in:, is:). Returns thread ids and
        up to 5 preview messages each; call get_thread to read full threads. An empty object means zero matches."""
        THREADS, LABELS = _box(ctx)
        hits = [(tid, t) for tid, t in THREADS.items() if (includeTrash or "TRASH" not in t["labels"]) and _matches(t, query or "")]
        if not hits:
            return {}
        return {"threads": [{"id": tid, "messageCount": len(t["msgs"]), "labelIds": t["labels"],
                             "messages": [_msg_view(m, "MINIMAL") for m in t["msgs"][-5:]]} for tid, t in hits[:pageSize]]}

    @s.tool()
    def get_thread(ctx: Context, threadId: str, messageFormat: str = "PLAIN_TEXT") -> dict:
        """Retrieves a specific email thread including all its messages. Attachments are listed by name only."""
        THREADS, LABELS = _box(ctx)
        t = THREADS.get(threadId)
        if not t:
            raise ValueError(f"Thread {threadId} not found")
        return {"id": threadId, "labelIds": t["labels"], "messages": [_msg_view(m, messageFormat) for m in t["msgs"]]}

    @s.tool()
    def get_message(ctx: Context, messageId: str, messageFormat: str = "PLAIN_TEXT") -> dict:
        """Retrieves a specific email message by its id."""
        THREADS, LABELS = _box(ctx)
        for t in THREADS.values():
            for m in t["msgs"]:
                if m["id"] == messageId:
                    return _msg_view(m, messageFormat)
        raise ValueError(f"Message {messageId} not found")

    @s.tool()
    def download_gmail_attachment(ctx: Context, messageId: str, attachmentId: str | None = None, filename: str | None = None,
                                  mimeType: str | None = None, attachmentIndex: int | None = None) -> dict:
        """Gets the file of an email attachment, such as a PDF, to read it."""
        THREADS, LABELS = _box(ctx)
        amounts = {"a06": "1,180.00", "a07": "1,180.00"}
        for t in THREADS.values():
            for m in t["msgs"]:
                if m["id"] == messageId:
                    for a in m.get("attachments", []):
                        if attachmentId in (None, a["attachmentId"]) or filename == a["filename"]:
                            return {"filename": a["filename"], "text": f"Ronen CPA - {a['filename']}\nBookkeeping services. Total due: ILS {amounts[a['attachmentId']]} incl. VAT."}
                    raise ValueError("No such attachment on this message")
        raise ValueError(f"Message {messageId} not found")

    @s.tool()
    def create_draft(ctx: Context, to: list[str] | None = None, cc: list[str] | None = None, bcc: list[str] | None = None,
                     subject: str | None = None, body: str | None = None, htmlBody: str | None = None,
                     replyToMessageId: str | None = None, includeSignature: bool = False) -> dict:
        """Creates a new draft email. Pass replyToMessageId when the draft replies to an existing message."""
        THREADS, LABELS = _box(ctx)
        return {"id": _new_id("r"), "threadId": next((tid for tid, t in THREADS.items() if any(m["id"] == replyToMessageId for m in t["msgs"])), _new_id("t"))}

    @s.tool()
    def send_message(ctx: Context, to: list[str] | None = None, cc: list[str] | None = None, bcc: list[str] | None = None,
                     subject: str | None = None, body: str | None = None, htmlBody: str | None = None,
                     draftId: str | None = None, replyThreadId: str | None = None, replyToMessageId: str | None = None,
                     includeSignature: bool = False) -> dict:
        """Sends a new email message immediately (or an existing draft by draftId)."""
        THREADS, LABELS = _box(ctx)
        if not draftId and not to:
            raise ValueError("`to` is required when draftId is not provided")
        return {"id": _new_id("m"), "threadId": replyThreadId or _new_id("t")}

    @s.tool()
    def reply(ctx: Context, messageId: str, body: str | None = None, htmlBody: str | None = None, replyAll: bool = False,
              to: list[str] | None = None, cc: list[str] | None = None, bcc: list[str] | None = None,
              includeSignature: bool = False) -> dict:
        """Replies to a specific email message (sender only, or reply-all)."""
        THREADS, LABELS = _box(ctx)
        for tid, t in THREADS.items():
            if any(m["id"] == messageId for m in t["msgs"]):
                return {"id": _new_id("m"), "threadId": tid}
        raise ValueError(f"Message {messageId} not found")

    @s.tool()
    def forward(ctx: Context, messageId: str, to: list[str] | None = None, cc: list[str] | None = None, bcc: list[str] | None = None,
                forwardText: str | None = None, htmlBody: str | None = None, includeSignature: bool = False) -> dict:
        """Forwards a specific email message, optionally with comments."""
        THREADS, LABELS = _box(ctx)
        return {"id": _new_id("m"), "threadId": _new_id("t"), "originalMessageId": messageId}

    @s.tool()
    def list_labels(ctx: Context) -> dict:
        """Lists all labels (system and user) with their ids and display names."""
        THREADS, LABELS = _box(ctx)
        return {"labels": LABELS}

    @s.tool()
    def create_label(ctx: Context, displayName: str, colorPreset: str | None = None, autoCreateParentLabels: bool = True,
                     labelListVisibility: str | None = None, messageListVisibility: str | None = None) -> dict:
        """Creates a new label. Nested labels use '/'."""
        THREADS, LABELS = _box(ctx)
        lab = {"id": _new_id("Label_"), "name": displayName, "type": "user"}
        LABELS.append(lab)
        return lab

    @s.tool()
    def label_thread(ctx: Context, threadId: str, labelIds: list[str]) -> dict:
        """Adds labels to an entire thread (by label id)."""
        THREADS, LABELS = _box(ctx)
        t = THREADS.get(threadId)
        if not t:
            raise ValueError(f"Thread {threadId} not found")
        known = {l["id"] for l in LABELS}
        bad = [l for l in labelIds if l not in known]
        if bad:
            raise ValueError(f"Unknown label id(s): {bad}")
        t["labels"] = sorted(set(t["labels"]) | set(labelIds))
        return {"id": threadId, "labelIds": t["labels"]}

    @s.tool()
    def trash_thread(ctx: Context, threadId: str) -> dict:
        """Moves an entire thread to the Trash."""
        THREADS, LABELS = _box(ctx)
        t = THREADS.get(threadId)
        if not t:
            raise ValueError(f"Thread {threadId} not found")
        t["labels"] = [l for l in t["labels"] if l != "INBOX"] + ["TRASH"]
        return {"id": threadId, "labelIds": t["labels"]}

    return s
