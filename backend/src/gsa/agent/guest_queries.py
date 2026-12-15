"""Guest-query desk: what happens to an email the master orchestrator classified as a query,
and to the owner's replies in its Slack thread.

query state (gs_enquiries.query): {status, question, draft, owner_notes, classification}
status: answered | awaiting_owner | draft_on_slack | sent | escalation_failed
"""
from __future__ import annotations

from datetime import datetime, timezone

from gsa.agent import query_agent
from gsa.agent.compose import _wrap_html
from gsa.agent.correct import text_html
from gsa.agent.email_threads import base_subject, strip_quoted, transcript
from gsa.agent.outbox import send_in_thread

HOTEL_ID = "wyndham_grand_chicago"


class QueryDesk:
    def __init__(self, db, email, slack, agent=query_agent):
        self.db, self.email, self.slack, self.agent = db, email, slack, agent

    # ---- inbound email ----
    def store(self, tid: str, m, kind: str, classification: dict | None = None) -> None:
        """Create the deal (if new) and record the inbound email."""
        if not self.db.select("gs_enquiries", thread_id=tid):
            self.db.insert("gs_enquiries", [{
                "thread_id": tid, "hotel_id": HOTEL_ID, "channel": "email", "kind": kind,
                "status": "QUERY" if kind == "query" else "IGNORED", "client_email": m.from_addr,
                "subject": base_subject(m.subject), "company": m.from_addr.split("@")[-1],
                "query": {"classification": classification} if classification else None}])
        self.db.insert("gs_emails", [{"thread_id": tid, "direction": "inbound", "from_addr": m.from_addr,
                       "to_addr": m.to_addr, "cc_addrs": list(m.cc), "subject": m.subject, "body": m.body,
                       "sent_at": m.sent_at, "message_id": m.message_id, "in_reply_to": m.in_reply_to,
                       "refs": list(m.references)}])

    def handle(self, tid: str, m) -> str:
        """Answer from the knowledge base (auto-sent) or acknowledge + escalate to Slack."""
        e = self.db.select("gs_enquiries", thread_id=tid)[0]
        emails = self.db.select("gs_emails", thread_id=tid, order="created_at.asc")
        history = transcript(emails[:-1])
        latest = strip_quoted(m.body) or m.body
        action, out = self.agent.answer_or_escalate(history, latest, self.kb())
        state = dict(e.get("query") or {})
        if action == "reply_to_guest":
            self._send(tid, e, out["body"], "query_answered")
            self._update(tid, state | {"status": "answered"})
            return "answered"
        try:   # reach the owner first; only then promise the guest an answer
            ts = self.slack.post(self._slack_intro(e, m, out["question_summary"]), thread_ts=e.get("slack_ts"))
        except Exception as exc:
            self._update(tid, state | {"status": "escalation_failed", "question": out["question_summary"],
                                        "error": str(exc)})
            return "escalation_failed"
        self._send(tid, e, out["holding_reply"], "query_ack")
        self._update(tid, state | {"status": "awaiting_owner", "question": out["question_summary"],
                                    "draft": None, "owner_notes": None},
                     slack_ts=e.get("slack_ts") or ts)
        return "escalated"

    # ---- Slack thread ----
    def on_owner_message(self, thread_ts: str, user: str, text: str) -> str:
        """Owner's reply in a query thread: 'send' sends the pending draft; anything else is the
        answer (or changes) and produces a new draft in the thread."""
        if user not in self.slack.owners():
            return "ignored: not an owner"
        rows = self.db.select("gs_enquiries", slack_ts=thread_ts)
        if not rows:
            return "ignored: not a query thread"
        e = rows[0]
        state = dict(e.get("query") or {})
        if text.strip().lower().rstrip(".!") == "send":
            if not state.get("draft"):
                self.slack.post("There is no draft yet. Reply with the answer first.", thread_ts=thread_ts)
                return "no draft"
            self._send(e["thread_id"], e, state["draft"], "query_sent")
            self._update(e["thread_id"], state | {"status": "sent"})
            self.slack.post(f"Sent to {e['client_email']}.", thread_ts=thread_ts)
            return "sent"
        emails = self.db.select("gs_emails", thread_id=e["thread_id"], order="created_at.asc")
        notes = "\n".join(x for x in (state.get("owner_notes"), text) if x)
        draft = self.agent.draft_from_owner(transcript(emails), state.get("question") or "", text,
                                            state.get("draft") or "", self.kb())
        self._update(e["thread_id"], state | {"status": "draft_on_slack", "draft": draft, "owner_notes": notes})
        self.slack.post(f"Draft reply to {e['client_email']}:\n\n{draft}{query_agent.SIGNOFF}\n\n"
                        "Reply `send` to email it, or reply with changes.", thread_ts=thread_ts)
        return "drafted"

    # ---- helpers ----
    def kb(self) -> str:
        rows = self.db.select("gs_kb_docs", hotel_id=HOTEL_ID)
        return rows[0]["content"] if rows else ""

    def _send(self, tid: str, e: dict, body: str, event: str) -> None:
        full = body.strip() + query_agent.SIGNOFF
        send_in_thread(self.db, self.email, tid, full, html=_wrap_html(text_html(full)),
                       subject=e.get("subject"), event=event)

    def _update(self, tid: str, state: dict, **cols) -> None:
        self.db.update("gs_enquiries", {"query": state, **cols,
                                        "updated_at": datetime.now(timezone.utc).isoformat()}, thread_id=tid)

    @staticmethod
    def _slack_intro(e: dict, m, question: str) -> str:
        body = (strip_quoted(m.body) or m.body).strip()
        quoted = "\n".join(f"> {line}" for line in body.splitlines()[:25])
        return (f"*Guest question* from {m.from_addr} - _{e.get('subject')}_\n"
                f"*They are asking:* {question}\n{quoted}\n\n"
                "Reply in this thread with the answer; I'll draft the email for you to approve.")
