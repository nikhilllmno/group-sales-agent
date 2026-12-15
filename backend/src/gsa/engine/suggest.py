"""Deterministic best-fit suggesters. Proposals only — the client confirms/overrides,
and the price behind any suggestion still comes from the pricing engine.
"""
from __future__ import annotations

from dataclasses import dataclass

_OCC_CAP = {"single": 1, "double": 2, "twin": 2, "triple": 3}


@dataclass(frozen=True)
class RoomPlan:
    allocation: tuple[tuple[str, int], ...]  # (room_type, count)
    rooms_needed: int
    shortfall: int = 0


def room_mix(cfg, guests: int, occupancy: str, available_by_type: dict[str, int]) -> RoomPlan:
    """Smallest room count that houses guests, filled over available types cheapest-first."""
    per_room = _OCC_CAP.get(occupancy, 2)
    need = -(-guests // per_room)  # ceil
    order = sorted(available_by_type, key=lambda t: cfg.RATE_CARDS.get(t, {}).get("double", 1e9))
    alloc, rem = [], need
    for t in order:
        take = min(rem, available_by_type[t])
        if take:
            alloc.append((t, take))
            rem -= take
        if rem == 0:
            break
    return RoomPlan(tuple(alloc), need, shortfall=rem)


@dataclass(frozen=True)
class HallPick:
    recommend: str | None
    upgrade: str | None


def best_hall(cfg, pax: int, layout: str, needs: set[str] | None = None,
              available: set[str] | None = None) -> HallPick:
    """Smallest-sufficient venue for the layout that has the needed features + is free."""
    needs = needs or set()
    fit = []
    for vid, v in cfg.CONFERENCE_ROOMS.items():
        cap = v["capacity"].get(layout)
        if cap is None or cap < pax:
            continue
        if not needs.issubset(v["features"]):
            continue
        if available is not None and vid not in available:
            continue
        fit.append((cap, v["full_day"], vid))
    if not fit:
        return HallPick(None, None)
    fit.sort()  # smallest capacity, then cheaper
    return HallPick(fit[0][2], fit[1][2] if len(fit) > 1 else None)
