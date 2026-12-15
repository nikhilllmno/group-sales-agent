"""FULL loop over real email + the agent:
client -> (real email) -> agent inbox -> agent extracts + prices -> proposal -> (real email) -> client.
Run: uv run python scripts/live_loop.py"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from gsa.adapters.email_gmail import GmailEmailAdapter  # noqa: E402
from gsa.adapters.insforge import InsForgeDB  # noqa: E402
from gsa.agent.orchestrator import GroupSalesAgent  # noqa: E402
from gsa.config import wyndham  # noqa: E402
from gsa.settings import require  # noqa: E402

mail = GmailEmailAdapter()
agent = GroupSalesAgent(InsForgeDB(), wyndham)
AGENT, CLIENT = require("GSA_AGENT_EMAIL"), require("GSA_CLIENT_EMAIL")
token = f"LOOP-{int(time.time())}"


def wait(role, tok, label, timeout=50):
    print(f"  polling {role} for {label}...", end="", flush=True)
    end = time.time() + timeout
    while time.time() < end:
        hits = mail.fetch(role, subject_contains=tok)
        if hits:
            print(" got it")
            return hits[0]
        print(".", end="", flush=True)
        time.sleep(5)
    print(" TIMEOUT")
    return None


print(f"token={token}\n[1] client -> agent: enquiry")
mail.send("client", AGENT, f"{token} TechCorp offsite",
          "Confirming: 150 Deluxe guest rooms, twin sharing, check-in 12 March 2027 for 3 nights. "
          "Grand Ballroom for a plenary on 13 March with projector and mics. Gold gala dinner "
          "for 250 guests. Please send the full proposal. - Priya, TechCorp")
enq = wait("agent", token, "enquiry")
if not enq:
    sys.exit(1)

print("[2] agent processes the enquiry")
draft = agent.handle_inbound(CLIENT, CLIENT, enq.subject, enq.body)
print(f"    status={draft['status']}  total_in_body={'69,73,375' in draft['body']}")
if draft.get("displacement"):
    d = draft["displacement"]
    print(f"    manager card: net ${d['net_contribution']:,.0f}  uplift {d['uplift_pct']*100:+.1f}%  {d['verdict']}")

print("[3] (manager approves) agent -> client: proposal")
mail.send("agent", CLIENT, f"{token} Proposal - Wyndham Grand Chicago", draft["body"])
got = wait("client", token + " Proposal", "proposal")

ok = bool(got) and "69,73,375" in draft["body"] and draft["status"].startswith("QUOTED")
print("\nRESULT:", "PASS - real enquiry in, real priced proposal out" if ok else "FAIL")
