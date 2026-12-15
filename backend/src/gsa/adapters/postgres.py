"""Postgres database client with the same interface as InsForgeDB.

Rows come back through to_jsonb, so values have the same JSON shapes the InsForge REST API
returned (uuids and timestamps as strings, jsonb as dicts and lists). Writes go through
jsonb_populate_record, which casts JSON values to each column's type the way the REST API did.
"""
from __future__ import annotations

import atexit

from psycopg import sql
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool


def _where(eq: dict) -> sql.Composable:
    if not eq:
        return sql.SQL("")
    conds = [sql.SQL("{} = %s").format(sql.Identifier(k)) for k in eq]
    return sql.SQL(" WHERE ") + sql.SQL(" AND ").join(conds)


def _order(order: str | None) -> sql.Composable:
    """'col.desc' or 'a.asc,b.desc' (the REST API's syntax) -> ORDER BY clause."""
    if not order:
        return sql.SQL("")
    parts = []
    for item in order.split(","):
        col, _, direction = item.strip().partition(".")
        parts.append(sql.SQL("{} {}").format(sql.Identifier(col),
                                             sql.SQL("DESC" if direction == "desc" else "ASC")))
    return sql.SQL(" ORDER BY ") + sql.SQL(", ").join(parts)


class PostgresDB:
    def __init__(self, url: str) -> None:
        self.pool = ConnectionPool(url, min_size=1, max_size=5, open=True)
        atexit.register(self.pool.close)

    def _rows(self, query: sql.Composable, params: list) -> list[dict]:
        with self.pool.connection() as conn:
            return [r[0] for r in conn.execute(query, params).fetchall()]

    def select(self, table: str, select: str | None = None, order: str | None = None,
               limit: int | None = None, **eq) -> list[dict]:
        cols = sql.SQL(", ").join(sql.Identifier(c.strip()) for c in select.split(",")) if select else sql.SQL("*")
        query = sql.SQL("SELECT to_jsonb(t) FROM (SELECT {} FROM {}{}{}{}) t").format(
            cols, sql.Identifier(table), _where(eq), _order(order),
            sql.SQL(" LIMIT {}").format(sql.Literal(int(limit))) if limit else sql.SQL(""))
        return self._rows(query, list(eq.values()))

    def select_in(self, table: str, column: str, values: list[str], order: str | None = None) -> list[dict]:
        """Rows whose column is any of values (one round trip)."""
        if not values:
            return []
        query = sql.SQL("SELECT to_jsonb(t) FROM {} t WHERE {}::text = ANY(%s){}").format(
            sql.Identifier(table), sql.Identifier(column), _order(order))
        return self._rows(query, [[str(v) for v in values]])

    def insert(self, table: str, rows: list[dict]) -> list[dict]:
        out = []
        for row in rows:
            cols = sql.SQL(", ").join(sql.Identifier(k) for k in row)
            query = sql.SQL("INSERT INTO {t} ({c}) SELECT {c} FROM jsonb_populate_record(NULL::{t}, %s) "
                            "RETURNING to_jsonb({t})").format(t=sql.Identifier(table), c=cols)
            out += self._rows(query, [Jsonb(row)])
        return out

    def update(self, table: str, patch: dict, **eq) -> list[dict]:
        cols = sql.SQL(", ").join(sql.Identifier(k) for k in patch)
        query = sql.SQL("UPDATE {t} SET ({c}) = (SELECT {c} FROM jsonb_populate_record(NULL::{t}, %s)){w} "
                        "RETURNING to_jsonb({t})").format(t=sql.Identifier(table), c=cols, w=_where(eq))
        return self._rows(query, [Jsonb(patch), *eq.values()])

    def delete(self, table: str, **eq) -> None:
        query = sql.SQL("DELETE FROM {}{}").format(sql.Identifier(table), _where(eq))
        with self.pool.connection() as conn:
            conn.execute(query, list(eq.values()))
