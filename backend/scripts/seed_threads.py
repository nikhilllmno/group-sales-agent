"""Seed several varied enquiry threads (through the real agent) so the All list is
populated. Run: uv run python scripts/seed_threads.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from gsa.adapters.insforge import InsForgeDB  # noqa: E402
from gsa.agent.orchestrator import GroupSalesAgent  # noqa: E402
from gsa.config import wyndham  # noqa: E402

agent = GroupSalesAgent(InsForgeDB(), wyndham)

ENQUIRIES = [
    ("globex-2027", "ryan@globex.example", "National sales conference",
     "Hi, Ryan Miller from Globex Pharma. Planning our national sales conference: 220 "
     "twin-share Deluxe rooms for 4 nights from 5 May 2027, the Grand Ballroom for a "
     "plenary on the 6th with full AV, and a Platinum gala dinner for 400 guests. Budget "
     "around $180,000. Please send a proposal."),
    ("aurora-wedding", "olivia@auroraweddings.example", "Wedding reception",
     "Hello, Olivia Grant here. We're hosting a wedding reception — 80 Club rooms for 2 "
     "nights from 12 Feb 2027, and the Riverview Hall for a banquet dinner of 300 guests with a "
     "dance floor. Kindly share a proposal."),
    ("nimbus-board", "brian@nimbusconsulting.example", "Executive offsite",
     "This is Brian Foster, Nimbus Consulting. We need a small executive offsite: 30 Deluxe "
     "rooms for 2 nights from 20 April 2027 and Boardroom 1 with video conferencing for a "
     "2-day board meeting. Please quote."),
    ("meridian-mar", "sarah.lin@meridian.example", "Conference proposal",
     "Sarah Lin, Meridian Software. 130 Deluxe rooms, twin sharing, 3 nights from 12 March "
     "2027, the Grand Ballroom for a conference on the 13th with a projector, and a Gold "
     "gala dinner for 260 guests. Please send a proposal."),
    ("zenith-launch", "team@zenithevents.example", "Product launch enquiry",
     "Hi, we're Zenith Events. We're scoping a product launch for around 500 people sometime "
     "in June — we'll need rooms and a large hall. Can you help put something together?"),
]

db = agent.db
for tid, frm, subj, body in ENQUIRIES:
    try:
        for tbl in ("gs_emails", "gs_audit", "gs_enquiries"):  # idempotent: clear then reseed
            db.delete(tbl, thread_id=tid)
        d = agent.handle_inbound(tid, frm, subj, body)
        print(f"  {tid:16} {d['status']:14} {d.get('subject','')[:40]}")
    except Exception as e:
        print(f"  {tid:16} FAILED: {e}")

print("\nSeeded. Refresh Group Sales A — the All list should show these plus TechCorp.")
