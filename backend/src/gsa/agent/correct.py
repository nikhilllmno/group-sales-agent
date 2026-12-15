"""Email Corrector: applies a manager's instruction to the CURRENT draft (including any manual
edits), changing only what was asked. The itemised price table is a [[QUOTE]] token the model
must keep; code renders the table from the engine quote, so the model never writes it. Amounts
the model writes elsewhere are checked against the quote and the existing text.
"""
from __future__ import annotations

import re

from gsa.agent.compose import _esc, _wrap_html, render_quote, render_quote_html
from gsa.agent.extract import _c, _resolve
from gsa.engine.types import Quote

TOKEN = "[[QUOTE]]"
_MONEY = re.compile(r"\$\s?\d[\d,]*(?:\.\d{1,2})?")
_SIGNOFF = "Warm regards,\nWyndham Grand Chicago - Groups & Conventions"


def amounts(text: str) -> set[str]:
    """Dollar amounts in text, normalised (e.g. '$1,125.20' -> '1125.2')."""
    return {_norm(m) for m in _MONEY.findall(text or "")}


def _norm(m: str) -> str:
    v = float(m.replace("$", "").replace(",", "").strip())
    return f"{v:g}" if v != int(v) else str(int(v))


def money(flag: str) -> str:
    """'29500' -> '$29,500.00' for manager notes."""
    return f"${float(flag):,.2f}"


def tokenize(body: str, old_quote: Quote | None) -> str:
    """Swap the rendered price table for the token, if the body still contains it verbatim."""
    if old_quote is not None:
        table = render_quote(old_quote)
        if table in body:
            return body.replace(table, TOKEN)
    return body


_TABLE = re.compile(r"PROPOSAL \(subject to availability confirmation\):\n(?:.*\n)*?[ \t]*TOTAL[ \t]+[^\n]*")


def replace_table(body: str) -> str:
    """Swap whatever price table the body holds (edited or not) for the token."""
    return _TABLE.sub(TOKEN, body, count=1)


def unknown_amounts(text: str, quote: Quote | None, before: str) -> list[str]:
    """Amounts in the corrected prose that are neither in the quote nor already in the text."""
    allowed = amounts(before) | (amounts(render_quote(quote)) if quote else set())
    return sorted(amounts(text.replace(TOKEN, "")) - allowed)


def correct_email(body: str, instruction: str, changes: str, has_quote: bool) -> str:
    """One Claude call: the corrected full email body (with the token kept when there is a quote)."""
    from gsa.agent import registry
    cfg = registry.effective("email_corrector")
    if not has_quote:
        rule = f"There is no price table yet; do not add {TOKEN}."
    elif TOKEN in body:
        rule = f"The token {TOKEN} marks the itemised price table; keep it exactly once, where it is."
    else:
        rule = (f"The price table in the current email was edited by hand and is now out of date: replace "
                f"that whole table (heading, lines, subtotal, taxes, total) with the token {TOKEN}, once.")
    msg = _c().messages.create(
        model=_resolve(cfg["model"]), max_tokens=2000, system=cfg["system_prompt"],
        messages=[{"role": "user", "content": (
            f"CURRENT EMAIL:\n<<<\n{body}\n>>>\n\nMANAGER INSTRUCTION: {instruction}\n\n"
            f"CHANGES ALREADY APPLIED BY THE PRICING ENGINE / DEAL (reflect them in the text):\n{changes}\n\n"
            f"{rule}\nReturn ONLY the corrected full email body.")}],
    )
    out = "".join(b.text for b in msg.content if b.type == "text").strip()
    out = out.removeprefix("<<<").removesuffix(">>>").strip()
    if has_quote and TOKEN not in out:   # the table must always be present
        out = out.replace(_SIGNOFF, f"{TOKEN}\n\n{_SIGNOFF}") if _SIGNOFF in out else f"{out}\n\n{TOKEN}"
    return out


_HEADING = re.compile(r"PROPOSAL \(subject to availability confirmation\):\s*" + re.escape(TOKEN))


def render(body: str, quote: Quote | None) -> tuple[str, str]:
    """(plain, html) from a body that may contain the token. A table heading left right before the
    token is dropped, since the rendered table carries its own."""
    body = _HEADING.sub(TOKEN, body)
    plain = body.replace(TOKEN, render_quote(quote)) if quote else body.replace(TOKEN, "")
    parts = body.split(TOKEN)
    html = "".join(text_html(p) + (render_quote_html(quote) if quote and i < len(parts) - 1 else "")
                   for i, p in enumerate(parts))
    return plain, _wrap_html(html)


def text_html(text: str) -> str:
    """Plain email text -> HTML: blank-line paragraphs, line breaks kept, column blocks as <pre>."""
    out = []
    for para in (p for p in text.split("\n\n") if p.strip()):
        lines = para.split("\n")
        if sum(l.startswith("  ") for l in lines) > len(lines) / 2:
            out.append(f"<pre style='font-family:Menlo,Consolas,monospace;font-size:13px'>{_esc(para)}</pre>")
        else:
            out.append(f"<p style='margin:0 0 12px'>{'<br>'.join(_esc(l) for l in lines)}</p>")
    return "".join(out)

