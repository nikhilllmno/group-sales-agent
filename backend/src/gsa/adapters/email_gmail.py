"""Gmail email adapter — SMTP send + IMAP read, via app passwords.

Behind a small interface so a vendor/API swap later touches only this file. Two
accounts: 'agent' (the hotel inbox that receives enquiries and sends proposals) and
'client' (the test inbox used to send enquiries and see proposals).
"""
from __future__ import annotations

import email
import imaplib
import re
import smtplib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.header import decode_header, make_header
from email.message import EmailMessage as PyEmail
from email.utils import getaddresses, make_msgid, parseaddr

from gsa.settings import require

SMTP_HOST, SMTP_PORT = "smtp.gmail.com", 587
IMAP_HOST = "imap.gmail.com"


@dataclass(frozen=True)
class EmailMessage:
    from_addr: str
    to_addr: str          # comma-joined recipients
    subject: str
    body: str
    sent_at: str          # ISO
    message_id: str | None = None
    thread_key: str | None = None   # Gmail conversation id (X-GM-THRID), fallback thread link
    cc: tuple[str, ...] = ()
    in_reply_to: str | None = None
    references: tuple[str, ...] = ()
    automated: bool = False   # no-reply sender, mailing list or auto-reply: never a client


def _account(role: str) -> tuple[str, str]:
    role = role.upper()
    addr = require(f"GSA_{role}_EMAIL").strip()
    # Gmail shows app passwords with spaces; pasted copies may carry NBSP (\xa0) too.
    pw = "".join(c for c in require(f"GSA_{role}_APP_PASSWORD") if not c.isspace())
    return addr, pw


class GmailEmailAdapter:
    def send(self, sender_role: str, to_addr: str, subject: str, body: str,
             html: str | None = None,
             attachment: bytes | None = None, attachment_name: str = "proposal.pdf",
             cc: list[str] | None = None, in_reply_to: str | None = None,
             references: list[str] | None = None) -> str:
        """Send one email; returns the Message-ID we stamped on it. In-Reply-To/References
        keep the reply in the client's existing thread."""
        addr, pw = _account(sender_role)
        msg = PyEmail()
        msg["From"], msg["To"], msg["Subject"] = addr, to_addr, subject
        msg["Message-ID"] = make_msgid(domain=addr.split("@")[-1])
        if cc:
            msg["Cc"] = ", ".join(cc)
        if in_reply_to:
            msg["In-Reply-To"] = in_reply_to
        if references:
            msg["References"] = " ".join(references)
        msg.set_content(body)                       # plain-text fallback
        if html:
            msg.add_alternative(html, subtype="html")  # -> multipart/alternative
        if attachment:
            msg.add_attachment(attachment, maintype="application", subtype="pdf",
                               filename=attachment_name)
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as s:
            s.starttls()
            s.login(addr, pw)
            s.send_message(msg)
        return msg["Message-ID"]

    def fetch(self, role: str, from_addrs: list[str] | None = None,
              thread_keys: list[str] | None = None, since_days: int | None = None,
              subject_contains: str | None = None,
              is_known: Callable[[str], bool] | None = None,
              mailboxes: tuple[str, ...] = ("INBOX",)) -> list[EmailMessage]:
        """Read messages from the given mailboxes without marking them read (BODY.PEEK).

        With from_addrs / thread_keys the search is scoped: one per allowed sender (FROM) and one
        per known Gmail thread (X-GM-THRID, so CC'd contacts replying on a tracked thread are
        seen). Without either (a dedicated, open agent inbox) every recent message is read.
        is_known(message_id) skips messages already stored before downloading bodies."""
        addr, pw = _account(role)
        out: list[EmailMessage] = []
        m = imaplib.IMAP4_SSL(IMAP_HOST)
        try:
            m.login(addr, pw)
            for box in mailboxes:
                out += self._fetch_box(m, box, addr, from_addrs, thread_keys, since_days,
                                       subject_contains, is_known)
        finally:
            try:
                m.logout()
            except Exception:
                pass
        return out

    @staticmethod
    def _fetch_box(m, box, addr, from_addrs, thread_keys, since_days, subject_contains,
                   is_known) -> list[EmailMessage]:
        """Search one mailbox (read-only) and parse the matching, not-yet-known messages."""
        out: list[EmailMessage] = []
        m.select(f'"{box}"', readonly=True)
        base = ["SINCE", _imap_date(since_days)] if since_days else []
        if subject_contains:
            base += ["SUBJECT", f'"{subject_contains}"']
        searches = ([base + ["FROM", f'"{a}"'] for a in from_addrs or []]
                    + [base + ["X-GM-THRID", k] for k in thread_keys or []])
        if not from_addrs and not thread_keys:
            searches = [base or ["ALL"]]
        nums, seen = [], set()
        for crit in searches:
            typ, data = m.search(None, *crit)
            for n in data[0].split():
                if n not in seen:
                    seen.add(n)
                    nums.append(n)
        for num in nums:
            if is_known:
                typ, hdr = m.fetch(num, "(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)])")
                mid = email.message_from_bytes(hdr[0][1]).get("Message-ID")
                if mid and is_known(mid.strip()):
                    continue
            typ, raw = m.fetch(num, "(X-GM-THRID BODY.PEEK[])")
            meta = raw[0][0].decode("utf-8", "replace") if raw and raw[0] else ""
            mt = re.search(r"X-GM-THRID (\d+)", meta)
            thread_key = mt.group(1) if mt else None
            msg = email.message_from_bytes(raw[0][1])
            if parseaddr(msg.get("From", ""))[1].lower() == addr.lower():
                continue  # our own mail
            out.append(_parse(msg, thread_key))
        return out


def _imap_date(days_ago: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).strftime("%d-%b-%Y")


def _parse(msg, thread_key: str | None = None) -> EmailMessage:
    subject = str(make_header(decode_header(msg.get("Subject", ""))))
    frm = parseaddr(msg.get("From", ""))[1]
    to = ", ".join(a for _, a in getaddresses(msg.get_all("To", [])) if a)
    cc = tuple(a for _, a in getaddresses(msg.get_all("Cc", [])) if a)
    refs = tuple((msg.get("References") or "").split())
    date_hdr = msg.get("Date", "")
    try:
        sent = email.utils.parsedate_to_datetime(date_hdr).astimezone(timezone.utc).isoformat()
    except Exception:
        sent = datetime.now(timezone.utc).isoformat()
    mid = (msg.get("Message-ID") or "").strip() or None
    irt = (msg.get("In-Reply-To") or "").strip() or None
    return EmailMessage(frm, to, subject, _body(msg), sent, mid, thread_key, cc, irt, refs,
                        _is_automated(msg, frm))


_AUTOMATED_SENDER = re.compile(r"^(no-?reply|do-?not-?reply|mailer-daemon|postmaster|notifications?)[@+.-]", re.I)


def _is_automated(msg, frm: str) -> bool:
    """Machine-sent mail per RFC 3834 / list headers or a no-reply style sender."""
    auto = (msg.get("Auto-Submitted") or "no").strip().lower()
    return bool(auto != "no" or msg.get("List-Unsubscribe") or msg.get("List-Id")
                or (msg.get("Precedence") or "").lower() in ("bulk", "list", "junk")
                or _AUTOMATED_SENDER.match(frm or ""))


def _body(msg) -> str:
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain" and "attachment" not in str(
                part.get("Content-Disposition", "")
            ):
                return part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "replace")
        return ""
    payload = msg.get_payload(decode=True)
    return payload.decode(msg.get_content_charset() or "utf-8", "replace") if payload else ""
