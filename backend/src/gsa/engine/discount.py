"""Discounting — Table #2 (extra % on the total bill), bounded by a deterministic
ceiling, released by a human dial. Table #1 (volume) is already in the quote (pricing).
"""
from __future__ import annotations

from dataclasses import dataclass

from gsa.engine.pricing import compute_tax
from gsa.engine.types import Quote, QuoteLine


@dataclass(frozen=True)
class DiscountOffer:
    eligible: list[str]              # grid row ids whose condition holds
    manager_only: list[str]          # eligible but need manager sign-off
    ceiling: float                   # max extra discount (absolute, on pre-tax total)
    binding: str                     # which cap bound the ceiling
    suggested: float                 # engine's suggested extra (<= ceiling)


def discount_ceiling(cfg, subtotal_pretax: float, economic_floor: float,
                     given_so_far: float = 0.0):
    """Max extra discount: never below the displacement economic floor (the group revenue
    that keeps the deal HEALTHY), nor beyond the absolute / cumulative caps."""
    p = cfg.DISCOUNT_POLICY
    cap_absolute = p["max_discount_pct"] * subtotal_pretax
    cap_margin = max(0.0, subtotal_pretax - economic_floor)
    cap_cumulative = p["cumulative_cap"] * subtotal_pretax - given_so_far
    caps = {"absolute": cap_absolute, "economic_floor": cap_margin, "cumulative": cap_cumulative}
    ceiling = max(0.0, min(caps.values()))
    binding = min(caps, key=caps.get)
    return round(ceiling, 2), binding


def offer(cfg, quote: Quote, economic_floor: float, facts: dict,
          given_so_far: float = 0.0) -> DiscountOffer:
    eligible = [r["id"] for r in cfg.DISCOUNT_GRID if r["auth"] == "agent" and r["cond"](facts)]
    manager = [r["id"] for r in cfg.DISCOUNT_GRID if r["auth"] == "manager" and r["cond"](facts)]
    pct = sum(r["extra_pct"] for r in cfg.DISCOUNT_GRID if r["id"] in eligible)
    ceiling, binding = discount_ceiling(cfg, quote.subtotal_pretax, economic_floor, given_so_far)
    suggested = round(min(pct * quote.subtotal_pretax, ceiling), 2)
    return DiscountOffer(eligible, manager, ceiling, binding, suggested)


def apply_extra(cfg, quote: Quote, granted: float) -> Quote:
    """Apply a granted extra discount (dial * suggested) as a signed line; recompute tax."""
    granted = round(min(granted, quote.subtotal_pretax))  # whole dollar
    lines = quote.lines + (QuoteLine(
        label="Negotiated discount", qty=1, unit="event",
        unit_price=-granted, amount=-granted, rule_trace=("discount_grid:Table#2",)),)
    subtotal = round(quote.subtotal_pretax - granted, 2)
    tax = compute_tax(cfg, lines)
    return Quote(lines=lines, subtotal_pretax=subtotal, tax=tax,
                 total=round(subtotal + tax, 2), currency=quote.currency)
