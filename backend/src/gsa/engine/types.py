"""Core value objects for the deterministic engine.

Every number the agent sends must originate here. Lines carry a rule_trace so any
figure is traceable to the rows and rules that produced it (architecture invariant #3).
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class QuoteLine:
    label: str
    qty: int
    unit: str  # "room-night" | "day" | "pax" | "event"
    unit_price: float
    amount: float
    rule_trace: tuple[str, ...] = ()


@dataclass(frozen=True)
class Quote:
    lines: tuple[QuoteLine, ...]
    subtotal_pretax: float
    tax: float
    total: float
    currency: str = "USD"

    @property
    def is_empty(self) -> bool:
        return not self.lines
