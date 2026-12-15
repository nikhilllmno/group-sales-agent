"""Recalculate from a hand-edited price table (Brightline quote, rooms only, $13,209.85)."""
from datetime import date

from gsa.agent.compose import render_quote
from gsa.agent.recalc import edits_to_adjustments, parse_table
from gsa.config import wyndham
from gsa.engine.adjust import apply_adjustments, line_key
from gsa.engine.pricing import QuoteRequest, quote

Q = quote(wyndham, QuoteRequest(40, "DLX", "double", date(2027, 3, 9), 2))


def body(q):
    return f"Hi Sarah,\n\nThanks.\n\n{render_quote(q)}\n\nWarm regards,\nWyndham Grand Chicago"


def recalc(edited, q=Q, adjs=()):
    adjs2, notes = edits_to_adjustments(edited, q, list(adjs), line_key)
    return apply_adjustments(wyndham, Q, adjs2), adjs2, notes


def test_parse_reads_lines_and_totals():
    lines, totals = parse_table(body(Q))
    assert lines == {"Guest rooms - Deluxe Double (40 rooms x 2 nights)": 11_252}
    assert totals == {"subtotal": 11_252, "taxes": 1_957.85, "total": 13_209.85}


def test_unchanged_table_changes_nothing():
    q, adjs, notes = recalc(body(Q))
    assert (adjs, notes, q.total) == ([], [], 13_209.85)


def test_edited_line_becomes_price_override():
    q, adjs, _ = recalc(body(Q).replace("$11,252.00", "$10,000.00", 1))
    assert adjs == [{"kind": "price", "target": "rooms", "amount": 10_000}]
    assert q.total == 11_740            # 10,000 + 17.4%


def test_added_row_becomes_custom_line():
    edited = body(Q).replace("  ------", "  Airport transfers                                       $600.00\n  ------", 1)
    q, adjs, _ = recalc(edited)
    assert adjs == [{"kind": "custom", "label": "Airport transfers", "amount": 600}]
    assert q.total == 13_880.35


def test_only_total_retyped_becomes_pretax_discount():
    q, adjs, _ = recalc(body(Q).replace("$13,209.85", "$13,000.00"))
    assert adjs[0]["amount"] == 178.75  # 209.85 x 11,252 / 13,209.85
    assert q.total == 13_000


def test_edited_discount_line_keeps_target():
    adj = [{"kind": "discount", "target": "rooms", "percent": 10}]
    q1 = apply_adjustments(wyndham, Q, adj)
    edited = body(q1).replace("-$1,125.20", "-$500.00")
    q, adjs, _ = recalc(edited, q1, adj)
    assert adjs == [{"kind": "discount", "target": "rooms", "amount": 500,
                     "label": "Discount: 10% off Guest rooms, Deluxe Double"}]
    assert q.subtotal_pretax == 10_752
