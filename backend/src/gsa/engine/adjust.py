"""Manager quote adjustments: discounts, price overrides and custom lines on top of the
engine quote. Pure and deterministic; taxes are recomputed per line category.

An adjustment is a dict:
  {"kind": "discount", "target": "total" | <line key>, "percent": 10}   or "amount": 500
  {"kind": "price", "target": <line key>, "amount": 3500}               new line total
  {"kind": "custom", "label": "Airport transfers", "amount": 600}       taxed as "other"
Line keys: "rooms" for guest-room lines, else the line's source, e.g. "drinks:IMFL_BAR".
"""
from __future__ import annotations

from dataclasses import replace

from gsa.engine.pricing import compute_tax
from gsa.engine.types import Quote, QuoteLine


def line_key(line: QuoteLine) -> str:
    t = line.rule_trace[0] if line.rule_trace else ""
    return "rooms" if t.startswith("rate_card") else t.split(".")[0]


def _short(label: str) -> str:
    return label.split(" (")[0].replace("Guest rooms - ", "Guest rooms, ")


def apply_adjustments(cfg, quote: Quote, adjustments: list[dict]) -> Quote:
    """Return the quote with the adjustments applied (prices, then custom lines, then
    discounts), with subtotal, taxes and total recomputed."""
    lines = list(quote.lines)
    for a in (x for x in adjustments if x["kind"] == "price"):
        lines = [replace(l, unit_price=round(a["amount"] / l.qty, 2) if l.qty else a["amount"],
                         amount=round(a["amount"], 2), rule_trace=l.rule_trace + ("adjust:price",))
                 if line_key(l) == a["target"] else l for l in lines]
    for a in (x for x in adjustments if x["kind"] == "custom"):
        lines.append(QuoteLine(label=a["label"], qty=1, unit="item", unit_price=round(a["amount"], 2),
                               amount=round(a["amount"], 2), rule_trace=("adjust:custom",)))
    for a in (x for x in adjustments if x["kind"] == "discount"):
        lines.append(_discount_line(a, lines))
    subtotal = round(sum(l.amount for l in lines), 2)
    tax = compute_tax(cfg, lines)
    return Quote(lines=tuple(lines), subtotal_pretax=subtotal, tax=tax,
                 total=round(subtotal + tax, 2), currency=quote.currency)


def _discount_line(a: dict, lines: list[QuoteLine]) -> QuoteLine:
    """A negative line. A discount on rooms is taxed at the rooms rate, on another line at the
    other rate, and on the total at the quote's blended rate."""
    if a["target"] == "total":
        base, trace, what = [l for l in lines if l.amount > 0], ("discount_grid:manual",), "total"
    else:
        base = [l for l in lines if line_key(l) == a["target"]]
        if not base:
            raise ValueError(f"no quote line for {a['target']!r}")
        trace = (("rate_card:discount",) if a["target"] == "rooms" else ()) + ("adjust:discount",)
        what = _short(base[0].label)
    amount = (sum(l.amount for l in base) * a["percent"] / 100) if a.get("percent") else a["amount"]
    pct = f"{a['percent']:g}% " if a.get("percent") else ""
    label = a.get("label") or f"Discount: {pct}off {what}"
    return QuoteLine(label=label, qty=1, unit="discount", unit_price=-round(amount, 2),
                     amount=-round(amount, 2), rule_trace=trace)
