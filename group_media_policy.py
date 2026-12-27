"""Shared moderation rule for photos, video and links (new or edited posts)."""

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
