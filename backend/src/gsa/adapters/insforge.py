"""Thin InsForge Database REST client (PostgREST-style). Uses the admin API key,
which bypasses RLS — our server-only tables have RLS on with no policies.
"""
from __future__ import annotations

import os

import requests

from gsa.settings import env, insforge_conn

_TIMEOUT = 30
_http = requests.Session()  # keep-alive: one TLS handshake per connection, not per query


class InsForgeDB:
    def __init__(self) -> None:
        self.base, self.key = insforge_conn()
        self.host = None
        ip = env("GSA_DB_IP")  # local only: reach the DB by IP when a network blocks its hostname
        if ip:
            self.host = self.base.split("://", 1)[1].split("/")[0]
            self.base = f"https://{ip}"
            _http.verify = False  # the certificate names the hostname, not the IP

    def _headers(self, extra: dict | None = None) -> dict:
        h = {"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"}
        if self.host:
            h["Host"] = self.host
        if extra:
            h.update(extra)
        return h

    def _url(self, table: str) -> str:
        return f"{self.base}/api/database/records/{table}"

    def select(self, table: str, select: str | None = None, order: str | None = None,
               limit: int | None = None, **eq) -> list[dict]:
        params: dict = {k: f"eq.{v}" for k, v in eq.items()}
        if select:
            params["select"] = select
        if order:
            params["order"] = order
        if limit:
            params["limit"] = limit
        r = _http.get(self._url(table), headers=self._headers(), params=params, timeout=_TIMEOUT)
        r.raise_for_status()
        return r.json()

    def select_in(self, table: str, column: str, values: list[str], order: str | None = None) -> list[dict]:
        """Rows whose column is any of values (one round trip)."""
        if not values:
            return []
        params = {column: "in.(" + ",".join(f'"{v}"' for v in values) + ")"}
        if order:
            params["order"] = order
        r = _http.get(self._url(table), headers=self._headers(), params=params, timeout=_TIMEOUT)
        r.raise_for_status()
        return r.json()

    def insert(self, table: str, rows: list[dict]) -> list[dict]:
        r = _http.post(self._url(table), headers=self._headers({"Prefer": "return=representation"}),
                          json=rows, timeout=_TIMEOUT)
        r.raise_for_status()
        return r.json()

    def update(self, table: str, patch: dict, **eq) -> list[dict]:
        params = {k: f"eq.{v}" for k, v in eq.items()}
        r = _http.patch(self._url(table), headers=self._headers({"Prefer": "return=representation"}),
                           params=params, json=patch, timeout=_TIMEOUT)
        r.raise_for_status()
        return r.json()

    def delete(self, table: str, **eq) -> None:
        params = {k: f"eq.{v}" for k, v in eq.items()}
        r = _http.delete(self._url(table), headers=self._headers(), params=params, timeout=_TIMEOUT)
        r.raise_for_status()
