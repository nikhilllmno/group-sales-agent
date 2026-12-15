"""Email agent — the front-desk writer. Numbers are rendered by CODE from the locked
Quote; the AI writes only the surrounding prose (and is told to include no figures),
so it can never invent or alter a price.
"""
from __future__ import annotations

import html as _htmllib

from gsa.agent.extract import _c, _resolve
from gsa.engine.types import Quote


def _esc(s: str) -> str:
    return _htmllib.escape(str(s))

_SIGNOFF_HTML = ("<p style='margin-top:16px'>Warm regards,<br>"
                 "Wyndham Grand Chicago &ndash; Groups &amp; Conventions</p>")


def _wrap_html(inner: str) -> str:
    """Wrap email body HTML in the standard font/colour container."""
    return (f"<div style='font-family:Arial,Helvetica,sans-serif;color:#1a1a1a;"
            f"font-size:14px;line-height:1.55'>{inner}</div>")


def _paras_html(text: str) -> str:
    """Prose (blank-line separated) -> escaped <p> paragraphs."""
    return "".join(f"<p style='margin:0 0 12px'>{_esc(p)}</p>"
                   for p in text.split("\n\n") if p.strip())


def _inr(n: float) -> str:
    """US dollars to the cent, e.g. 84330.35 -> $84,330.35."""
    return ("-" if n < 0 else "") + "$" + f"{abs(n):,.2f}"


def render_quote(quote: Quote) -> str:
    rows = [f"  {l.label:<46} {_inr(l.amount):>16}" for l in quote.lines]
    rows.append("  " + "-" * 62)
    rows.append(f"  {'Subtotal':<46} {_inr(quote.subtotal_pretax):>16}")
    rows.append(f"  {'Taxes (rooms 17.4%, other 11.75%)':<46} {_inr(quote.tax):>16}")
    rows.append(f"  {'TOTAL':<46} {_inr(quote.total):>16}")
    return "PROPOSAL (subject to availability confirmation):\n\n" + "\n".join(rows)


def render_quote_html(quote: Quote) -> str:
    """An HTML table for the line items — aligns correctly in any email client."""
    cell = "padding:5px 0;font-size:14px"
    amt = f"{cell};text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums"
    rows = "".join(
        f'<tr><td style="{cell};padding-right:24px">{_esc(l.label)}</td>'
        f'<td style="{amt}">{_inr(l.amount)}</td></tr>' for l in quote.lines)
    tot = ('<tr><td colspan="2" style="border-top:1px solid #d9d9d6;padding:2px"></td></tr>'
           f'<tr><td style="{cell};padding-right:24px">Subtotal</td><td style="{amt}">{_inr(quote.subtotal_pretax)}</td></tr>'
           f'<tr><td style="{cell};padding-right:24px">Taxes (rooms 17.4%, other 11.75%)</td><td style="{amt}">{_inr(quote.tax)}</td></tr>'
           f'<tr><td style="{cell};padding-right:24px;font-weight:700">Total</td>'
           f'<td style="{amt};font-weight:700">{_inr(quote.total)}</td></tr>')
    return f'<table style="border-collapse:collapse;min-width:380px;margin:6px 0">{rows}{tot}</table>'


def _strip_subject(text: str) -> str:
    """Drop a leading 'Subject: ...' line if the model emits one (the subject is a header,
    set separately, and must not appear in the body)."""
    lines = text.lstrip().split("\n")
    if lines and lines[0].strip().lower().startswith("subject:"):
        lines = lines[1:]
    return "\n".join(lines).strip()


def _prose(instruction: str) -> str:
    from gsa.agent import registry
    cfg = registry.effective("email_composer")
    msg = _c().messages.create(
        model=_resolve(cfg["model"]), max_tokens=700,
        system=cfg["system_prompt"],
        messages=[{"role": "user", "content": instruction}],
    )
    return _strip_subject("".join(b.text for b in msg.content if b.type == "text").strip())


