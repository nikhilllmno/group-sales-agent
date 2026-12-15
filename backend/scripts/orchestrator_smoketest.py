"""End-to-end: run enquiries through the orchestrator (extract -> quote -> draft),
persisting to InsForge. Run: uv run python scripts/orchestrator_smoketest.py"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from gsa.adapters.insforge import InsForgeDB  # noqa: E402
from gsa.agent.orchestrator import GroupSalesAgent  # noqa: E402
from gsa.config import wyndham  # noqa: E402

agent = GroupSalesAgent(InsForgeDB(), wyndham)
stamp = int(time.time())

print("=" * 70, "\nROUND A - incomplete enquiry (expect a clarifier, no numbers)\n", "=" * 70)
a = agent.handle_inbound(
    f"orch-A-{stamp}", "sarah@meridian.example", "Group enquiry",
    "Hi, we need rooms for about 400 people for a 3-day stay 14-16 April 2027, "
    "and a meeting room for a conference on the 15th. Please send a proposal.")
print(f"status={a['status']}\n\n{a['body']}\n")

print("=" * 70, "\nROUND B - complete enquiry (expect a priced proposal)\n", "=" * 70)
b = agent.handle_inbound(
    f"orch-B-{stamp}", "priya@techcorp.example", "TechCorp offsite",
    "Confirming: we need 150 guest rooms, Deluxe category, twin sharing, checking in "
    "12 March 2027 for 3 nights. For the conference we'll take the Grand Ballroom for a "
    "plenary on 13 March with a projector and microphones. Please include a Gold gala dinner "
    "for 250 guests. Kindly send the full proposal. - Priya, TechCorp")
print(f"status={b['status']}\n\n{b['body']}\n")
if b.get("displacement"):
    d = b["displacement"]
    print(f"[manager card] displaced=${d['displaced_revenue']:,.0f}  "
          f"net=${d['net_contribution']:,.0f}  uplift={d['uplift_pct']*100:+.1f}%  {d['verdict']}")
if b.get("availability"):
    print(f"[availability] ok={b['availability']['available']}  shortfall={b['availability']['shortfall_nights']}")

ok = "69,73,375" in b["body"] and a["status"] == "COLLECTING" and b["status"].startswith("QUOTED")
print("\nRESULT:", "PASS - clarifier + priced proposal, real numbers" if ok else "FAIL")
