"""Shared moderation rule for photos, video and links (new or edited posts)."""

import unicodedata

PHOTO_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".gif", ".bmp", ".tiff", ".avif"}
VIDEO_EXTENSIONS = {".mp4", ".m4v", ".mov", ".webm", ".mkv", ".avi", ".3gp", ".mpeg", ".mpg", ".wmv"}
MEDIA_WARNING_LIMIT = 2
ACTIVATION_KEY = "media_link_two_warning_rollout_v2"


def content_reasons(message, settings, has_link):
    """One reason per matching type; a mixed post still counts once."""
    document = getattr(message, "document", None)
    mime = str(getattr(document, "mime_type", "") or "").lower()
    name = str(getattr(document, "file_name", "") or "").lower()
    suffix = "." + name.rsplit(".", 1)[-1] if "." in name else ""
    generic = mime in {"", "application/octet-stream"}
    photo = bool(getattr(message, "photo", None) or mime.startswith("image/")
                 or (generic and suffix in PHOTO_EXTENSIONS))
    video = bool(getattr(message, "video", None) or getattr(message, "video_note", None)
                 or getattr(message, "animation", None) or mime.startswith("video/")
                 or (generic and suffix in VIDEO_EXTENSIONS))
    reasons = []
    if settings.get("photos") and photo:
        reasons.append("صورة")
    if settings.get("videos") and video:
        reasons.append("مقطع فيديو")
    if settings.get("links") and has_link(message):
        reasons.append("رابط")
    return reasons


def activate_existing_groups(db, ensure_settings, timestamp):
    """Enable once for active groups. Future authorized settings changes persist."""
    if db.execute("SELECT 1 FROM bot_migrations WHERE migration_key=?", (ACTIVATION_KEY,)).fetchone():
        return
    groups = db.execute("""SELECT chat_id,is_external FROM external_group_control
        WHERE chat_id<0 AND enabled=1 AND is_member=1
        UNION ALL SELECT w.chat_id,0 FROM watched_groups w
        WHERE w.chat_id<0 AND NOT EXISTS (
            SELECT 1 FROM external_group_control e WHERE e.chat_id=w.chat_id
        )""").fetchall()
    for cid, _ in groups:
        ensure_settings(cid)
    try:
        for cid, _ in groups:
            db.execute("UPDATE settings SET links=1,photos=1,videos=1 WHERE chat_id=?", (cid,))
        db.execute("INSERT INTO bot_migrations VALUES(?,?)", (ACTIVATION_KEY, timestamp))
        db.commit()
    except Exception:
        db.rollback()
        raise

    return (sum(not external for _, external in groups), sum(bool(external) for _, external in groups))


def _title_key(title):
    # Match the precise name with optional decorative emoji/punctuation.
    return " ".join("".join(c if unicodedata.category(c)[0] in ("L", "N") else " "
                            for c in str(title or "")).split())


def activate_innovation_group(db, ensure_settings):
    """Bind the one named, active internal group. Never select by partial name."""
    db.execute("""CREATE TABLE IF NOT EXISTS innovation_link_policy (
        singleton INTEGER PRIMARY KEY CHECK(singleton=1), chat_id INTEGER NOT NULL UNIQUE
    )""")
    row = db.execute("SELECT chat_id FROM innovation_link_policy WHERE singleton=1").fetchone()
    if row:
        return row[0] if innovation_group(db, row[0]) else None
    candidates = db.execute("""SELECT w.chat_id, COALESCE(NULLIF(e.title,''),w.title)
        FROM watched_groups w LEFT JOIN external_group_control e ON e.chat_id=w.chat_id
        WHERE w.chat_id<0 AND COALESCE(e.is_external,0)=0
        AND COALESCE(e.is_member,1)=1 AND COALESCE(e.enabled,1)=1""").fetchall()
    matches = [cid for cid,title in candidates if _title_key(title) == "ملتقى الابتكار الطلابي"]
    if len(matches) != 1:
        return None
    cid = matches[0]
    ensure_settings(cid)
    db.execute("INSERT INTO innovation_link_policy VALUES(1,?)", (cid,))
    db.execute("UPDATE settings SET links=1,photos=0,videos=0 WHERE chat_id=?", (cid,))
    db.commit()
    return cid


def innovation_group(db, chat_id):
    """Bound chat ID, still internal and active; a changed title cannot affect another group."""
    return bool(db.execute("""SELECT 1 FROM innovation_link_policy p
        JOIN watched_groups w ON w.chat_id=p.chat_id
        LEFT JOIN external_group_control e ON e.chat_id=p.chat_id
        WHERE p.chat_id=? AND COALESCE(e.is_external,0)=0
        AND COALESCE(e.is_member,1)=1 AND COALESCE(e.enabled,1)=1""", (chat_id,)).fetchone())
