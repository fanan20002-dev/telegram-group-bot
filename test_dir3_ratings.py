"""HTTP and persistence regression checks for section ratings."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import sqlite3
import time

import httpx
import pytest

import bot_rating
import dir3_ratings
import student_web
from test_student_web import A, B, init_data, server


def test_section_rating_http_and_persistence():
    active = "/dir3/api/rating"
    zero = {"average": None, "count": 0, "mine": None}
    with server() as (base, db_path), httpx.Client(base_url=base, trust_env=False) as client:
        with closing(sqlite3.connect(db_path)) as db:
            bot_rating.initialize(db)
            bot_rating.save(db, A, 4)
            # Startup is idempotent and works alongside the existing ratings.
            student_web.install(db)

        def request(body, uid=A, *, launch=None):
            raw = init_data(uid) if launch is None else launch
            return client.post(active, json=body, headers={"X-Telegram-Init-Data": raw})

        assert client.get(active).status_code == 404
        assert client.post(active, json={"category": 0}).status_code == 401
        assert request({"category": 0, "score": 4}, launch="invalid").status_code == 401
        assert request({"category": 0}, launch=init_data(A, int(time.time()) - student_web.AUTH_AGE - 10)).status_code == 401
        assert request({"category": 0}, launch=init_data(A).replace("10001", "10002")).status_code == 401
        valid_headers = {"X-Telegram-Init-Data": init_data(A), "Content-Type": "application/json"}
        assert client.post(active, content="\u007b\u007d", headers={"X-Telegram-Init-Data": init_data(A)}).status_code == 415
        assert client.post(active, content=b"x" * (dir3_ratings.MAX_BODY + 1), headers=valid_headers).status_code == 413

        bad_requests = (
            {}, [], {"category": "1"}, {"category": -1}, {"category": 20},
            {"category": 3.0}, {"category": True}, {"category": 0, "score": "5"},
            {"category": 0, "score": True}, {"category": 0, "score": 2.0},
            {"category": 0, "score": None}, {"category": 0, "score": 6},
            {"category": 0, "score": 0}, {"category": 0, "user_id": B},
        )
        for body in bad_requests:
            assert request(body).status_code == 400, body
        assert client.post(active, content='{"category":0,"category":1}', headers=valid_headers).status_code == 400
        assert client.post(active, content='{"category":0,"score":2,"score":1}', headers=valid_headers).status_code == 400
        assert client.post(active, content=b"{\xff", headers=valid_headers).status_code == 400

        read = request({"category": 0})
        assert read.status_code == 200 and read.json() == zero
        assert "no-store" in read.headers["Cache-Control"]
        assert request({"category": 0, "score": 5}).json() == {"average": 5, "count": 1, "mine": 5}
        assert request({"category": 0, "score": 1}, B).json() == {"average": 3, "count": 2, "mine": 1}
        assert request({"category": 0}, 10003).json() == {"average": 3, "count": 2, "mine": None}
        assert request({"category": 0, "score": 4}).json() == {"average": 2.5, "count": 2, "mine": 4}
        assert request({"category": 0, "score": 4}).json() == {"average": 2.5, "count": 2, "mine": 4}
        assert request({"category": 10}, A).json() == zero
        assert request({"category": 10, "score": 3}, A).json() == {"average": 3, "count": 1, "mine": 3}
        assert request({"category": 9}, A).json() == zero
        for n in (11, 12, 13):
            assert request({"category": n}, A).json() == zero
            assert request({"category": n, "score": n-9}, A).json() == {
                "average": n-9, "count": 1, "mine": n-9,
            }
        assert request({"category": 11, "score": 5}, A).json() == {
            "average": 5, "count": 1, "mine": 5,
        }
        assert request({"category": 12}, A).json()["mine"] == 3
        assert request({"category": 10}, A).json()["mine"] == 3


        for category in (14, 15, 16, 17, 18, 19):
            assert request({"category": category}, A).json() == zero
            assert request({"category": category, "score": 3}, A).json() == {"average": 3, "count": 1, "mine": 3}
            assert request({"category": category, "score": 5}, A).json() == {"average": 5, "count": 1, "mine": 5}
            assert request({"category": category, "score": 1}, B).json() == {"average": 3, "count": 2, "mine": 1}
        assert request({"category": 12}, A).json()["mine"] == 3
        assert request({"category": 0}, A).json()["mine"] == 4

        # Concurrent HTTP submissions by one account do not create multiple rows.
        with ThreadPoolExecutor(max_workers=4) as pool:
            assert all(r.status_code == 200 for r in pool.map(
                lambda s: request({"category": 7, "score": s}), [1, 2, 3, 5]
            ))
        assert request({"category": 7}, A).json()["count"] == 1

        assert client.get("/dir3/").status_code == 200
        for path in ("/dir3/room-entry.js", "/dir3/room.js"):
            asset = client.get(path, headers={"Accept-Encoding": "gzip"})
            assert asset.status_code == 200
            assert asset.headers["Content-Type"].startswith("application/javascript")
            assert asset.headers["Content-Encoding"] == "gzip"
            assert client.get(path, headers={"If-None-Match": asset.headers["ETag"]}).status_code == 304
        assert client.get("/apps/").status_code == 200
        other = client.post("/api/student/load", json={}, headers={"X-Telegram-Init-Data": init_data(A)})
        assert other.status_code == 200 and other.json()["pages"][0]["title"] == "جدول محفوظ"

        with closing(sqlite3.connect(db_path)) as db:
            assert db.execute("SELECT user_id, score FROM bot_ratings").fetchall() == [(A, 4)]
            assert db.execute("SELECT score FROM tg_dir3_section_ratings WHERE user_id = ? AND category = ?", (A, 0)).fetchone() == (4,)
            with pytest.raises(sqlite3.IntegrityError):
                db.execute("INSERT INTO tg_dir3_section_ratings VALUES (12, 10201, 5)")
            with pytest.raises(sqlite3.IntegrityError):
                db.execute("INSERT INTO tg_dir3_section_ratings VALUES (0, 0, 5)")
            with pytest.raises(sqlite3.IntegrityError):
                db.execute("INSERT INTO tg_dir3_section_ratings VALUES (0, 10201, 5.2)")
