"""Displacement & profitability: is this group booking worth it on those dates?

Compares the hotel's expected revenue on the stay dates WITHOUT the group (forecast transient
demand x value per room) against WITH it (transient rooms that still fit + group revenue).
Value per transient room = ADR x (1 + ancillary F&B/other share). Group revenue is pre-tax
rooms + hall + F&B. Deterministic arithmetic over the forecast in config.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta


@dataclass(frozen=True)
class DisplacementResult:
    displacement_revenue: float  # incremental hotel revenue from accepting: with - without
    displaced_revenue: float     # transient revenue given up (pushed out by the group)
    group_revenue: float
    net_contribution: float      # group revenue - displaced revenue
    revenue_without: float       # expected hotel revenue on those dates without the group
    revenue_with: float          # remaining transient + group revenue
    uplift_pct: float            # displacement_revenue / without: the displacement %
    displacement_ratio: float    # displaced / group revenue
    contribution_margin: float   # net / group revenue
    verdict: str                 # HEALTHY | MARGINAL | UNPROFITABLE (on uplift_pct)
    economic_floor: float        # min group revenue to stay HEALTHY (negotiation floor)
    estimated_dates: tuple[str, ...]  # nights outside the forecast table
    by_night: tuple[dict, ...]


def analyze(cfg, group_revenue_pretax: float, group_rooms: int,
            checkin: date, nights: int) -> DisplacementResult:
    per_room = 1 + cfg.TRANSIENT_ANCILLARY_PCT
    displaced = without = kept = 0.0
    by_night, estimated = [], []
    for i in range(nights):
        day = checkin + timedelta(days=i)
        f, is_est = cfg.forecast_for(day)
        cap, value = f["capacity"], f["transient_adr"] * per_room
        demand = min(round(f["occupancy"] * cap), cap)
        sold_with = min(demand, max(0, cap - group_rooms))
        d_rooms = demand - sold_with
        displaced += d_rooms * value
        without += demand * value
        kept += sold_with * value
        if is_est:
            estimated.append(day.isoformat())
        by_night.append({"date": day.isoformat(), "occupancy": f["occupancy"],
                         "transient_adr": f["transient_adr"], "transient_demand": demand,
                         "displaced_rooms": d_rooms, "displaced_rev": round(d_rooms * value, 2),
                         "estimated": is_est})

    g = group_revenue_pretax
    with_group = kept + g
    uplift = (with_group - without) / without if without else 0.0
    t = cfg.DISPLACEMENT_THRESHOLDS
    verdict = ("HEALTHY" if uplift >= t["healthy_uplift"]
               else "MARGINAL" if uplift >= t["marginal_uplift"] else "UNPROFITABLE")
    floor = max(0.0, (1 + t["healthy_uplift"]) * without - kept)
    return DisplacementResult(
        displacement_revenue=round(with_group - without, 2),
        displaced_revenue=round(displaced, 2), group_revenue=round(g, 2),
        net_contribution=round(g - displaced, 2), revenue_without=round(without, 2),
        revenue_with=round(with_group, 2), uplift_pct=round(uplift, 4),
        displacement_ratio=round(displaced / g, 4) if g else 0.0,
        contribution_margin=round((g - displaced) / g, 4) if g else 0.0,
        verdict=verdict, economic_floor=round(floor, 2),
        estimated_dates=tuple(estimated), by_night=tuple(by_night),
    )
