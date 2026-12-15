"""PostgresDB against a real local database (GSA_DATABASE_URL), returning REST-API-shaped rows."""
import os

import pytest
from psycopg import sql

from gsa.adapters.postgres import PostgresDB

URL = os.environ.get("GSA_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="needs GSA_DATABASE_URL")


@pytest.fixture
def db():
    d = PostgresDB(URL)
    yield d
    d.delete("gs_skills", updated_by="adapter-test")


def test_insert_applies_defaults_and_returns_json_shapes(db):
    row = db.insert("gs_skills", [{"name": "s1", "content": "c", "updated_by": "adapter-test"}])[0]
    assert row["enabled"] is True
    assert isinstance(row["id"], str) and isinstance(row["updated_at"], str)


def test_select_eq_order_limit_and_columns(db):
    db.insert("gs_skills", [{"name": n, "content": "c", "updated_by": "adapter-test"} for n in ("b", "a", "c")])
    rows = db.select("gs_skills", order="name.desc", limit=2, updated_by="adapter-test")
    assert [r["name"] for r in rows] == ["c", "b"]
    assert db.select("gs_skills", select="name", name="a", updated_by="adapter-test") == [{"name": "a"}]


def test_select_by_uuid_and_select_in(db):
    ids = [r["id"] for r in db.insert("gs_skills", [{"name": n, "content": "c", "updated_by": "adapter-test"}
                                                    for n in ("x", "y")])]
    assert db.select("gs_skills", id=ids[0])[0]["name"] == "x"
    assert [r["name"] for r in db.select_in("gs_skills", "id", ids, order="name.asc")] == ["x", "y"]


def test_update_and_delete(db):
    sid = db.insert("gs_skills", [{"name": "u", "content": "c", "updated_by": "adapter-test"}])[0]["id"]
    assert db.update("gs_skills", {"enabled": False}, id=sid)[0]["enabled"] is False
    db.delete("gs_skills", id=sid)
    assert db.select("gs_skills", id=sid) == []


def test_jsonb_round_trip_and_none_is_sql_null(db):
    hotel = "adapter-test-hotel"
    db.insert("gs_hotel_config", [{"hotel_id": hotel, "section": "s", "value": {"a": [1, 2]}}])
    assert db.select("gs_hotel_config", hotel_id=hotel)[0]["value"] == {"a": [1, 2]}
    db.insert("gs_enquiries", [{"hotel_id": hotel, "thread_id": "t", "draft": {"x": 1}}])
    db.update("gs_enquiries", {"draft": None}, hotel_id=hotel)
    query = sql.SQL("SELECT to_jsonb(count(*)) FROM gs_enquiries WHERE hotel_id = %s AND draft IS NULL")
    assert db._rows(query, [hotel]) == [1]
    db.delete("gs_enquiries", hotel_id=hotel)
    db.delete("gs_hotel_config", hotel_id=hotel)
