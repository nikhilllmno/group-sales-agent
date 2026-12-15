"""Slack adapter: post to the guest-queries channel (one thread per guest email) and verify that
incoming Events API requests really come from Slack (signing secret, v0 HMAC, 5-minute window).
"""
from __future__ import annotations

import hashlib
import hmac
import time

import requests

from gsa.settings import env, require


def owners() -> set[str]:
    """Slack member IDs whose replies in a query thread count (answer, changes, 'send')."""
    return {u.strip() for u in (env("SLACK_OWNER_IDS") or "").split(",") if u.strip()}


def post(text: str, thread_ts: str | None = None) -> str:
    """Post to SLACK_CHANNEL_ID (in a thread if thread_ts); returns the message ts."""
    r = requests.post("https://slack.com/api/chat.postMessage", timeout=15,
                      headers={"Authorization": f"Bearer {require('SLACK_BOT_TOKEN')}"},
                      json={"channel": require("SLACK_CHANNEL_ID"), "text": text,
                            **({"thread_ts": thread_ts} if thread_ts else {})})
    data = r.json()
    if not data.get("ok"):
        raise RuntimeError(f"slack chat.postMessage failed: {data.get('error')}")
    return data["ts"]


def verify(signature: str, timestamp: str, body: bytes, now: float | None = None) -> bool:
    """True if the request carries a valid Slack signature from the last 5 minutes."""
    secret = env("SLACK_SIGNING_SECRET")
    if not (secret and signature and timestamp and timestamp.isdigit()):
        return False
    if abs((now or time.time()) - int(timestamp)) > 300:
        return False
    base = b"v0:" + timestamp.encode() + b":" + body
    expected = "v0=" + hmac.new(secret.encode(), base, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)
