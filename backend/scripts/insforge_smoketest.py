"""Prove the Python -> InsForge round-trip: read seeded Wyndham availability + write/read
an enquiry row. Run: uv run python scripts/insforge_smoketest.py"""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from gsa.adapters.insforge import InsForgeDB  # noqa: E402
from gsa.adapters.pms_insforge import InsForgePMS  # noqa: E402

db = InsForgeDB()
pms = InsForgePMS(db, "wyndham_grand_chicago")

print("=== availability (DLX, 12-15 Mar, 150 rooms) ===")
a = pms.check_rooms("DLX", date(2027, 3, 12), 3, 150)
for n in a.by_night:
    print(f"  {n['date']}: {n['available']} free (need {n['requested']})")
print(f"  available={a.available}  shortfall={a.shortfall_nights}")

print("\n=== availability (DLX, same, 40 rooms) ===")
print("  available =", pms.check_rooms("DLX", date(2027, 3, 12), 3, 40).available)

print("\n=== space free (GRAND_BALLROOM, 13 Mar) ===")
print("  free =", pms.check_space("GRAND_BALLROOM", date(2027, 3, 13)))

print("\n=== enquiry write/read round-trip ===")
tid = "smoke-thread-1"
db.select("gs_enquiries", thread_id=tid) or db.insert("gs_enquiries", [{
    "thread_id": tid, "hotel_id": "wyndham_grand_chicago", "status": "COLLECTING",
    "company": "SmokeTest Co", "facts": {"num_rooms": 150}}])
db.update("gs_enquiries", {"status": "QUOTED_ROUGH"}, thread_id=tid)
row = db.select("gs_enquiries", thread_id=tid)[0]
print(f"  {row['thread_id']}: status={row['status']}, facts={row['facts']}")
print("\nRESULT: PASS" if (not a.available and row["status"] == "QUOTED_ROUGH") else "\nRESULT: FAIL")
