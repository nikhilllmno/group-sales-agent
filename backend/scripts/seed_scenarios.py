"""Seed the ten demo scenarios (gsa.config.wyndham_scenarios) as dashboard leads.

Facts are set directly (no AI extraction), so each lead's quote and displacement match the
golden tests; the agent then drafts the proposal. Idempotent. No email is sent: the demo
addresses use the reserved .example domain and /approve refuses them.
Run: uv run python scripts/seed_scenarios.py
"""
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from gsa.adapters.insforge import InsForgeDB  # noqa: E402
from gsa.agent.orchestrator import GroupSalesAgent  # noqa: E402
from gsa.config import wyndham  # noqa: E402
from gsa.config.wyndham_scenarios import SCENARIOS  # noqa: E402
from gsa.settings import require  # noqa: E402

db = InsForgeDB()
agent = GroupSalesAgent(db, wyndham)
now = datetime.now(timezone.utc).isoformat()

for s in SCENARIOS:
    tid = s["id"]
    for tbl in ("gs_emails", "gs_audit", "gs_enquiries"):
        db.delete(tbl, thread_id=tid)
    facts = {**s["facts"], "company": s["company"], "contact_name": s["contact"]}
    db.insert("gs_emails", [{"thread_id": tid, "direction": "inbound", "from_addr": s["email"],
               "to_addr": require("GSA_AGENT_EMAIL"), "subject": s["subject"], "body": s["body"],
               "sent_at": now, "message_id": f"<{tid}@seed.example>"}])
    db.insert("gs_enquiries", [{"thread_id": tid, "hotel_id": wyndham.HOTEL_ID, "channel": "email",
               "client_email": s["email"], "company": s["company"], "contact_name": s["contact"],
               "subject": s["subject"], "facts": facts}])
    d = agent.apply_facts(tid, facts)
    disp = db.select("gs_enquiries", thread_id=tid)[0]["displacement"] or {}
    print(f"  {tid:22} {d['status']:13} {disp.get('verdict', '-'):12} "
          f"uplift {disp.get('uplift_pct', 0) * 100:+.2f}%")
