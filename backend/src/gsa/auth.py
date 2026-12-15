"""Console auth: every API route except /health needs an InsForge access token whose user email
is on GSA_CONSOLE_USERS. The token is checked against InsForge (sessions/current) and cached
for 60s. GSA_AUTH_DISABLED=1 (local development only) skips the check.
"""
from __future__ import annotations

import time

import requests
from fastapi import HTTPException, Request

from gsa.settings import env, insforge_conn

OPEN_PATHS = {"/gsa/api/health", "/gsa/api/hold", "/gsa/api/slack/events"}  # Slack is signature-verified
_TTL = 60.0
_tokens: dict[str, tuple[float, str]] = {}


def allowed_users() -> set[str]:
    return {e.strip().lower() for e in (env("GSA_CONSOLE_USERS") or "").split(",") if e.strip()}


def _token(request: Request) -> str | None:
    """Bearer header, or ?access_token= for links opened in a new tab (proposal PDF)."""
    h = request.headers.get("authorization", "")
    return h[7:].strip() if h.lower().startswith("bearer ") else request.query_params.get("access_token")


def _email_for(token: str) -> str | None:
    hit = _tokens.get(token)
    if hit and time.monotonic() - hit[0] < _TTL:
        return hit[1]
    base, _ = insforge_conn()
    r = requests.get(f"{base}/api/auth/sessions/current",
                     headers={"Authorization": f"Bearer {token}"}, timeout=10)
    if r.status_code != 200:
        return None
    email = ((r.json().get("user") or {}).get("email") or "").lower()
    _tokens[token] = (time.monotonic(), email)
    return email


def current_user(request: Request) -> str | None:
    """FastAPI dependency: the signed-in console user's email (None on open paths)."""
    if request.method == "OPTIONS" or request.url.path in OPEN_PATHS or request.url.path.startswith("/gsa/dbrelay/"):
        return None
    if env("GSA_AUTH_DISABLED") == "1":
        return env("GSA_DEV_USER", "dev@localhost")
    token = _token(request)
    if not token:
        raise HTTPException(401, "sign in required")
    email = _email_for(token)
    if not email:
        raise HTTPException(401, "session expired, sign in again")
    if email not in allowed_users():
        raise HTTPException(403, f"{email} is not allowed to use this console")
    return email
