"""Aggregate bot usage. No names, messages, launch data or per-visit history."""
import asyncio
from contextlib import closing
from collections import OrderedDict
import logging
import sqlite3
from threading import Lock

log = logging.getLogger("groupbot.usage")
# Only evidence of deliberate use. General group membership, moderation logs,
# group activity, join requests and the message archive are not user visits.
SOURCES = (
    ("tg_member_services_views", "owner_id"),
    ("tg_student_pages", "uid"), ("tg_student_gpa", "uid"),
    ("tg_private_notes", "uid"), ("tg_prayer_views", "uid"),
    ("daily_records", "uid"), ("general_inquiries", "user_id"),
    ("staff_inquiries", "user_id"), ("external_support_tickets", "requester_id"),
    ("tg_arcade_v2_score_events", "user_id"),
)
# Telegram's anonymous admin and channel/service identities aren't individuals.
SYSTEM_IDS = (1087968824, 136817688, 777000)
_recent_visits = OrderedDict()
_recent_lock = Lock()


def _known(path, uid):
    key = (path, uid)
    with _recent_lock:
        if key not in _recent_visits:
            return False
        _recent_visits.move_to_end(key)
        return True


def install(db):
    with _recent_lock:
        _recent_visits.clear()
    # The bot delegates sqlite methods via a thread-local proxy.
    try:
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        db.execute("CREATE TABLE IF NOT EXISTS bot_unique_users(uid INTEGER PRIMARY KEY)")
        db.execute("CREATE TABLE IF NOT EXISTS bot_migrated_groups(old_id INTEGER PRIMARY KEY)")
        if "bot_unique_users" in tables and db.execute("SELECT 1 FROM bot_unique_users LIMIT 1").fetchone():
            return
        # "bot_added_to_group" is logged with the adding actor, not a bystander.
        if "logs" in tables:
            db.execute("""INSERT OR IGNORE INTO bot_unique_users(uid)
                SELECT user_id FROM logs WHERE action='bot_added_to_group'
                AND typeof(user_id)='integer' AND user_id>0 AND user_id NOT IN (?,?,?)""", SYSTEM_IDS)
        for table, key in SOURCES:
            if table not in tables:
                continue
            if key not in {row[1] for row in db.execute(f"PRAGMA table_info({table})")}:
                continue
            db.execute(f"""INSERT OR IGNORE INTO bot_unique_users(uid)
                SELECT {key} FROM {table} WHERE typeof({key})='integer' AND {key}>0
                AND {key} NOT IN (?,?,?)""", SYSTEM_IDS)
        db.commit()
    except sqlite3.Error:
        db.rollback()
        raise


def remember(path, uid):
    """Only called with a Telegram user ID from an update or verified initData."""
    if type(uid) is not int or not 0 < uid < 2**63 or uid in SYSTEM_IDS:
        return
    if _known(path, uid):
        return
    with closing(sqlite3.connect(path, timeout=2, isolation_level=None)) as conn:
        conn.execute("INSERT OR IGNORE INTO bot_unique_users(uid) VALUES(?)", (uid,))
    with _recent_lock:
        _recent_visits[(path, uid)] = None
        _recent_visits.move_to_end((path, uid))
        if len(_recent_visits) > 8192:
            _recent_visits.popitem(last=False)


def visit(path, uid):
    try:
        remember(path, uid)
        return True
    except sqlite3.Error:
        log.warning("Could not record usage; will retry on next interaction")
        return False


def totals(path):
    with closing(sqlite3.connect(path, timeout=2)) as conn:
        users, groups = conn.execute("""
            SELECT (SELECT COUNT(*) FROM bot_unique_users),
                   (SELECT COUNT(*) FROM external_group_control g
                     WHERE g.chat_id<0 AND g.is_member=1 AND g.enabled=1
                       AND NOT EXISTS (SELECT 1 FROM bot_migrated_groups m WHERE m.old_id=g.chat_id))
        """).fetchone()
    return {"users": users, "groups": groups}


def retire_group(path, old_id):
    with closing(sqlite3.connect(path, timeout=2, isolation_level=None)) as conn:
        conn.execute("INSERT OR IGNORE INTO bot_migrated_groups(old_id) VALUES(?)", (old_id,))


def present(member):
    return member.status in ("member", "administrator", "creator") or (
        member.status == "restricted" and bool(getattr(member, "is_member", False))
    )


async def track(update, path):
    user = update.effective_user
    if user and not user.is_bot and not _known(path, user.id):
        await asyncio.to_thread(visit, path, user.id)


def observer(path, commands, direct_call):
    """An early, non-consuming handler. Ignore bystanders and commands for other bots."""
    async def observe(update, context):
        try:
            if update.callback_query:
                await track(update, path)
                return
            cm = update.my_chat_member
            if cm:
                if cm.chat.type in ("group", "supergroup") and present(cm.new_chat_member) and not present(cm.old_chat_member):
                    await track(update, path)
                return
            msg = update.message
            if not msg:
                return
            old = msg.migrate_from_chat_id or (msg.chat.id if msg.migrate_to_chat_id else None)
            if old:
                await asyncio.to_thread(retire_group, path, old)
                return
            if msg.sender_chat or not msg.from_user or msg.from_user.is_bot:
                return
            text = (msg.text or msg.caption or "").strip()
            if msg.chat.type == "private":
                if not msg.pinned_message and not msg.new_chat_members and not msg.left_chat_member:
                    await track(update, path)
                return
            if msg.chat.type not in ("group", "supergroup"):
                return
            if msg.reply_to_message and getattr(msg.reply_to_message.from_user, "id", None) == context.bot.id:
                await track(update, path)
                return
            if text.startswith("/"):
                cmd, _, target = text.split()[0][1:].lower().partition("@")
                if cmd in commands and (not target or target == context.bot.username.lower()):
                    await track(update, path)
            elif text and direct_call(text, context.bot.username):
                await track(update, path)
        except Exception:
            # Measurement must never stop message moderation or bot commands.
            log.warning("Usage observer skipped an update")
    return observe