def compose_clarifier(company: str, event: str, questions: list[str]) -> tuple[str, str]:
    """Return (plain_text, html) for a no-quote clarifying reply. The questions are
    rendered once by CODE; the model writes only a lead-in and never lists them."""
    intro = _prose(f"Acknowledge a group enquiry from {company} for a {event}. Thank them warmly, "
                   f"say you'd be glad to prepare a proposal and just need a few details, and end "
                   f"with a single short lead-in line such as 'Could you help confirm the following?'. "
                   f"Do NOT write, list, number, or invent any of the questions yourself - a bulleted "
                   f"list is appended separately below your text.")
    q = "\n".join(f"- {x}" for x in questions)
    plain = f"{intro}\n\n{q}\n\nWarm regards,\nWyndham Grand Chicago - Groups & Conventions"
    q_html = "<ul style='margin:8px 0'>" + "".join(
        f"<li style='margin:3px 0'>{_esc(x)}</li>" for x in questions) + "</ul>"
    html = _wrap_html(_paras_html(intro) + q_html + _SIGNOFF_HTML)
    return plain, html


def _history_block(history: str) -> str:
    return (f"Conversation so far in this email thread (oldest first):\n{history}\n\n"
            if history else "")


def compose_reply(company: str, event: str, client_message: str, catalog: str,
                  needed: list[str], history: str = "", instruction: str = "") -> tuple[str, str]:
    """Conversational reply when we can't quote yet: FIRST answer whatever the client asked
    (using the offerings catalog, no prices), THEN ask for what's still needed. Replaces the
    mechanical clarifier so the agent no longer ignores client questions."""
    needed_txt = "; ".join(needed) if needed else "nothing further right now"
    intro = _prose(
        f"{_history_block(history)}A prospective client for a {event} just wrote:\n\"{client_message}\"\n\n"
        f"What our hotel offers (names only - do NOT state any price, rate, capacity number or "
        f"figure):\n{catalog}\n\n"
        f"Details we still need from them: {needed_txt}.\n\n"
        f"Write a warm, concise reply that FIRST directly answers whatever the client asked, using "
        f"only the offerings above, THEN asks for the still-needed details as a short bulleted list. "
        f"Skip anything we already know; never repeat a question. No prices or figures."
        + (f" Follow this instruction from the sales manager: {instruction}." if instruction else ""))
    plain = f"{intro}\n\nWarm regards,\nWyndham Grand Chicago - Groups & Conventions"
    html = _wrap_html(_paras_html(intro) + _SIGNOFF_HTML)
    return plain, html


def build_proposal(company: str, event: str, quote: Quote,
                   open_questions: list[str], assumptions: list[str],
                   instruction: str = "", history: str = "") -> tuple[str, str]:
    """Return (plain_text, html) versions of the proposal email. Numbers are
    code-rendered from the locked quote in both."""
    extra = (f" Follow this instruction from the sales manager: {instruction}." if instruction else "")
    intro = _prose(f"{_history_block(history)}Write a warm cover note for a draft proposal to {company} for their {event}. "
                   f"Say the itemised proposal is below and it is subject to availability. "
                   f"Do not mention any amounts. Do not repeat questions already answered. They emailed "
                   f"us: do not say 'as discussed' or imply any call, meeting or earlier conversation.{extra}")

    a = ("\n\nWe've assumed: " + "; ".join(assumptions) + ".") if assumptions else ""
    q = ("\n\nTo firm this up, could you confirm:\n" + "\n".join(f"- {x}" for x in open_questions)
         ) if open_questions else ""
    plain = f"{intro}\n\n{render_quote(quote)}{a}{q}\n\nWarm regards,\nWyndham Grand Chicago - Groups & Conventions"

    a_html = (f"<p style='color:#6b6b6b;font-size:13px'>We've assumed: "
              f"{_esc('; '.join(assumptions))}.</p>") if assumptions else ""
    q_html = ("<p style='margin:14px 0 4px'>To firm this up, could you confirm:</p>"
              "<ul style='margin:8px 0'>"
              + "".join(f"<li style='margin:3px 0'>{_esc(x)}</li>" for x in open_questions)
              + "</ul>") if open_questions else ""
    html = _wrap_html(
        _paras_html(intro)
        + "<p style='font-weight:600;margin:16px 0 2px'>Proposal "
          "<span style='font-weight:400;color:#6b6b6b'>(subject to availability)</span></p>"
        + render_quote_html(quote) + a_html + q_html + _SIGNOFF_HTML)
    return plain, html


def compose_proposal_email(company: str, event: str, quote: Quote,
                           open_questions: list[str], assumptions: list[str],
                           instruction: str = "") -> str:
    return build_proposal(company, event, quote, open_questions, assumptions, instruction)[0]
