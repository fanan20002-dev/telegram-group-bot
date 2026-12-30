"""Owner-authorized, expiring, one-shot internal-group join block."""
import json
import logging
import re
from datetime import datetime, timezone

LOG = logging.getLogger("groupbot.internal_join_block")


def register_request(db, owner_id, bot_id, raw, group_ids, *, now=None):
    """Persist the requested scope once. Never import a user/group ID into source."""
    if not raw:
        return None
    current = now or datetime.now(timezone.utc)
    try:
        obj = json.loads(raw)
        token, user_id = obj["operation"], obj["user_id"]
        expires = datetime.fromisoformat(obj["expires"].replace("Z", "+00:00"))
        if not isinstance(token, str) or not re.fullmatch(r"[a-zA-Z0-9-]{8,80}", token):
            raise ValueError("operation")
        if type(user_id) is not int or not 0 < user_id < 2**52 or user_id in (owner_id, bot_id):
            raise ValueError("target")
        if not owner_id or expires.tzinfo is None or current >= expires:
            return None
    except (ValueError, KeyError, TypeError, AttributeError):
        LOG.warning("Internal join block request invalid")
        return None
    db.execute("""CREATE TABLE IF NOT EXISTS internal_join_block_receipts(
        operation TEXT PRIMARY KEY, user_id INTEGER NOT NULL, status TEXT NOT NULL,
        created_at TEXT NOT NULL)""")
    old = db.execute("SELECT user_id,status FROM internal_join_block_receipts WHERE operation=?", (token,)).fetchone()
    if old:
        if int(old[0]) != user_id:
            LOG.warning("Internal join block receipt target mismatch operation=%s", token)
            return None
        return token if old[1] == "registered" else None
    groups = set(map(int, group_ids))
    # Do not confuse a supergroup's -100... ID with a member's positive ID.
    if -user_id in groups:
        LOG.warning("Internal join block target matches group operation=%s", token)
        return None
    # Confirm the target from actual records in the bot's internal groups, not from an arbitrary ID.
    row = None
    for table in ("join_request_events", "member_activity"):
        for cid, name, username in db.execute(
            f"SELECT chat_id,display_name,username FROM {table} WHERE user_id=?",
            (user_id,),
        ).fetchall():
            if int(cid) in groups:
                row = (name, username)
                break
        if row:
            break
    if row is None:
        LOG.warning("Internal join block target not found in internal records operation=%s", token)
        return None
    existing = db.execute("SELECT scope,active FROM global_bans WHERE user_id=?", (user_id,)).fetchone()
    if existing and existing[1] and existing[0] != "internal":
        LOG.warning("Internal join block existing different active scope operation=%s", token)
        return None
    stamp=current.isoformat()
    try:
        if not existing or not existing[1]:
            db.execute("""INSERT INTO global_bans(user_id,display_name,username,reason,scope,active,created_by,created_at,source_chat_id)
                VALUES(?,?,?,'طلب مالك البوت: منع الانضمام للقروبات الداخلية','internal',1,?,?,0)
                ON CONFLICT(user_id) DO UPDATE SET display_name=excluded.display_name,
                username=excluded.username,reason=excluded.reason,scope='internal',
                active=1,created_by=excluded.created_by,created_at=excluded.created_at,source_chat_id=0""",
                (user_id, row[0] or "عضو", row[1] or "", owner_id, stamp))
            db.execute("DELETE FROM global_ban_groups WHERE user_id=?", (user_id,))
            db.execute("DELETE FROM global_ban_attempts WHERE user_id=?", (user_id,))
        db.execute("INSERT INTO internal_join_block_receipts VALUES(?,?,'registered',?)", (token,user_id,stamp))
        db.commit()
    except BaseException:
        db.rollback()
        raise
    LOG.info("Internal join block registered operation=%s scope=internal groups=%d", token,len(groups))
    return token


def report(db, token, group_ids):
    if not token:
        return
    row=db.execute("""SELECT r.user_id,b.scope,b.active FROM internal_join_block_receipts r
        LEFT JOIN global_bans b ON b.user_id=r.user_id WHERE r.operation=? AND r.status='registered'""", (token,)).fetchone()
    if not row or row[1]!="internal" or not row[2]:
        return
    groups=set(map(int,group_ids))
    attempts={int(cid):status for cid,status in db.execute(
        "SELECT chat_id,status FROM global_ban_attempts WHERE user_id=?", (row[0],)).fetchall()}
    success=sum(attempts.get(cid)=="success" for cid in groups)
    failure=sum(attempts.get(cid)=="failed" for cid in groups)
    LOG.info("Internal join block verified operation=%s scope=internal intended=%d confirmed=%d failed=%d pending=%d",
             token,len(groups),success,failure,len(groups)-success-failure)
