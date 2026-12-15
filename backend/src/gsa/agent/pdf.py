"""Proposal PDF builder. Line items are templated from the locked quote JSON — the
numbers are the engine's, exactly. The Proposal agent writes only the cover narrative.
"""
from __future__ import annotations

from fpdf import FPDF
from fpdf.enums import XPos, YPos

from gsa.agent.compose import _inr

_INK = (26, 29, 32)
_ACCENT = (11, 94, 84)
_MUTE = (120, 128, 136)

_REPL = {"—": "-", "–": "-", "‘": "'", "’": "'", "“": '"',
         "”": '"', "…": "...", "•": "-", "₹": "$", "\xa0": " "}


def _l1(s: str) -> str:
    """Coerce text to what the core (latin-1) font can render."""
    for k, v in _REPL.items():
        s = s.replace(k, v)
    return s.encode("latin-1", "replace").decode("latin-1")


def build_proposal_pdf(company: str, event: str, quote: dict, cover: str = "") -> bytes:
    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.add_page()

    pdf.set_text_color(*_ACCENT)
    pdf.set_font("Helvetica", "B", 18)
    pdf.cell(0, 10, "Wyndham Grand Chicago", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_text_color(*_MUTE)
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 6, "Groups & Conventions - Proposal", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(4)

    pdf.set_text_color(*_INK)
    pdf.set_font("Helvetica", "B", 13)
    pdf.cell(0, 8, _l1(f"{company} - {event}"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(2)

    if cover:
        pdf.set_font("Helvetica", "", 10)
        pdf.set_text_color(*_MUTE)
        pdf.multi_cell(0, 5.5, _l1(cover.strip()))
        pdf.ln(3)

    # line-item table
    pdf.set_text_color(*_INK)
    pdf.set_font("Helvetica", "B", 9)
    pdf.set_fill_color(238, 240, 236)
    pdf.cell(130, 8, "Item", border=0, fill=True)
    pdf.cell(0, 8, "Amount", border=0, align="R", fill=True, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    pdf.set_font("Helvetica", "", 10)
    for line in quote["lines"]:
        pdf.cell(130, 7, _l1(str(line["label"]))[:70])
        pdf.cell(0, 7, _inr(line["amount"]), align="R", new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    pdf.ln(1)
    pdf.set_draw_color(*_MUTE)
    pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())
    pdf.ln(2)

    def _total_row(label, value, bold=False):
        pdf.set_font("Helvetica", "B" if bold else "", 11 if bold else 10)
        pdf.cell(130, 7, label)
        pdf.cell(0, 7, _inr(value), align="R", new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    _total_row("Subtotal", quote["subtotal_pretax"])
    _total_row("Taxes (rooms 17.4%, other 11.75%)", quote["tax"])
    _total_row("Total", quote["total"], bold=True)

    pdf.ln(6)
    pdf.set_font("Helvetica", "I", 8)
    pdf.set_text_color(*_MUTE)
    pdf.multi_cell(0, 4.5, "All figures subject to availability confirmation. "
                          "Wyndham Grand Chicago - Groups & Conventions.")
    return bytes(pdf.output())
