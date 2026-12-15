"""Budget optimizer — bounded search over hotel levers so the deal fits a budget.
Every candidate is priced by the engine and availability-filtered; ranked by how far
it deviates from what was requested (hotel-weighted). Closest-to-requested wins.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import timedelta

from gsa.engine.pricing import QuoteRequest, quote


@dataclass(frozen=True)
class Candidate:
    request: QuoteRequest
    total: float
    deviation: float
    changes: tuple[str, ...]


def _deviation(cfg, base: QuoteRequest, cand: QuoteRequest) -> tuple[float, list[str]]:
    w, dev, changes = cfg.DEVIATION_WEIGHTS, 0.0, []
    ds = (cand.checkin - base.checkin).days
    if ds:
        dev += w["dates"] * abs(ds) / 10
        changes.append(f"shift_dates {ds:+d}d")
    if cand.nights < base.nights:
        dev += w["nights"] * (base.nights - cand.nights) / base.nights
        changes.append(f"nights {base.nights}->{cand.nights}")
    if cand.dinner_package != base.dinner_package:
        dev += w["dinner"]
        changes.append(f"dinner {base.dinner_package}->{cand.dinner_package}")
    return dev, changes


def optimize_to_budget(cfg, req: QuoteRequest, budget: float, flexible: set[str],
                       available_fn=None, cap: int = 500) -> list[Candidate]:
    available_fn = available_fn or (lambda r: True)
    if quote(cfg, req).total <= budget:
        return [Candidate(req, quote(cfg, req).total, 0.0, ())]

    lo, hi = cfg.LEVERS["shift_dates"]["range"]
    date_opts = range(lo, hi + 1) if "dates" in flexible else [0]
    night_opts = (range(cfg.LEVERS["reduce_nights"]["min"], req.nights + 1)
                  if "nights" in flexible else [req.nights])
    if "dinner" in flexible and req.dinner_package:
        ladder = cfg.LEVERS["downgrade_dinner"]["ladder"]
        i = ladder.index(req.dinner_package) if req.dinner_package in ladder else 0
        dinner_opts = ladder[i:]  # current tier and cheaper
    else:
        dinner_opts = [req.dinner_package]

    cands, seen = [], 0
    for ds in date_opts:
        for n in night_opts:
            for d in dinner_opts:
                seen += 1
                if seen > cap:
                    break
                c = replace(req, checkin=req.checkin + timedelta(days=ds), nights=n, dinner_package=d)
                if not available_fn(c):
                    continue
                q = quote(cfg, c)
                if q.total <= budget:
                    dev, changes = _deviation(cfg, req, c)
                    cands.append(Candidate(c, q.total, round(dev, 3), tuple(changes)))
    cands.sort(key=lambda c: (c.deviation, c.total))
    return cands[:3]
