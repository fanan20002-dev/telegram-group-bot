"""One-time, owner-approved internal-only staff appreciation and welcome; no pinning."""
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import asyncio
import hashlib
import logging
import os
from telegram import InputFile
from telegram.error import BadRequest, Forbidden, RetryAfter

RUN_ID = "staff-thanks-internal-approved-20261231T202817Z"
START = datetime(2026, 12, 31, 20, 28, 17, tzinfo=timezone.utc)
EXPIRES = datetime(2026, 12, 31, 21, 30, tzinfo=timezone.utc)
ASSET = Path(__file__).with_name("staff-thanks-approved-20261231.jpg")
ASSET_SHA256 = "e7a9828e50d884b655f9a207fa426081b04add437939d17211a37759ca119107"
LOG = logging.getLogger("groupbot.staff_thanks_notice")

@contextmanager
def _transaction(db):
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise

def _utc():
    return datetime.now(timezone.utc)

def _active():
    return START <= _utc() < EXPIRES

def _eligible(db,cid):
    return bool(db.execute("SELECT 1 FROM external_group_control e JOIN watched_groups w ON w.chat_id=e.chat_id WHERE e.chat_id=? AND e.is_external=0 AND e.is_member=1 AND e.enabled=1",(cid,)).fetchone())

async def _call(call, **kw):
    for attempt in range(3):
        try:
            return await call(**kw)
        except RetryAfter as exc:
            delay = exc.retry_after
            if hasattr(delay, "total_seconds"):
                delay = delay.total_seconds()
            if attempt == 2 or delay > 60 or _utc().timestamp() + delay + 1 >= EXPIRES.timestamp():
                raise
            await asyncio.sleep(float(delay)+1)

async def publish(bot,db):
    if not _active():
        return
    try:
        await _publish(bot,db)
    except Exception as exc:
        LOG.error("Staff thanks run=%s stopped error_type=%s",RUN_ID,type(exc).__name__)

async def _publish(bot,db):
    if not _active():
        return
    data=ASSET.read_bytes()
    if hashlib.sha256(data).hexdigest()!=ASSET_SHA256:
        LOG.error("Staff thanks run=%s asset_mismatch",RUN_ID)
        return
    me=await bot.get_me()
    if (me.username or "").lower()!="khaled211_bot":
        LOG.error("Staff thanks run=%s identity_mismatch",RUN_ID)
        return
    owner_id=int(os.environ.get("OWNER_ID", "0") or 0)
    if owner_id<=0:
        LOG.error("Staff thanks run=%s owner_unavailable",RUN_ID)
        return
    candidates={int(cid) for (cid,) in db.execute(
        "SELECT e.chat_id FROM external_group_control e JOIN watched_groups w ON w.chat_id=e.chat_id WHERE e.is_external=0 AND e.is_member=1 AND e.enabled=1"
    ).fetchall() if int(cid)<0}
    with _transaction(db):
        db.execute("CREATE TABLE IF NOT EXISTS bot_ad_manual_runs(ad_date TEXT PRIMARY KEY, claimed_at TEXT NOT NULL)")
        db.execute("""CREATE TABLE IF NOT EXISTS staff_thanks_notice_receipts(
            run_id TEXT NOT NULL, chat_id INTEGER NOT NULL, send_status TEXT NOT NULL, message_id INTEGER,
            PRIMARY KEY(run_id,chat_id)) WITHOUT ROWID""")
        claim=db.execute("INSERT OR IGNORE INTO bot_ad_manual_runs VALUES(?,?)",(RUN_ID,_utc().isoformat()))
        if claim.rowcount==1:
            db.executemany("INSERT INTO staff_thanks_notice_receipts VALUES(?,?,'pending',NULL)",[(RUN_ID,cid) for cid in candidates])
        db.execute("UPDATE staff_thanks_notice_receipts SET send_status='unknown' WHERE run_id=? AND send_status='sending'",(RUN_ID,))
    rows=db.execute("SELECT chat_id FROM staff_thanks_notice_receipts WHERE run_id=? AND send_status='pending' ORDER BY chat_id",(RUN_ID,)).fetchall()
    for (cid,) in rows:
        if not _active():
            break
        allowed=False
        if cid in candidates and _eligible(db,cid):
            try:
                chat=await _call(bot.get_chat,chat_id=cid)
                if chat.type in ("group","supergroup"):
                    member=await _call(bot.get_chat_member,chat_id=cid,user_id=me.id)
                    owner=await _call(bot.get_chat_member,chat_id=cid,user_id=owner_id)
                    allowed=member.status in ("administrator","creator") and owner.status=="creator"
            except Exception:
                pass
        with _transaction(db):
            # Revalidate immediately before send, to never act on reclassified external groups.
            if not allowed or not _eligible(db,cid):
                db.execute("UPDATE staff_thanks_notice_receipts SET send_status='skipped' WHERE run_id=? AND chat_id=? AND send_status='pending'",(RUN_ID,cid))
                continue
            if not _active():
                break
            claimed=db.execute("UPDATE staff_thanks_notice_receipts SET send_status='sending' WHERE run_id=? AND chat_id=? AND send_status='pending'",(RUN_ID,cid)).rowcount
        if claimed!=1:
            continue
        mid=None
        try:
            result=await _call(bot.send_photo,chat_id=cid,photo=InputFile(data,filename="staff-thanks.jpg"))
            mid=int(result.message_id)
            status="sent" if mid>0 else "unknown"
        except (BadRequest,Forbidden,RetryAfter):
            status="failed"
        except Exception:
            status="unknown"
        with _transaction(db):
            db.execute("UPDATE staff_thanks_notice_receipts SET send_status=?,message_id=? WHERE run_id=? AND chat_id=?",(status,mid,RUN_ID,cid))
        await asyncio.sleep(.7)
    counts=dict(db.execute("SELECT send_status,COUNT(*) FROM staff_thanks_notice_receipts WHERE run_id=? GROUP BY send_status",(RUN_ID,)).fetchall())
    LOG.info("Staff thanks run=%s complete intended=%d internal_sent=%d external_sent=0 pinned=0 failed=%d unknown=%d skipped=%d pending=%d",RUN_ID,sum(counts.values()),counts.get("sent",0),counts.get("failed",0),counts.get("unknown",0)+counts.get("sending",0),counts.get("skipped",0),counts.get("pending",0))
