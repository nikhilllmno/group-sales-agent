"""Send an email as a reply-all in a deal's Gmail thread and record it (outbound row + audit).
Shared by the group-sales Send button and the guest-query flow.
"""
from __future__ import annotations

from datetime import datetime, timezone

from gsa.agent.email_threads import reply_envelope
from gsa.settings import require


def send_in_thread(db, email, tid: str, body: str, html: str | None = None, subject: str | None = None,
                   attachment: bytes | None = None, attachment_name: str = "proposal.pdf",
                   event: str = "sent") -> dict:
    """Reply-all to the latest inbound message of thread `tid`; returns the envelope used."""
    emails = db.select("gs_emails", thread_id=tid, order="created_at.asc")
    if not any(e["direction"] == "inbound" for e in emails):
        raise ValueError("not an email thread")
    agent_addr = require("GSA_AGENT_EMAIL")
    env_ = reply_envelope(emails, agent_addr, subject)
    if any(r.lower().endswith(".example") for r in [env_["to"], *env_["cc"]]):
        raise ValueError("demo lead (.example address): not sent")
    mid = email.send("agent", env_["to"], env_["subject"], body, html=html, attachment=attachment,
                     attachment_name=attachment_name, cc=env_["cc"], in_reply_to=env_["in_reply_to"],
                     references=env_["references"])
    db.insert("gs_emails", [{"thread_id": tid, "direction": "outbound", "to_addr": env_["to"],
              "cc_addrs": env_["cc"], "from_addr": agent_addr, "subject": env_["subject"],
              "body": body, "html": html, "sent_at": datetime.now(timezone.utc).isoformat(),
              "message_id": mid, "in_reply_to": env_["in_reply_to"], "refs": env_["references"]}])
    db.insert("gs_audit", [{"thread_id": tid, "event": event,
              "payload": {"to": env_["to"], "cc": env_["cc"], "message_id": mid}}])
    return {**env_, "message_id": mid}
