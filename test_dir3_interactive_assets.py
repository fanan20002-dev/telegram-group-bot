"""Public catalog contract and additive SQLite migration."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3

import httpx

import dir3_ratings
from test_student_web import A, server


def test_interactive_catalog_public_revalidation():
    url = "/dir3/sections-210.json?v=20261229-civil40"
    with server() as (base, _), httpx.Client(base_url=base, trust_env=False) as client:
        result = client.get(url, headers={"Accept-Encoding": "gzip"})
        assert result.status_code == 200
        assert result.headers["Content-Type"].startswith("application/json")
        assert result.headers["Content-Encoding"] == "gzip"
        assert result.headers["Vary"] == "Accept-Encoding"
        cards = result.json()
        assert {key: len(items) for key, items in cards.items()} == {"14": 30, "15": 70, "16": 70, "17": 40}
        for key, items in cards.items():
            assert len({item["title"] for item in items}) == len(items)
            if key != "16":
                assert all(item["sources"] and all("://" not in name for name in item["sources"]) for item in items)
        assert result.content == Path(__file__).with_name("dir3_sections_interactive.json").read_bytes()
        again = client.get(url, headers={"Accept-Encoding": "gzip", "If-None-Match": result.headers["ETag"]})
        assert again.status_code == 304 and not again.content


def test_previous_rating_tables_unchanged(tmp_path):
    path = tmp_path / "catalog.db"
    with closing(sqlite3.connect(path)) as db, db:
        for table, lo, hi in [(dir3_ratings.ORIGINAL_TABLE, 0, 10), (dir3_ratings.EXTRA_TABLE, 11, 13)]:
            db.execute(f"CREATE TABLE {table} (category INTEGER CHECK(category BETWEEN {lo} AND {hi}), user_id INTEGER, score INTEGER, PRIMARY KEY(category,user_id)) WITHOUT ROWID")
            db.execute(f"INSERT INTO {table} VALUES (?, ?, 5)", (hi, A))
        old_schema = db.execute("SELECT name, sql FROM sqlite_master ORDER BY name").fetchall()
        dir3_ratings.install(db)
        dir3_ratings.install(db)
        for name, sql in old_schema:
            assert db.execute("SELECT sql FROM sqlite_master WHERE name = ?", (name,)).fetchone() == (sql,)
    assert dir3_ratings._read_or_save(path, A, 10, None) == {"count": 1, "average": 5, "mine": 5}
    assert dir3_ratings._read_or_save(path, A, 13, None) == {"count": 1, "average": 5, "mine": 5}
    assert dir3_ratings._read_or_save(path, A, 14, 4) == {"count": 1, "average": 4, "mine": 4}
