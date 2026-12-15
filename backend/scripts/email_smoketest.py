"""Live round-trip check of the Gmail adapter (sends 2 real emails between the two
test accounts). Run: uv run python scripts/email_smoketest.py"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from gsa.adapters.email_gmail import GmailEmailAdapter  # noqa: E402
from gsa.settings import require  # noqa: E402

adapter = GmailEmailAdapter()
AGENT = require("GSA_AGENT_EMAIL")
CLIENT = require("GSA_CLIENT_EMAIL")
token = f"GSA-SMOKE-{int(time.time())}"


def wait_for(role: str, subj_token: str, label: str, timeout=45, every=5) -> bool:
    print(f"  polling {role} inbox for {label} ...", end="", flush=True)
    deadline = time.time() + timeout
    while time.time() < deadline:
        hits = adapter.fetch(role, subject_contains=subj_token)
        if hits:
            print(f" received (from {hits[0].from_addr}, subj={hits[0].subject!r})")
            return True
        print(".", end="", flush=True)
        time.sleep(every)
    print(" TIMEOUT")
    return False


print(f"AGENT={AGENT}  CLIENT={CLIENT}  token={token}\n")

print("[1/2] enquiry: CLIENT -> AGENT")
adapter.send("client", AGENT, f"{token} ENQUIRY",
             "Hi, we need 150 rooms for 3 nights from 12 March 2027, plus a ballroom. — test")
leg1 = wait_for("agent", token, "enquiry")

print("\n[2/2] proposal: AGENT -> CLIENT")
adapter.send("agent", CLIENT, f"{token} PROPOSAL",
             "Thank you — here is your draft proposal. Total INR 69,73,375. — test")
leg2 = wait_for("client", token, "proposal")

print("\nRESULT:", "PASS - real send/receive works both ways" if (leg1 and leg2)
      else "FAIL - see above")
sys.exit(0 if (leg1 and leg2) else 1)
