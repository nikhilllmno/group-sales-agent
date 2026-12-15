"""Threading: replies join their deal; reply-all envelopes keep one Gmail thread."""
from gsa.agent import email_threads as t


class FakeDB:
    def __init__(self, emails=(), enquiries=()):
        self.tables = {"gs_emails": list(emails), "gs_enquiries": list(enquiries)}

    def select(self, table, select=None, order=None, limit=None, **eq):
        rows = [r for r in self.tables[table] if all(r.get(k) == v for k, v in eq.items())]
        return rows[:limit] if limit else rows


DB = FakeDB(
    emails=[{"thread_id": "T1", "message_id": "<a@x>"}, {"thread_id": "T1", "message_id": "<b@agent>"}],
    enquiries=[{"thread_id": "T1"}, {"thread_id": "999"}],
)


def test_resolve_by_in_reply_to():
    assert t.resolve_thread(DB, "<b@agent>", [], "new-thrid") == "T1"


def test_resolve_by_references_when_in_reply_to_unknown():
    assert t.resolve_thread(DB, "<zzz@y>", ["<a@x>", "<unknown@y>"], None) == "T1"


def test_resolve_falls_back_to_gmail_thread_id():
    assert t.resolve_thread(DB, None, [], "999") == "999"


def test_resolve_new_thread():
    assert t.resolve_thread(DB, "<nope@y>", [], "123") is None


def test_reply_subject_does_not_double_prefix():
    assert t.reply_subject("RE: Re: Fwd: Offsite") == "Re: Offsite"
    assert t.reply_subject("Offsite") == "Re: Offsite"


def test_reply_envelope_reply_all_minus_agent():
    emails = [
        {"direction": "inbound", "from_addr": "ea@co.com", "to_addr": "agent@h.com",
         "cc_addrs": [], "message_id": "<1@co>"},
        {"direction": "outbound", "from_addr": "agent@h.com", "to_addr": "ea@co.com",
         "cc_addrs": [], "message_id": "<2@h>"},
        {"direction": "inbound", "from_addr": "boss@co.com", "to_addr": "Agent@H.com, ea@co.com",
         "cc_addrs": ["fin@co.com", "boss@co.com"], "message_id": "<3@co>"},
    ]
    env = t.reply_envelope(emails, "agent@h.com", "Offsite")
    assert env["to"] == "boss@co.com"
    assert env["cc"] == ["ea@co.com", "fin@co.com"]
    assert env["in_reply_to"] == "<3@co>"
    assert env["references"] == ["<1@co>", "<2@h>", "<3@co>"]
    assert env["subject"] == "Re: Offsite"


def test_strip_quoted_gmail_reply():
    body = "Make it 120 guests.\n\nOn Tue, 1 Sep 2026 at 10:00, Hotel <agent@h.com>\nwrote:\n> old text\n> more"
    assert t.strip_quoted(body) == "Make it 120 guests."


def test_strip_quoted_outlook_and_angle_lines():
    body = "Dates are fine.\n> inline quote\n\n-----Original Message-----\nFrom: x"
    assert t.strip_quoted(body) == "Dates are fine."


def test_transcript_orders_and_labels():
    emails = [{"direction": "inbound", "from_addr": "c@co", "sent_at": "d1", "body": "Hi"},
              {"direction": "outbound", "from_addr": "a@h", "sent_at": "d2", "body": "Hello"}]
    out = t.transcript(emails)
    assert out.index("CLIENT c@co") < out.index("HOTEL a@h")


def test_parse_reads_threading_headers():
    import email as pyemail
    from gsa.adapters.email_gmail import _parse
    raw = (b"From: Boss <boss@co.com>\r\nTo: agent@h.com, ea@co.com\r\nCc: fin@co.com\r\n"
           b"Subject: Re: Offsite\r\nMessage-ID: <3@co>\r\nIn-Reply-To: <2@h>\r\n"
           b"References: <1@co> <2@h>\r\nDate: Tue, 01 Sep 2026 10:00:00 +0000\r\n\r\nYes.\r\n")
    m = _parse(pyemail.message_from_bytes(raw), "777")
    assert (m.from_addr, m.to_addr, m.cc) == ("boss@co.com", "agent@h.com, ea@co.com", ("fin@co.com",))
    assert (m.message_id, m.in_reply_to, m.references, m.thread_key) == ("<3@co>", "<2@h>", ("<1@co>", "<2@h>"), "777")


def _msg(frm, irt=None, refs=(), thrid=None, mid="<new@co>"):
    from gsa.adapters.email_gmail import EmailMessage
    return EmailMessage(frm, "agent@h.com", "s", "b", "d", mid, thrid, (), irt, tuple(refs))


ALLOWED = {"client@co.com"}


def test_route_cc_reply_on_known_thread_is_accepted():
    assert t.route_message(DB, _msg("colleague@co.com", irt="<b@agent>"), ALLOWED) == "T1"


def test_route_new_thread_from_unlisted_sender_is_skipped():
    assert t.route_message(DB, _msg("spam@x.com", thrid="555"), ALLOWED) is None


def test_route_new_thread_from_allowlisted_sender_uses_gmail_thread():
    assert t.route_message(DB, _msg("Client@co.com", thrid="555"), ALLOWED) == "555"


def test_route_open_inbox_accepts_any_new_sender():
    assert t.route_message(DB, _msg("stranger@anywhere.com", thrid="555"), None) == "555"


def test_route_skips_automated_mail_even_in_open_inbox():
    from dataclasses import replace
    m = replace(_msg("alerts@google.com", thrid="556"), automated=True)
    assert t.route_message(DB, m, None) is None


def test_parse_flags_automated_mail():
    import email as pyemail
    from gsa.adapters.email_gmail import _parse
    def parsed(headers):
        raw = ("From: X <%s>\r\nTo: a@h.com\r\nSubject: s\r\nMessage-ID: <m@x>\r\n%s\r\nbody\r\n" % headers)
        return _parse(pyemail.message_from_string(raw))
    assert parsed(("no-reply@accounts.google.com", "")).automated
    assert parsed(("news@shop.com", "List-Unsubscribe: <mailto:u@shop.com>\r\n")).automated
    assert parsed(("bot@x.com", "Auto-Submitted: auto-replied\r\n")).automated
    assert not parsed(("olivia@northwind.com", "")).automated


def test_reply_without_headers_joins_same_sender_same_subject():
    from dataclasses import replace
    db = FakeDB(enquiries=[{"thread_id": "T9", "client_email": "sarah@co.com", "subject": "Wedding block"}])
    reply = replace(_msg("sarah@co.com", thrid="888"), subject="Re: Wedding block")
    assert t.route_message(db, reply, None) == "T9"
    other = replace(_msg("eve@co.com", thrid="889"), subject="Re: Wedding block")
    assert t.route_message(db, other, None) == "889"           # different sender: new thread
    fresh = replace(_msg("sarah@co.com", thrid="890"), subject="Wedding block")
    assert t.route_message(db, fresh, None) == "890"            # not a reply: new thread
