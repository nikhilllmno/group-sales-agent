"""PMS adapter backed by InsForge tables. Rooms use counts (total - sold - held);
spaces use the unit-overlap model (a hold on a resource occupies its units).
Swapping to a vendor PMS later means a new class with the same interface.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

# a divisible space -> its atomic units; standalone resources map to themselves
SPACE_UNITS = {
    "GRAND_BALLROOM": {"GB1", "GB2", "GB3"}, "SALON_1": {"GB1"},
    "SALON_2": {"GB2"}, "SALON_3": {"GB3"},
    "RIVERVIEW_HALL": {"RV1", "RV2"}, "RIVERVIEW_1": {"RV1"}, "RIVERVIEW_2": {"RV2"},
    "LAKESHORE_ROOM": {"LKS"}, "BOARD_1": {"BR1"}, "BOARD_2": {"BR2"},
    "SYNDICATE_A": {"SYA"}, "RIVERFRONT_TERRACE": {"TER"},
}


@dataclass(frozen=True)
class Availability:
    available: bool
    by_night: tuple[dict, ...]
    shortfall_nights: tuple[str, ...]


def _nights(checkin: date, n: int) -> list[date]:
    return [checkin + timedelta(days=i) for i in range(n)]


class InsForgePMS:
    def __init__(self, db, hotel_id: str) -> None:
        self.db = db
        self.hotel_id = hotel_id

    def _active_holds(self, resource_id: str) -> list[dict]:
        return self.db.select("gs_pms_holds", hotel_id=self.hotel_id,
                              resource_id=resource_id, status="ACTIVE")

    def check_rooms(self, resource_id: str, checkin: date, nights: int, qty: int) -> Availability:
        by, short = [], []
        for d in _nights(checkin, nights):
            rows = self.db.select("gs_pms_inventory", hotel_id=self.hotel_id,
                                  resource_id=resource_id, date=d.isoformat())
            total = rows[0]["total"] if rows else 0
            sold = rows[0]["sold"] if rows else 0
            held = sum(h["qty"] for h in self._active_holds(resource_id)
                       if _covers(h, d))
            avail = total - sold - held
            by.append({"date": d.isoformat(), "available": avail, "requested": qty})
            if avail < qty:
                short.append(d.isoformat())
        return Availability(not short, tuple(by), tuple(short))

    def check_alloc(self, alloc: tuple[tuple[str, int], ...], checkin: date, nights: int) -> Availability:
        """Availability across a room mix: check every (room_type, count) category and
        combine. Shortfalls are labelled '<TYPE> <date>' so the manager sees exactly what."""
        by, short, ok = [], [], True
        for rtype, count in alloc:
            a = self.check_rooms(rtype, checkin, nights, count)
            ok = ok and a.available
            by.extend({**row, "room_type": rtype} for row in a.by_night)
            short.extend(f"{rtype} {d}" for d in a.shortfall_nights)
        return Availability(ok, tuple(by), tuple(short))

    def room_availability(self, checkin: date, nights: int) -> dict[str, dict[str, int]]:
        """date -> room type -> rooms available (total - sold - active holds), in two reads."""
        days = {d.isoformat() for d in _nights(checkin, nights)}
        inv = [r for r in self.db.select("gs_pms_inventory", hotel_id=self.hotel_id, kind="room")
               if r["date"] in days]
        holds = self.db.select("gs_pms_holds", hotel_id=self.hotel_id, kind="room", status="ACTIVE")
        out: dict[str, dict[str, int]] = {d: {} for d in sorted(days)}
        for r in inv:
            d = date.fromisoformat(r["date"])
            held = sum(h["qty"] for h in holds if h["resource_id"] == r["resource_id"] and _covers(h, d))
            out[r["date"]][r["resource_id"]] = r["total"] - r["sold"] - held
        return out

    def check_space(self, resource_id: str, on: date) -> bool:
        """A space is free if none of its units is occupied by an active hold that day."""
        want = SPACE_UNITS.get(resource_id, {resource_id})
        occupied: set[str] = set()
        holds = self.db.select("gs_pms_holds", hotel_id=self.hotel_id, kind="space", status="ACTIVE")
        for h in holds:
            if _covers(h, on):
                occupied |= SPACE_UNITS.get(h["resource_id"], {h["resource_id"]})
        return want.isdisjoint(occupied)


def _covers(hold: dict, d: date) -> bool:
    s, e = hold.get("start_date"), hold.get("end_date")
    if not s or not e:
        return True
    return s[:10] <= d.isoformat() < e[:10]
