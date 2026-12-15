"""Deterministic pricing engine.

A pure function: config + request -> Quote. No hidden state, no model calls, no
randomness. Every line carries the rules that produced it. This is the only place
a price is allowed to come from.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

from gsa.engine.types import Quote, QuoteLine


@dataclass(frozen=True)
class QuoteRequest:
    num_rooms: int
    room_type: str
    occupancy: str  # "single" | "double"
    checkin: date
    nights: int
    # optional room mix: ((room_type, count), ...); volume discount uses the total count.
    # empty -> single block of (room_type, num_rooms).
    room_alloc: tuple[tuple[str, int], ...] = ()
    dinner_pax: int = 0  # gala dinner headcount if it differs from pax (e.g. day guests)
    pax: int = 0
    which_hall: str | None = None
    hall_day_type: str = "full_day"  # "full_day" | "half_day"
    event_days: int = 1  # days the venue (and per-day AV) is booked
    lunch_pax: int = 0  # working lunch headcount (0 = no lunch)
    lunch_days: int = 1
    av: tuple[str, ...] = ()  # equipment ids
    dinner_package: str | None = None
    drinks_package: str | None = None


def _label(cfg, token: str) -> str:
    """Client-facing name for a config token; falls back to a title-cased token."""
    return getattr(cfg, "LABELS", {}).get(token) or token.replace("_", " ").title()


def _days(req, pre: str = "", post: str = "") -> str:
    """' x 2 days' suffix for multi-day venue / AV lines; empty for one day."""
    return f"{pre}{'' if pre else ' '}x {req.event_days} days{post}" if req.event_days > 1 else ""


def _band(value: int, bands: dict) -> int:
    """Largest band key <= value (bands keyed by lower bound)."""
    return max(k for k in bands if k <= value)


def _volume_pct(cfg, num_rooms: int, nights: int) -> float:
    room_key = _band(num_rooms, cfg.VOLUME_MATRIX)
    night_key = _band(min(nights, 3), cfg.VOLUME_MATRIX[room_key])
    return cfg.VOLUME_MATRIX[room_key][night_key]


def _is_peak(cfg, d: date) -> bool:
    for (m1, d1), (m2, d2) in cfg.PEAK_RANGES:
        if (m1, d1) <= (d.month, d.day) <= (m2, d2):
            return True
    return False


def _nights(checkin: date, n: int) -> list[date]:
    return [checkin + timedelta(days=i) for i in range(n)]


def _room_rate(cfg, base: float, night: date, volume_pct: float) -> tuple[float, list[str]]:
    rate, trace = base, [f"rate_card:{base:.0f}"]
    if night.weekday() in cfg.WEEKEND_DOW:
        rate *= 1 + cfg.WEEKEND_PCT
        trace.append(f"mod:weekend+{cfg.WEEKEND_PCT*100:.0f}%")
    if _is_peak(cfg, night):
        rate *= 1 + cfg.PEAK_PCT
        trace.append(f"mod:peak+{cfg.PEAK_PCT*100:.0f}%")
    rate *= 1 - volume_pct
    trace.append(f"volume:-{volume_pct*100:.0f}%")
    return rate, trace


def _tax_rate(cfg, line: QuoteLine) -> float:
    is_room = any(t.startswith("rate_card:") for t in line.rule_trace)
    return cfg.TAX_RATES["rooms"] if is_room else cfg.TAX_RATES["other"]


def compute_tax(cfg, lines) -> float:
    """Tax per line category (rooms vs everything else). Discount lines carry no category of
    their own, so they reduce tax at the blended rate of the priced lines."""
    priced = [l for l in lines if not l.rule_trace or not l.rule_trace[0].startswith("discount_grid")]
    base = sum(l.amount for l in priced)
    tax = sum(l.amount * _tax_rate(cfg, l) for l in priced)
    blended = tax / base if base else 0.0
    tax += sum(l.amount for l in lines if l not in priced) * blended
    return round(tax, 2)

def quote(cfg, req: QuoteRequest) -> Quote:
    lines: list[QuoteLine] = []

    # --- rooms (Table #1 volume discount baked in; one line per category in a mix) ---
    alloc = req.room_alloc or ((req.room_type, req.num_rooms),)
    total_rooms = sum(c for _, c in alloc)
    vol = _volume_pct(cfg, total_rooms, req.nights)
    for rtype, count in alloc:
        card = cfg.RATE_CARDS[rtype]
        # a category sold only at one occupancy (Club / Suite: double) is that rate for one guest too
        occ = req.occupancy if req.occupancy in card else next(iter(card))
        base = card[occ]
        per_room = 0.0
        trace: list[str] = []
        for night in _nights(req.checkin, req.nights):
            r, trace = _room_rate(cfg, base, night, vol)
            per_room += r
        if occ != req.occupancy:
            trace = [*trace, f"occupancy:{req.occupancy} at {occ} rate"]
        lines.append(QuoteLine(
            label=(f"Guest rooms - {_label(cfg, rtype)} {_label(cfg, req.occupancy)} "
                   f"({count} rooms x {req.nights} nights)"),
            qty=count, unit="room-block",
            unit_price=round(per_room, 2), amount=round(per_room * count, 2),
            rule_trace=tuple(trace),
        ))

    # --- conference room ---
    if req.which_hall:
        rate = cfg.CONFERENCE_ROOMS[req.which_hall][req.hall_day_type]
        lines.append(QuoteLine(
            label=f"{_label(cfg, req.which_hall)} ({_label(cfg, req.hall_day_type)}{_days(req)})",
            qty=req.event_days, unit="day", unit_price=rate, amount=rate * req.event_days,
            rule_trace=(f"conference_rooms:{req.which_hall}.{req.hall_day_type}",),
        ))

    # --- AV / equipment ---
    for eq in req.av:
        rate = cfg.EQUIPMENT[eq]
        lines.append(QuoteLine(
            label=f"AV: {_label(cfg, eq)}{_days(req, ' (', ')')}", qty=req.event_days, unit="day",
            unit_price=rate, amount=rate * req.event_days,
            rule_trace=(f"equipment:{eq}",),
        ))

    # --- F&B (gala dinner / bar priced by the dinner headcount, which can exceed pax) ---
    dinner_pax = req.dinner_pax or req.pax
    if req.dinner_package:
        pp = cfg.FNB_PACKAGES[req.dinner_package]
        amt = pp * dinner_pax
        lines.append(QuoteLine(
            label=f"{_label(cfg, req.dinner_package)} ({dinner_pax} guests)",
            qty=dinner_pax, unit="pax", unit_price=pp, amount=amt,
            rule_trace=(f"fnb_packages:{req.dinner_package}",),
        ))
    if req.drinks_package:
        pp = cfg.DRINKS[req.drinks_package]
        amt = pp * dinner_pax
        lines.append(QuoteLine(
            label=f"{_label(cfg, req.drinks_package)} ({dinner_pax} guests)",
            qty=dinner_pax, unit="pax", unit_price=pp, amount=amt,
            rule_trace=(f"drinks:{req.drinks_package}",),
        ))

    if req.lunch_pax and "LUNCH_STD" in cfg.FNB_PACKAGES:
        pp, n = cfg.FNB_PACKAGES["LUNCH_STD"], req.lunch_pax * req.lunch_days
        days = f" x {req.lunch_days} days" if req.lunch_days > 1 else ""
        lines.append(QuoteLine(
            label=f"{_label(cfg, 'LUNCH_STD')} ({req.lunch_pax} guests{days})",
            qty=n, unit="pax", unit_price=pp, amount=pp * n,
            rule_trace=("fnb_packages:LUNCH_STD",),
        ))

    subtotal = round(sum(l.amount for l in lines), 2)
    tax = compute_tax(cfg, lines)
    total = round(subtotal + tax, 2)
    return Quote(lines=tuple(lines), subtotal_pretax=subtotal, tax=tax, total=total,
                 currency=cfg.CURRENCY)
