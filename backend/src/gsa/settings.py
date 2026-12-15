"""Load config from the repo-root .env. All secrets come from env, never code."""
from __future__ import annotations

import json
import os
from pathlib import Path

from dotenv import load_dotenv

# backend/src/gsa/settings.py -> parents[3] = repo root
_ROOT = Path(__file__).resolve().parents[3]
load_dotenv(_ROOT / ".env")
_PROJECT = _ROOT / ".insforge" / "project.json"


def env(key: str, default: str | None = None) -> str | None:
    return os.environ.get(key, default)


def require(key: str) -> str:
    val = os.environ.get(key)
    if not val:
        raise RuntimeError(f"missing required env var: {key}")
    return val


def insforge_conn() -> tuple[str, str]:
    """(base_url, api_key) for the LINKED project. Prefer .insforge/project.json (the
    project the CLI provisioned) over .env, which may point elsewhere."""
    if _PROJECT.exists():
        d = json.loads(_PROJECT.read_text())
        base, key = d.get("oss_host"), d.get("api_key")
        if base and key:
            return base.rstrip("/"), key
    return require("INSFORGE_BASE_URL").rstrip("/"), require("INSFORGE_API_KEY")


def make_db():
    """Postgres when GSA_DATABASE_URL is set, otherwise the InsForge REST API."""
    url = env("GSA_DATABASE_URL")
    if url:
        from gsa.adapters.postgres import PostgresDB
        return PostgresDB(url)
    from gsa.adapters.insforge import InsForgeDB
    return InsForgeDB()
