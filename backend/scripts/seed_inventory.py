"""Reseed the dummy PMS inventory from the demand forecast, for every night it covers.

Rooms: sold = round(total x forecast occupancy) per room type, so the PMS, the displacement
engine and the insight panel all agree. Spaces: free every day (total 1, sold 0).
The current rows are backed up to a JSON file first.

Run: cd backend && PYTHONPATH=src uv run python scripts/seed_inventory.py <backup.json>
"""
import json
import sys

from gsa.adapters.insforge import InsForgeDB
from gsa.adapters.pms_insforge import SPACE_UNITS
from gsa.config import runtime

HOTEL = "wyndham_grand_chicago"
ROOM_TOTALS = {"DLX": 380, "CLUB": 180, "STE": 40}  # 600 rooms = FORECAST_CAPACITY
SPACES = sorted({u for units in SPACE_UNITS.values() for u in units})


def rows(cfg) -> list[dict]:
    out = []
    for day, f in sorted(cfg.FORECAST.items()):
        for rid, total in ROOM_TOTALS.items():
            out.append({"hotel_id": HOTEL, "resource_id": rid, "kind": "room", "date": day,
                        "total": total, "sold": round(total * f["occupancy"])})
        out += [{"hotel_id": HOTEL, "resource_id": s, "kind": "space", "date": day, "total": 1, "sold": 0}
                for s in SPACES]
    return out


def main(backup: str) -> None:
    db = InsForgeDB()
    cfg = runtime.hotel_config(db)
    assert sum(ROOM_TOTALS.values()) == cfg.FORECAST_CAPACITY
    old = db.select("gs_pms_inventory", hotel_id=HOTEL, limit=100000)
    json.dump(old, open(backup, "w"))
    new = rows(cfg)
    db.delete("gs_pms_inventory", hotel_id=HOTEL)
    for i in range(0, len(new), 500):
        db.insert("gs_pms_inventory", new[i:i + 500])
    print(f"backed up {len(old)} rows to {backup}; inserted {len(new)} rows "
          f"({new[0]['date']} -> {new[-1]['date']})")


if __name__ == "__main__":
    main(sys.argv[1])
