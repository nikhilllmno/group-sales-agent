"""Master-orchestrator dispatch: a group pipeline failure becomes a visible NEEDS_REVIEW lead."""
from types import SimpleNamespace

import pytest

from gsa import api


def test_group_failure_creates_needs_review_lead(monkeypatch):
    inserted = []
    monkeypatch.setattr(api.db, "select", lambda table, **kw: [])
    monkeypatch.setattr(api.db, "insert", lambda table, rows: inserted.append((table, rows[0])))
    monkeypatch.setattr(api.query_agent, "classify", lambda s, b: {"category": "group_sales", "reason": "x"})

    def boom(*a, **k):
        raise KeyError("Double")
    monkeypatch.setattr(api.agent, "handle_inbound", boom)
    m = SimpleNamespace(subject="BT3 - Wedding", body="40 rooms", from_addr="sarah@example.org",
                        to_addr="agent@x", cc=(), message_id="<m1>", in_reply_to=None, references=(),
                        sent_at=None)
    with pytest.raises(KeyError):
        api._dispatch("t1", m)
    tables = {t: r for t, r in inserted}
    assert tables["gs_enquiries"]["status"] == "NEEDS_REVIEW"
    assert tables["gs_enquiries"]["kind"] == "group"
    assert "Double" in tables["gs_audit"]["payload"]["error"]
