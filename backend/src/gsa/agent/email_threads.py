"""Email threading: map a message to its deal and build reply-all envelopes.

One email thread = one deal. Replies are linked by RFC 5322 headers (In-Reply-To /
References -> a stored gs_emails.message_id); Gmail's X-GM-THRID is the fallback.
"""
from __future__ import annotations

import re

_RE_PREFIX = re.compile(r"^\s*((re|fwd?|aw)\s*:\s*)+", re.I)
_GMAIL_QUOTE = re.compile(r"\n[^\n]*\bOn\b[^\n]*(\n[^\n]*)?\bwrote:\s*\n", re.I)
_OUTLOOK_QUOTE = re.compile(r"\n\s*(-{2,}\s*Original Message\s*-{2,}|From:[^\n]*\n\s*Sent:)", re.I)


def resolve_thread(db, in_reply_to: str | None, references: list[str],
                   thread_key: str | None) -> str | None:
    """Return the deal thread_id this message belongs to, or None for a new thread."""
    for mid in [in_reply_to, *reversed(references)]:
        if mid:
            rows = db.select("gs_emails", select="thread_id", message_id=mid, limit=1)
            if rows:
                return rows[0]["thread_id"]
    if thread_key and db.select("gs_enquiries", select="thread_id", thread_id=thread_key):
        return thread_key
    return None


def route_message(db, msg, allowed: set[str] | None) -> str | None:
    """Thread id for an inbound message, or None to skip it. Automated mail (no-reply senders,
    mailing lists, auto-replies) is always skipped. Replies on a tracked thread are accepted from
    anyone (CC'd contacts); a NEW thread must come from an allowlisted sender, unless allowed is
    None (open inbox: anyone may start one)."""
    if msg.automated:
        return None
    tid = resolve_thread(db, msg.in_reply_to, list(msg.references), msg.thread_key) or _same_subject(db, msg)
    if tid:
        return tid
    if allowed is not None and msg.from_addr.lower() not in allowed:
        return None
    return msg.thread_key or msg.message_id


def _same_subject(db, msg) -> str | None:
    """Last resort for a reply ("Re: ...") whose mail client dropped the threading headers:
    the same sender's existing deal with the same subject."""
    subject = base_subject(msg.subject)
    if not subject or subject == (msg.subject or "").strip():  # not a reply
        return None
    rows = db.select("gs_enquiries", client_email=msg.from_addr, subject=subject)
    return rows[0]["thread_id"] if rows else None


def base_subject(subject: str | None) -> str:
    """Subject without any leading Re:/Fwd: prefixes."""
    return _RE_PREFIX.sub("", subject or "").strip()


def reply_subject(subject: str | None) -> str:
    return f"Re: {base_subject(subject)}"


def _split(addrs: str | None) -> list[str]:
    return [a.strip() for a in (addrs or "").split(",") if a.strip()]


def reply_envelope(emails: list[dict], agent_addr: str, subject: str | None) -> dict:
    """Reply-all to the latest inbound message: To = its sender, Cc = everyone else on it
    (minus the agent). Threads with In-Reply-To + the full References chain."""
    agent = agent_addr.lower()
    last_in = [e for e in emails if e["direction"] == "inbound"][-1]
    to = last_in["from_addr"]
    cc: list[str] = []
    for a in _split(last_in.get("to_addr")) + list(last_in.get("cc_addrs") or []):
        if a.lower() not in (agent, to.lower()) and a.lower() not in [c.lower() for c in cc]:
            cc.append(a)
    ids = [e["message_id"] for e in emails if e.get("message_id")]
    return {"subject": reply_subject(subject), "to": to, "cc": cc,
            "in_reply_to": ids[-1] if ids else None, "references": ids}


def strip_quoted(body: str | None) -> str:
    """Drop quoted history from a reply so each message holds only its new text."""
    text = "\n" + (body or "").replace("\r\n", "\n")
    for pat in (_GMAIL_QUOTE, _OUTLOOK_QUOTE):
        m = pat.search(text)
        if m:
            text = text[:m.start()]
    lines = [ln for ln in text.split("\n") if not ln.lstrip().startswith(">")]
    return "\n".join(lines).strip()


def transcript(emails: list[dict]) -> str:
    """Chronological thread history (quoted text stripped) for the model."""
    parts = []
    for e in emails:
        who = "CLIENT" if e["direction"] == "inbound" else "HOTEL"
        parts.append(f"[{who} {e.get('from_addr') or ''} | {e.get('sent_at') or ''}]\n"
                     f"{strip_quoted(e.get('body'))}")
    return "\n\n".join(parts)
