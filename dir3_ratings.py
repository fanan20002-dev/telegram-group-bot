"""One editable rating per verified Telegram account and encyclopedia section."""

from contextlib import closing
import json
import logging
import sqlite3

ROUTE = "/dir3/api/rating"
# Stable public section IDs shared with the encyclopedia frontend; do not reorder.
SECTION_IDS = range(20)
ORIGINAL_TABLE = "tg_dir3_section_ratings"
EXTRA_TABLE = "tg_dir3_extended_section_ratings"
INTERACTIVE_TABLE = "tg_dir3_interactive_section_ratings"
CULTURE_TABLE = "tg_dir3_culture_section_ratings"
ROOM_TABLE = "tg_dir3_room_section_ratings"
NOVEL_TABLE = "tg_dir3_novel_section_ratings"
SCORES = range(1, 6)
MAX_BODY = 1024
log = logging.getLogger("groupbot.dir3_ratings")


def install(db):
    """The host completes this migration before serving Mini App requests."""
    db.execute("""
        CREATE TABLE IF NOT EXISTS tg_dir3_section_ratings (
            category INTEGER NOT NULL
                CHECK(typeof(category) = 'integer' AND category BETWEEN 0 AND 10),
            user_id INTEGER NOT NULL CHECK(typeof(user_id) = 'integer' AND user_id > 0),
            score INTEGER NOT NULL
                CHECK(typeof(score) = 'integer' AND score BETWEEN 1 AND 5),
            PRIMARY KEY(category, user_id)
        ) WITHOUT ROWID
    """)

    # New sections are in a separate table: no migration, rewrite or deletion
    # of existing votes. Section IDs 0..10 and their table stay unchanged.
    db.execute("""
        CREATE TABLE IF NOT EXISTS tg_dir3_extended_section_ratings (
            category INTEGER NOT NULL
                CHECK(typeof(category) = 'integer' AND category BETWEEN 11 AND 13),
            user_id INTEGER NOT NULL CHECK(typeof(user_id) = 'integer' AND user_id > 0),
            score INTEGER NOT NULL
                CHECK(typeof(score) = 'integer' AND score BETWEEN 1 AND 5),
            PRIMARY KEY(category, user_id)
        ) WITHOUT ROWID
    """)

    db.execute("""
        CREATE TABLE IF NOT EXISTS tg_dir3_interactive_section_ratings (
            category INTEGER NOT NULL
                CHECK(typeof(category) = 'integer' AND category BETWEEN 14 AND 16),
            user_id INTEGER NOT NULL CHECK(typeof(user_id) = 'integer' AND user_id > 0),
            score INTEGER NOT NULL
                CHECK(typeof(score) = 'integer' AND score BETWEEN 1 AND 5),
            PRIMARY KEY(category, user_id)
        ) WITHOUT ROWID
    """)

    db.execute("""
        CREATE TABLE IF NOT EXISTS tg_dir3_culture_section_ratings (
            category INTEGER NOT NULL CHECK(typeof(category) = 'integer' AND category = 17),
            user_id INTEGER NOT NULL CHECK(typeof(user_id) = 'integer' AND user_id > 0),
            score INTEGER NOT NULL CHECK(typeof(score) = 'integer' AND score BETWEEN 1 AND 5),
            PRIMARY KEY(category, user_id)
        ) WITHOUT ROWID
    """)

    db.execute("""
        CREATE TABLE IF NOT EXISTS tg_dir3_room_section_ratings (
            category INTEGER NOT NULL CHECK(typeof(category) = 'integer' AND category = 18),
            user_id INTEGER NOT NULL CHECK(typeof(user_id) = 'integer' AND user_id > 0),
            score INTEGER NOT NULL CHECK(typeof(score) = 'integer' AND score BETWEEN 1 AND 5),
            PRIMARY KEY(category, user_id)
        ) WITHOUT ROWID
    """)

    db.execute("""
        CREATE TABLE IF NOT EXISTS tg_dir3_novel_section_ratings (
            category INTEGER NOT NULL CHECK(typeof(category) = 'integer' AND category = 19),
            user_id INTEGER NOT NULL CHECK(typeof(user_id) = 'integer' AND user_id > 0),
            score INTEGER NOT NULL CHECK(typeof(score) = 'integer' AND score BETWEEN 1 AND 5),
            PRIMARY KEY(category, user_id)
        ) WITHOUT ROWID
    """)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON property")
        result[key] = value
    return result


def _read_or_save(db_path, uid, category, score):
    # A write and its reported snapshot are one transaction. A read obtains the
    # total and own rating from the same SELECT; no account IDs are serialized.
    # Both table names are fixed constants; all request values are still bound.
    table = ORIGINAL_TABLE if category <= 10 else EXTRA_TABLE if category <= 13 else INTERACTIVE_TABLE if category <= 16 else CULTURE_TABLE if category == 17 else ROOM_TABLE if category == 18 else NOVEL_TABLE
    with closing(sqlite3.connect(db_path, timeout=3)) as db, db:
        if score is not None:
            db.execute(f"""
                INSERT INTO {table}(category, user_id, score)
                VALUES (?, ?, ?)
                ON CONFLICT(category, user_id) DO UPDATE SET score = excluded.score
                WHERE score != excluded.score
            """, (category, uid, score))
        count, average, mine = db.execute(f"""
            SELECT COUNT(*), AVG(score),
                   MAX(CASE WHEN user_id = ? THEN score END)
            FROM {table} WHERE category = ?
        """, (uid, category)).fetchone()
    return {"count": count, "average": average, "mine": mine}


def handle(handler, token, db_path, verify_init_data, respond):
    uid = verify_init_data(handler.headers.get("X-Telegram-Init-Data", ""), token)
    if uid is None:
        respond(handler, 401, {"error": "افتح الموسوعة من زر البوت في تيليجرام للتقييم."})
        return

    content_type = handler.headers.get("Content-Type", "").partition(";")[0].strip().lower()
    if content_type != "application/json":
        respond(handler, 415, {"error": "صيغة الطلب غير صالحة."})
        return
    try:
        length = int(handler.headers.get("Content-Length", "0"))
    except ValueError:
        respond(handler, 400, {"error": "بيانات التقييم غير صالحة."})
        return
    if not 2 <= length <= MAX_BODY:
        respond(handler, 413, {"error": "حجم الطلب غير صالح."})
        return

    try:
        body = json.loads(handler.rfile.read(length).decode("utf-8"), object_pairs_hook=_unique_object)
        if type(body) is not dict or set(body) not in ({"category"}, {"category", "score"}):
            raise ValueError("Unexpected rating fields")
        category = body["category"]
        if type(category) is not int or category not in SECTION_IDS:
            raise ValueError("Unknown rating category")
        score = body.get("score")
        if "score" in body and (type(score) is not int or score not in SCORES):
            raise ValueError("Unknown rating score")
    except (ValueError, RecursionError):
        respond(handler, 400, {"error": "اختر قسمًا صحيحًا وتقييمًا من نجمة إلى خمس نجوم."})
        return

    try:
        result = _read_or_save(db_path, uid, category, score)
    except sqlite3.Error as exc:
        # Keep database paths, user IDs, request bodies and Telegram launch data out of logs.
        log.warning("Encyclopedia rating storage unavailable: %s", type(exc).__name__)
        respond(handler, 503, {"error": "التقييم غير متاح الآن. حاول مجددًا بعد قليل."})
    else:
        respond(handler, 200, result)
