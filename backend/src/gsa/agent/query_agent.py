"""Master-orchestrator AI steps for guest email: classify a new email (query / group sales /
other), answer a guest query from the knowledge base or escalate it to the owner, and draft the
guest email from the owner's Slack answer. Each is one Claude call; prompts and models are
editable in the console (agent/registry.py).
"""
from __future__ import annotations

import re

from gsa.agent.extract import _c, _resolve

CATEGORIES = ["query", "group_sales", "other"]

_CLASSIFY_TOOL = {
    "name": "classify_email",
    "description": "Record which kind of email this is.",
    "input_schema": {
        "type": "object",
        "properties": {
            "category": {"type": "string", "enum": CATEGORIES,
                         "description": "group_sales: a request for a group booking or event (several "
                                        "rooms, a meeting, conference, wedding, offsite...), even if it "
                                        "also asks questions. query: a guest question about the hotel "
                                        "(facilities, policies, directions, an individual stay...). other: "
                                        "spam, marketing, vendor pitches, job applications, anything else."},
            "reason": {"type": "string", "description": "one short sentence"},
        },
        "required": ["category", "reason"],
    },
}

_REPLY_TOOL = {
    "name": "reply_to_guest",
    "description": "Answer the guest. Use ONLY when every fact you state is in the knowledge base.",
    "input_schema": {"type": "object", "required": ["body"], "properties": {
        "body": {"type": "string", "description": "the full email body: greeting, answer, no signature"}}},
}

_ESCALATE_TOOL = {
    "name": "escalate_to_owner",
    "description": "Hand the question to the hotel owner when the knowledge base does not fully answer it.",
    "input_schema": {"type": "object", "required": ["question_summary", "holding_reply"], "properties": {
        "question_summary": {"type": "string", "description": "what the guest is asking, in one or two "
                                                              "sentences, for the owner"},
        "holding_reply": {"type": "string", "description": "a short, warm email body telling the guest we "
                                                           "are checking and will reply shortly; no promises, "
                                                           "no signature"}}},
}

SIGNOFF = "\n\nWarm regards,\nWyndham Grand Chicago"
_CLOSING = re.compile(r"\n[ \t]*(warm(est)? regards|kind regards|best regards|best wishes|regards|best|"
                      r"sincerely|cheers|thanks|thank you|many thanks|warmly)[ \t]*,?[ \t]*(\n[^\n]*){0,3}\Z",
                      re.IGNORECASE)


def strip_signoff(body: str) -> str:
    """Drop a closing the model added anyway ("Warm regards,\\n<name>"); SIGNOFF is appended once.
    Markdown emphasis is removed too: guests get plain-text email, where ** shows literally."""
    return _CLOSING.sub("", re.sub(r"\*\*|__", "", body).rstrip()).rstrip()


def _call(agent_id: str, system_extra: str, user: str, tools: list[dict] | None = None,
          tool_choice: dict | None = None):
    from gsa.agent import registry
    cfg = registry.effective(agent_id)
    kwargs = {"tools": tools, "tool_choice": tool_choice} if tools else {}
    return _c().messages.create(model=_resolve(cfg["model"]), max_tokens=1500,
                                system=cfg["system_prompt"] + system_extra,
                                messages=[{"role": "user", "content": user}], **kwargs)


def _tool_use(msg) -> tuple[str, dict]:
    for b in msg.content:
        if b.type == "tool_use":
            return b.name, dict(b.input)
    raise ValueError("model did not call a tool")


def _kb_block(kb: str) -> str:
    return f"\n\n# Knowledge base (the only source of facts)\n{kb.strip() or '(empty)'}"


def classify(subject: str, body: str) -> dict:
    """{"category": query | group_sales | other, "reason": str} for a NEW email thread."""
    from gsa.agent import registry
    msg = _call("email_classifier", "", f"Subject: {subject}\n\n{body}",
                [registry.tool("classify_email")], {"type": "tool", "name": "classify_email"})
    _, out = _tool_use(msg)
    if out.get("category") not in CATEGORIES:
        raise ValueError(f"bad category {out.get('category')!r}")
    return out


def answer_or_escalate(history: str, latest: str, kb: str) -> tuple[str, dict]:
    """("reply_to_guest", {body}) or ("escalate_to_owner", {question_summary, holding_reply})."""
    from gsa.agent import registry
    msg = _call("email_query_agent", _kb_block(kb),
                f"Conversation so far (oldest first):\n{history or '(none)'}\n\n"
                f"Guest's latest email:\n{latest}",
                [registry.tool("reply_to_guest"), registry.tool("escalate_to_owner")], {"type": "any"})
    action, out = _tool_use(msg)
    for k in ("body", "holding_reply"):
        if k in out:
            out[k] = strip_signoff(out[k])
    return action, out


def draft_from_owner(history: str, question: str, owner_notes: str, prev_draft: str, kb: str) -> str:
    """Guest email body written from the owner's Slack answer (and earlier draft, if revising)."""
    revise = f"\n\nPrevious draft (revise it as the owner asks):\n{prev_draft}" if prev_draft else ""
    msg = _call("owner_reply_drafter", _kb_block(kb),
                f"Guest conversation (oldest first):\n{history}\n\nWhat the guest is asking: {question}\n\n"
                f"Owner's answer / instructions:\n{owner_notes}{revise}\n\nReturn ONLY the email body.")
    return strip_signoff("".join(b.text for b in msg.content if b.type == "text"))
