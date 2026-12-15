"""Recalculate from a hand-edited draft: read the price table the manager typed, turn each change
into a quote adjustment, so quote, taxes, PDF and displacement all match the edit. Pure.
"""
from __future__ import annotations

import re

from gsa.engine.types import Quote

_ROW = re.compile(r"^\s{2}(.+?)\s{2,}(-?\$[\d,]+(?:\.\d{1,2})?)\s*$")
_TOTALS = {"subtotal", "taxes (rooms 17.4%, other 11.75%)", "total"}


def parse_table(body: str) -> tuple[dict[str, float], dict[str, float]] | None:
    """(line label -> amount, {"subtotal", "total"}) from the plain-text price table, or None."""
    start = body.find("PROPOSAL (subject to availability confirmation):")
    if start < 0:
        return None
    lines, totals = {}, {}
    for row in body[start:].split("\n")[1:]:
        m = _ROW.match(row)
        if not m:
            if lines and row.strip() and not row.strip().startswith("-"):
                break   # first non-table line after the rows
            continue
        label, amount = m.group(1).strip(), float(m.group(2).replace("$", "").replace(",", ""))
        if label.lower() in _TOTALS:
            totals[label.lower().split(" ")[0]] = amount
        else:
            lines[label] = amount
    return (lines, totals) if lines else None


def _is_adjustment(trace) -> str | None:
    if "adjust:custom" in trace:
        return "custom"
    if "adjust:discount" in trace or (trace and trace[0] == "discount_grid:manual"):
        return "discount"
    return None


def edits_to_adjustments(body: str, quote: Quote, adjustments: list[dict],
                         key_of) -> tuple[list[dict], list[str]]:
    """New adjustment list from the edited table + a plain description of each change.
    key_of(line) gives a quote line's key (engine.adjust.line_key)."""
    parsed = parse_table(body)
    if parsed is None:
        return list(adjustments), []
    edited, totals = parsed
    customs = [a for a in adjustments if a["kind"] == "custom"]
    discounts = [a for a in adjustments if a["kind"] == "discount"]
    prices = {a["target"]: a for a in adjustments if a["kind"] == "price"}
    keep_custom, keep_disc, notes = [], [], []
    ci = di = 0
    for line in quote.lines:
        kind = _is_adjustment(line.rule_trace)
        new = edited.pop(line.label, None)
        if kind == "custom":
            a = customs[ci]; ci += 1
            if new is None:
                notes.append(f"removed {line.label}")
            else:
                keep_custom.append({**a, "amount": new} if new != line.amount else a)
                if new != line.amount:
                    notes.append(f"{line.label} -> ${new:,.2f}")
        elif kind == "discount":
            a = discounts[di]; di += 1
            if new is None:
                notes.append(f"removed {line.label}")
            elif new != line.amount:
                keep_disc.append({"kind": "discount", "target": a["target"], "amount": round(-new, 2),
                                  "label": line.label})
                notes.append(f"{line.label} -> ${new:,.2f}")
            else:
                keep_disc.append(a)
        elif new is None:
            prices[key_of(line)] = {"kind": "price", "target": key_of(line), "amount": 0}
            notes.append(f"removed {line.label}")
        elif new != line.amount:
            prices[key_of(line)] = {"kind": "price", "target": key_of(line), "amount": new}
            notes.append(f"{line.label} -> ${new:,.2f}")
    for label, amount in edited.items():   # rows the manager added
        if amount >= 0:
            keep_custom.append({"kind": "custom", "label": label, "amount": amount})
        else:
            keep_disc.append({"kind": "discount", "target": "total", "amount": -amount, "label": label})
        notes.append(f"added {label} ${amount:,.2f}")
    if not notes and totals.get("total") not in (None, quote.total):   # only the TOTAL was retyped
        pretax = round((quote.total - totals["total"]) * quote.subtotal_pretax / quote.total, 2)
        if pretax > 0:
            keep_disc.append({"kind": "discount", "target": "total", "amount": pretax, "label": "Adjustment"})
        else:
            keep_custom.append({"kind": "custom", "label": "Adjustment", "amount": -pretax})
        notes.append(f"total -> ${totals['total']:,.2f}")
    return list(prices.values()) + keep_custom + keep_disc, notes
