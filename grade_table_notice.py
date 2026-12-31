"""One-time, owner-approved internal-only grade table; no pinning."""
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import asyncio
import hashlib
import logging
import os
from telegram import InputFile
from telegram.error import BadRequest, Forbidden, RetryAfter

RUN_ID = "grade-table-internal-approved-20261231T154038Z"
START = datetime(2026, 12, 31, 15, 40, 38, tzinfo=timezone.utc)
EXPIRES = datetime(2026, 12, 31, 16, 30, tzinfo=timezone.utc)
ASSET = Path(__file__).with_name("grade-table-approved-20261231.jpg")
ASSET_SHA256 = "2de5ee7f1b197a6700ad5283462f0e2e11ca444995034015aaa31e5074d579d4"
LOG = logging.getLogger("groupbot.grade_table_notice")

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
        LOG.error("Grade table run=%s stopped error_type=%s",RUN_ID,type(exc).__name__)

async def _publish(bot,db):
    if not _active():
        return
    data=ASSET.read_bytes()
    if hashlib.sha256(data).hexdigest()!=ASSET_SHA256:
        LOG.error("Grade table run=%s asset_mismatch",RUN_ID)
        return
    me=await bot.get_me()
    if (me.username or "").lower()!="khaled211_bot":
        LOG.error("Grade table run=%s identity_mismatch",RUN_ID)
        return
    owner_id=int(os.environ.get("OWNER_ID", "0") or 0)
    if owner_id<=0:
        LOG.error("Grade table run=%s owner_unavailable",RUN_ID)
        return
    candidates={int(cid) for (cid,) in db.execute(
        "SELECT e.chat_id FROM external_group_control e JOIN watched_groups w ON w.chat_id=e.chat_id WHERE e.is_external=0 AND e.is_member=1 AND e.enabled=1"
    ).fetchall() if int(cid)<0}
    with _transaction(db):
        db.execute("CREATE TABLE IF NOT EXISTS bot_ad_manual_runs(ad_date TEXT PRIMARY KEY, claimed_at TEXT NOT NULL)")
        db.execute("""CREATE TABLE IF NOT EXISTS grade_table_notice_receipts(
            run_id TEXT NOT NULL, chat_id INTEGER NOT NULL, send_status TEXT NOT NULL, message_id INTEGER,
            PRIMARY KEY(run_id,chat_id)) WITHOUT ROWID""")
        claim=db.execute("INSERT OR IGNORE INTO bot_ad_manual_runs VALUES(?,?)",(RUN_ID,_utc().isoformat()))
        if claim.rowcount==1:
            db.executemany("INSERT INTO grade_table_notice_receipts VALUES(?,?,'pending',NULL)",[(RUN_ID,cid) for cid in candidates])
        db.execute("UPDATE grade_table_notice_receipts SET send_status='unknown' WHERE run_id=? AND send_status='sending'",(RUN_ID,))
    rows=db.execute("SELECT chat_id FROM grade_table_notice_receipts WHERE run_id=? AND send_status='pending' ORDER BY chat_id",(RUN_ID,)).fetchall()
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
                db.execute("UPDATE grade_table_notice_receipts SET send_status='skipped' WHERE run_id=? AND chat_id=? AND send_status='pending'",(RUN_ID,cid))
                continue
            if not _active():
                break
            claimed=db.execute("UPDATE grade_table_notice_receipts SET send_status='sending' WHERE run_id=? AND chat_id=? AND send_status='pending'",(RUN_ID,cid)).rowcount
        if claimed!=1:
            continue
        mid=None
        try:
            result=await _call(bot.send_photo,chat_id=cid,photo=InputFile(data,filename="grade-table.jpg"))
            mid=int(result.message_id)
            status="sent" if mid>0 else "unknown"
        except (BadRequest,Forbidden,RetryAfter):
            status="failed"
        except Exception:
            status="unknown"
        with _transaction(db):
            db.execute("UPDATE grade_table_notice_receipts SET send_status=?,message_id=? WHERE run_id=? AND chat_id=?",(status,mid,RUN_ID,cid))
        await asyncio.sleep(.7)
    counts=dict(db.execute("SELECT send_status,COUNT(*) FROM grade_table_notice_receipts WHERE run_id=? GROUP BY send_status",(RUN_ID,)).fetchall())
    LOG.info("Grade table run=%s complete intended=%d internal_sent=%d external_sent=0 pinned=0 failed=%d unknown=%d skipped=%d pending=%d",RUN_ID,sum(counts.values()),counts.get("sent",0),counts.get("failed",0),counts.get("unknown",0)+counts.get("sending",0),counts.get("skipped",0),counts.get("pending",0))
