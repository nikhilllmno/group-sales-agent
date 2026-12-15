"""Slack Events endpoint: signature-checked, URL verification, dedup and filtering."""
import hashlib
import hmac
import json
import time

import pytest
from fastapi.testclient import TestClient

from gsa import api


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("SLACK_SIGNING_SECRET", "s3cret")
    calls, seen = [], set()

    def insert(table, rows):
        if table == "gs_slack_events":
            if rows[0]["event_id"] in seen:
                raise RuntimeError("duplicate")
            seen.add(rows[0]["event_id"])
        return rows
    monkeypatch.setattr(api.db, "insert", insert)
    monkeypatch.setattr(api.desk, "on_owner_message", lambda ts, user, text: calls.append((ts, user, text)))
    return TestClient(api.app), calls


def post(c, payload, sign=True, retry=False):
    body = json.dumps(payload).encode()
    ts = str(int(time.time()))
    sig = "v0=" + hmac.new(b"s3cret" if sign else b"bad", f"v0:{ts}:".encode() + body, hashlib.sha256).hexdigest()
    h = {"x-slack-signature": sig, "x-slack-request-timestamp": ts, "content-type": "application/json"}
    if retry:
        h["x-slack-retry-num"] = "1"
    return c.post("/gsa/api/slack/events", content=body, headers=h)


def reply(event_id="E1", **ev):
    return {"type": "event_callback", "event_id": event_id,
            "event": {"type": "message", "user": "UOWNER", "text": "send", "ts": "2.0", "thread_ts": "1.0", **ev}}


def test_url_verification(client):
    c, _ = client
    assert post(c, {"type": "url_verification", "challenge": "abc"}).json() == {"challenge": "abc"}


def test_bad_signature_rejected(client):
    c, calls = client
    assert post(c, reply(), sign=False).status_code == 401 and calls == []


def test_owner_thread_reply_is_handled_once(client):
    c, calls = client
    assert post(c, reply()).status_code == 200
    assert post(c, reply()).status_code == 200          # same event_id again
    assert calls == [("1.0", "UOWNER", "send")]


def test_retries_bots_and_top_level_messages_ignored(client):
    c, calls = client
    post(c, reply("E2"), retry=True)
    post(c, reply("E3", bot_id="B1"))
    post(c, reply("E4", thread_ts="2.0"))                # a new top-level message, not a reply
    post(c, reply("E5", subtype="message_changed"))
    assert calls == []
