"""Persistent, per-member owner-only internal join policy. Expiring input, durable receipt."""
import json
import logging
import re
from datetime import datetime, timezone

LOG = logging.getLogger("groupbot.owner_join_request")


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS owner_only_join_members(
        user_id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, created_by INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS owner_only_join_operations(
        operation TEXT PRIMARY KEY, user_id INTEGER NOT NULL, created_at TEXT NOT NULL, status TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS owner_only_join_attempts(
        operation TEXT NOT NULL, chat_id INTEGER NOT NULL, status TEXT NOT NULL,
        PRIMARY KEY(operation,chat_id))""")


def applies(db, uid):
    return bool(db.execute("SELECT 1 FROM owner_only_join_members WHERE user_id=?", (int(uid),)).fetchone())


def register(db, owner_id, bot_id, raw, group_ids, *, now=None):
    if not raw:
        return None
    stamp=now or datetime.now(timezone.utc)
    groups=set(map(int,group_ids))
    try:
        obj=json.loads(raw)
        operation,uid=obj["operation"],obj["user_id"]
        expiry=datetime.fromisoformat(obj["expires"].replace("Z","+00:00"))
        if not isinstance(operation,str) or not re.fullmatch(r"[A-Za-z0-9-]{8,80}",operation):
            return None
        if type(uid) is not int or not 0<uid<2**52 or uid in (owner_id,bot_id) or -uid in groups or not owner_id:
            return None
        if expiry.tzinfo is None:
            return None
    except (ValueError,KeyError,TypeError,AttributeError):
        return None
    old=db.execute("SELECT user_id,status FROM owner_only_join_operations WHERE operation=?",(operation,)).fetchone()
    if old:
        return operation if old[0]==uid and old[1]=="registered" else None
    if stamp>=expiry:
        return None
    # An explicit internal permission can clear prior internal bans only.
    # A global-all or selected external ban remains absolute outside this operation.
    ban=db.execute("SELECT scope,active FROM global_bans WHERE user_id=?",(uid,)).fetchone()
    conflict=bool(ban and ban[1] and ban[0]=="all")
    if conflict:
        LOG.warning("Owner-only join operation=%s blocked by broader active ban",operation)
        db.execute("INSERT INTO owner_only_join_operations VALUES(?,?,?,'broader_ban')",(operation,uid,stamp.isoformat()))
        db.commit()
        return None
    try:
        db.execute("INSERT OR IGNORE INTO owner_only_join_members VALUES(?,?,?)",(uid,stamp.isoformat(),owner_id))
        if ban and ban[1] and ban[0]=="internal":
            db.execute("UPDATE global_bans SET active=0 WHERE user_id=? AND scope='internal'",(uid,))
        if ban and ban[1] and ban[0]=="selected":
            for cid in groups:
                db.execute("DELETE FROM global_ban_groups WHERE user_id=? AND chat_id=?",(uid,cid))
            if not db.execute("SELECT 1 FROM global_ban_groups WHERE user_id=?",(uid,)).fetchone():
                db.execute("UPDATE global_bans SET active=0 WHERE user_id=? AND scope='selected'",(uid,))
        for cid in groups:
            # Lift only prior entry restrictions, not warnings or unrelated bans.
            # Status is deliberately not 'approved': a new Telegram request is required.
            db.execute("UPDATE reentry_restrictions SET status='request_only' WHERE chat_id=? AND user_id=? AND status IN ('pending','blocked')",(cid,uid))
            db.execute("UPDATE join_request_events SET status='request_only',decided_at='',decided_by=0 WHERE chat_id=? AND user_id=? AND status='approved'",(cid,uid))
            db.execute("DELETE FROM global_ban_attempts WHERE user_id=? AND chat_id=?",(uid,cid))
        db.execute("INSERT INTO owner_only_join_operations VALUES(?,?,?,'registered')",(operation,uid,stamp.isoformat()))
        db.commit()
    except BaseException:
        db.rollback()
        raise
    LOG.info("Owner-only join registered operation=%s scope=internal groups=%d",operation,len(groups))
    return operation


async def reconcile(bot,db,operation,group_ids,ban_applies):
    """One-shot per group: unban only if banned, never add or approve the member.
    Failed groups can retry while the operation is registered; later disciplinary
    bans take precedence. Existing members aren't removed.
    """
    if not operation:
        return
    row=db.execute("SELECT user_id FROM owner_only_join_operations WHERE operation=? AND status='registered'",(operation,)).fetchone()
    if not row:
        return
    uid=int(row[0])
    groups=set(map(int,group_ids))
    for cid in groups:
        attempt=db.execute("SELECT status FROM owner_only_join_attempts WHERE operation=? AND chat_id=?",(operation,cid)).fetchone()
        if attempt and attempt[0]=="success":
            continue
        if ban_applies(uid,cid):
            continue
        restriction=db.execute("SELECT status FROM reentry_restrictions WHERE chat_id=? AND user_id=?",(cid,uid)).fetchone()
        if restriction and restriction[0] in ("pending","blocked"):
            continue
        status="failed"
        try:
            m=await bot.get_chat_member(chat_id=cid,user_id=uid)
            if str(m.status).lower()=="kicked":
                if not await bot.unban_chat_member(chat_id=cid,user_id=uid,only_if_banned=True):
                    raise RuntimeError("Telegram did not confirm unban")
                m=await bot.get_chat_member(chat_id=cid,user_id=uid)
            if str(m.status).lower() in ("left","member","administrator","creator","restricted"):
                status="success"
        except Exception:
            # Unknown target is not treated as confirmation; retry if permissions allow.
            pass
        db.execute("INSERT OR REPLACE INTO owner_only_join_attempts VALUES(?,?,?)",(operation,cid,status))
        db.commit()
    attempts={int(c):s for c,s in db.execute("SELECT chat_id,status FROM owner_only_join_attempts WHERE operation=?",(operation,))}
    ok=sum(attempts.get(c)=="success" for c in groups)
    failed=sum(attempts.get(c)=="failed" for c in groups)
    LOG.info("Owner-only join verified operation=%s intended=%d confirmed=%d failed=%d pending=%d",operation,len(groups),ok,failed,len(groups)-ok-failed)
    if ok==len(groups) and groups:
        db.execute("UPDATE owner_only_join_operations SET status='completed' WHERE operation=?",(operation,))
        db.commit()
