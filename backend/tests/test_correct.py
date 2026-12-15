"""Corrector plumbing (no AI): the price table is a token, and new amounts are flagged."""
from datetime import date

from gsa.agent import correct as c
from gsa.agent.compose import render_quote
from gsa.config import wyndham
from gsa.engine.adjust import apply_adjustments
from gsa.engine.pricing import QuoteRequest, quote

Q = quote(wyndham, QuoteRequest(40, "DLX", "double", date(2027, 3, 9), 2))
BODY = f"Hi Sarah,\n\nThanks for the details.\n\n{render_quote(Q)}\n\nWarm regards,\nWyndham Grand Chicago - Groups & Conventions"


def test_tokenize_swaps_the_rendered_table():
    t = c.tokenize(BODY, Q)
    assert c.TOKEN in t and "$13,209.85" not in t


def test_tokenize_leaves_manually_edited_table():
    edited = BODY.replace("$13,209.85", "$13,000.00")
    assert c.tokenize(edited, Q) == edited


def test_unknown_amounts_flags_only_new_figures():
    q2 = apply_adjustments(wyndham, Q, [{"kind": "discount", "target": "rooms", "percent": 10}])
    text = "We've applied a $1,125.20 discount and waived the $250 fee.\n\n" + c.TOKEN
    assert c.unknown_amounts(text, q2, c.tokenize(BODY, Q)) == ["250"]


def test_render_inserts_engine_table_in_plain_and_html():
    plain, html = c.render("Hi Sarah,\n\n" + c.TOKEN + "\n\nWarm regards,\nX", Q)
    assert render_quote(Q) in plain
    assert "$13,209.85" in html and "<table" in html and "Hi Sarah," in html


def test_render_drops_heading_left_before_token():
    plain, _ = c.render("Hi,\n\nPROPOSAL (subject to availability confirmation):\n\n" + c.TOKEN, Q)
    assert plain.count("PROPOSAL (subject") == 1


def test_replace_table_handles_edited_table():
    edited = BODY.replace("$13,209.85", "$13,000.00")
    out = c.replace_table(edited)
    assert out.count(c.TOKEN) == 1 and "$13,000.00" not in out and out.endswith("Groups & Conventions")
