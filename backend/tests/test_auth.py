"""Console auth: only allowlisted InsForge users reach the API; /health stays open."""
import pytest
from fastapi.testclient import TestClient

from gsa import auth
from gsa.api import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def auth_on(monkeypatch):
    monkeypatch.delenv("GSA_AUTH_DISABLED", raising=False)
    monkeypatch.setenv("GSA_CONSOLE_USERS", "nikhil.m@dextr.ai, Sajid@dextr.ai")
    tokens = {"good": "nikhil.m@dextr.ai", "other": "someone@else.com"}
    monkeypatch.setattr(auth, "_email_for", lambda t: tokens.get(t))


def test_health_is_open():
    assert client.get("/gsa/api/health").status_code == 200


def test_missing_token_is_401():
    assert client.get("/gsa/api/me").status_code == 401


def test_bad_token_is_401():
    assert client.get("/gsa/api/me", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_non_allowlisted_user_is_403():
    r = client.get("/gsa/api/me", headers={"Authorization": "Bearer other"})
    assert r.status_code == 403 and "someone@else.com" in r.json()["detail"]


def test_allowlisted_user_gets_through():
    r = client.get("/gsa/api/me", headers={"Authorization": "Bearer good"})
    assert r.json() == {"email": "nikhil.m@dextr.ai"}


def test_token_in_query_for_pdf_links():
    assert client.get("/gsa/api/me?access_token=good").json() == {"email": "nikhil.m@dextr.ai"}
