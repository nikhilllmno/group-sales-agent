"""Master orchestrator query path: answer or escalate, and the owner's Slack loop."""
import hashlib
import hmac
import time

import pytest

from gsa.adapters import slack
from gsa.adapters.email_gmail import EmailMessage
from gsa.agent.guest_queries import QueryDesk


class FakeDB:
    def __init__(self):
        self.t = {k: [] for k in ("gs_enquiries", "gs_emails", "gs_audit", "gs_kb_docs")}
        self.t["gs_kb_docs"].append({"hotel_id": "wyndham_grand_chicago", "content": "Parking: valet $65/night."})

    def select(self, table, select=None, order=None, limit=None, **eq):
        return [r for r in self.t[table] if all(r.get(k) == v for k, v in eq.items())]

    def insert(self, table, rows):
        self.t[table].extend(dict(r) for r in rows)
        return rows

    def update(self, table, patch, **eq):
        for r in self.select(table, **eq):
            r.update(patch)


class FakeEmail:
    def __init__(self):
        self.sent = []

    def send(self, role, to, subject, body, **kw):
        self.sent.append({"to": to, "subject": subject, "body": body, **kw})
        return f"<out{len(self.sent)}@agent>"


class FakeSlack:
    def __init__(self):
        self.posts = []

    def post(self, text, thread_ts=None):
        self.posts.append((text, thread_ts))
        return "1700.001"

    @staticmethod
    def owners():
        return {"UOWNER"}


class FakeAgent:
    SIGNOFF = "\n\nWarm regards,\nWyndham Grand Chicago"

    def __init__(self, action):
        self.action = action

    def answer_or_escalate(self, history, latest, kb):
        assert "valet" in kb
        if self.action == "reply":
            return "reply_to_guest", {"body": "Hi Ana,\n\nValet parking is $65 per night."}
        return "escalate_to_owner", {"question_summary": "Can they bring a 40kg dog?",
                                     "holding_reply": "Hi Ana,\n\nWe're checking and will reply shortly."}

    def draft_from_owner(self, history, question, notes, prev, kb):
        return f"Hi Ana,\n\n{notes}"


@pytest.fixture(autouse=True)
def agent_email(monkeypatch):
    monkeypatch.setenv("GSA_AGENT_EMAIL", "salesagent@h.com")


def _msg():
    return EmailMessage("ana@guest.com", "salesagent@h.com", "Parking?", "Do you have parking?", "2027-01-01",
                        "<in1@guest>", "555")


def _desk(action):
    db, em, sl = FakeDB(), FakeEmail(), FakeSlack()
    desk = QueryDesk(db, em, sl, FakeAgent(action))
    desk.store("555", _msg(), "query", {"category": "query", "reason": "parking"})
    return desk, db, em, sl


def test_answerable_query_is_auto_sent_in_thread():
    desk, db, em, sl = _desk("reply")
    assert desk.handle("555", _msg()) == "answered"
    assert em.sent[0]["to"] == "ana@guest.com" and em.sent[0]["in_reply_to"] == "<in1@guest>"
    assert em.sent[0]["subject"] == "Re: Parking?" and "Valet parking is $65" in em.sent[0]["body"]
    assert sl.posts == [] and db.t["gs_enquiries"][0]["query"]["status"] == "answered"


def test_unanswerable_query_sends_ack_and_posts_to_slack():
    desk, db, em, sl = _desk("escalate")
    assert desk.handle("555", _msg()) == "escalated"
    assert "checking" in em.sent[0]["body"]
    assert "Can they bring a 40kg dog?" in sl.posts[0][0] and sl.posts[0][1] is None
    e = db.t["gs_enquiries"][0]
    assert e["slack_ts"] == "1700.001" and e["query"]["status"] == "awaiting_owner"


def test_owner_answer_drafts_then_send_emails_guest():
    desk, db, em, sl = _desk("escalate")
    desk.handle("555", _msg())
    assert desk.on_owner_message("1700.001", "UOWNER", "Yes, dogs up to 50kg, $100 fee.") == "drafted"
    assert "dogs up to 50kg" in sl.posts[-1][0] and sl.posts[-1][1] == "1700.001"
    assert desk.on_owner_message("1700.001", "UOWNER", "send") == "sent"
    assert "dogs up to 50kg" in em.sent[-1]["body"] and len(em.sent) == 2
    assert db.t["gs_enquiries"][0]["query"]["status"] == "sent"


def test_send_without_draft_and_strangers_are_handled():
    desk, db, em, sl = _desk("escalate")
    desk.handle("555", _msg())
    assert desk.on_owner_message("1700.001", "USOMEONE", "send") == "ignored: not an owner"
    assert desk.on_owner_message("1700.001", "UOWNER", "send") == "no draft"
    assert desk.on_owner_message("9999.000", "UOWNER", "hi") == "ignored: not a query thread"
    assert len(em.sent) == 1   # only the acknowledgement


def _sign(secret, ts, body):
    return "v0=" + hmac.new(secret.encode(), f"v0:{ts}:".encode() + body, hashlib.sha256).hexdigest()


def test_slack_signature(monkeypatch):
    monkeypatch.setenv("SLACK_SIGNING_SECRET", "s3cret")
    ts, body = str(int(time.time())), b'{"type":"event_callback"}'
    assert slack.verify(_sign("s3cret", ts, body), ts, body)
    assert not slack.verify(_sign("wrong", ts, body), ts, body)
    old = str(int(time.time()) - 600)
    assert not slack.verify(_sign("s3cret", old, body), old, body)


def test_slack_down_means_no_ack_and_a_visible_failure():
    desk, db, em, sl = _desk("escalate")
    def boom(text, thread_ts=None):
        raise RuntimeError("SLACK_BOT_TOKEN missing")
    sl.post = boom
    assert desk.handle("555", _msg()) == "escalation_failed"
    assert em.sent == []
    assert db.t["gs_enquiries"][0]["query"]["status"] == "escalation_failed"


def test_strip_signoff_removes_model_closing():
    from gsa.agent.query_agent import strip_signoff
    body = "Hello Nikhil,\n\nYes, we can arrange it.\n\nWarm regards,\nContigo Ranch Guest Relations"
    assert strip_signoff(body) == "Hello Nikhil,\n\nYes, we can arrange it."
    assert strip_signoff("Hi,\n\nSee you soon.\n\nBest,") == "Hi,\n\nSee you soon."
    keep = "Hi,\n\nThanks for asking! Parking is valet only."
    assert strip_signoff(keep) == keep


def test_strip_signoff_removes_markdown_bold():
    from gsa.agent.query_agent import strip_signoff
    assert strip_signoff("Hi,\n\n**Parking:** valet only.") == "Hi,\n\nParking: valet only."
