"""One-time, owner-approved external-only congratulations image; no pinning."""
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import asyncio
import hashlib
import logging
from telegram import InputFile
from telegram.error import BadRequest, Forbidden, RetryAfter

RUN_ID = "exam-congrats-external-approved-20261231T145536Z"
START = datetime(2026, 12, 31, 14, 55, 36, tzinfo=timezone.utc)
EXPIRES = datetime(2026, 12, 31, 15, 45, tzinfo=timezone.utc)
ASSET = Path(__file__).with_name("exam-congrats-external-20261231.jpg")
ASSET_SHA256 = "f2f4b966cf141e2edcd31d091e8414a2c15b156a995a479b051df8f49b3b949b"
LOG = logging.getLogger("groupbot.exam_congrats_external")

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
    return bool(db.execute("SELECT 1 FROM external_group_control WHERE chat_id=? AND is_external=1 AND is_member=1 AND enabled=1",(cid,)).fetchone())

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
        LOG.error("External congratulations run=%s stopped error_type=%s",RUN_ID,type(exc).__name__)

async def _publish(bot,db):
    if not _active():
        return
    data=ASSET.read_bytes()
    if hashlib.sha256(data).hexdigest()!=ASSET_SHA256:
        LOG.error("External congratulations run=%s asset_mismatch",RUN_ID)
        return
    me=await bot.get_me()
    if (me.username or "").lower()!="khaled211_bot":
        LOG.error("External congratulations run=%s identity_mismatch",RUN_ID)
        return
    candidates={int(cid) for (cid,) in db.execute(
        "SELECT chat_id FROM external_group_control WHERE is_external=1 AND is_member=1 AND enabled=1"
    ).fetchall() if int(cid)<0}
    with _transaction(db):
        db.execute("CREATE TABLE IF NOT EXISTS bot_ad_manual_runs(ad_date TEXT PRIMARY KEY, claimed_at TEXT NOT NULL)")
        db.execute("""CREATE TABLE IF NOT EXISTS exam_congrats_external_receipts(
            run_id TEXT NOT NULL, chat_id INTEGER NOT NULL, send_status TEXT NOT NULL, message_id INTEGER,
            PRIMARY KEY(run_id,chat_id)) WITHOUT ROWID""")
        claim=db.execute("INSERT OR IGNORE INTO bot_ad_manual_runs VALUES(?,?)",(RUN_ID,_utc().isoformat()))
        if claim.rowcount==1:
            db.executemany("INSERT INTO exam_congrats_external_receipts VALUES(?,?,'pending',NULL)",[(RUN_ID,cid) for cid in candidates])
        db.execute("UPDATE exam_congrats_external_receipts SET send_status='unknown' WHERE run_id=? AND send_status='sending'",(RUN_ID,))
    rows=db.execute("SELECT chat_id FROM exam_congrats_external_receipts WHERE run_id=? AND send_status='pending' ORDER BY chat_id",(RUN_ID,)).fetchall()
    for (cid,) in rows:
        if not _active():
            break
        allowed=False
        if cid in candidates and _eligible(db,cid):
            try:
                chat=await _call(bot.get_chat,chat_id=cid)
                if chat.type in ("group","supergroup"):
                    member=await _call(bot.get_chat_member,chat_id=cid,user_id=me.id)
                    allowed=member.status in ("administrator","creator")
            except Exception:
                pass
        with _transaction(db):
            # Revalidate immediately before send, to never act on reclassified internal groups.
            if not allowed or not _eligible(db,cid):
                db.execute("UPDATE exam_congrats_external_receipts SET send_status='skipped' WHERE run_id=? AND chat_id=? AND send_status='pending'",(RUN_ID,cid))
                continue
            if not _active():
                break
            claimed=db.execute("UPDATE exam_congrats_external_receipts SET send_status='sending' WHERE run_id=? AND chat_id=? AND send_status='pending'",(RUN_ID,cid)).rowcount
        if claimed!=1:
            continue
        mid=None
        try:
            result=await _call(bot.send_photo,chat_id=cid,photo=InputFile(data,filename="exam-congrats-external.jpg"))
            mid=int(result.message_id)
            status="sent" if mid>0 else "unknown"
        except (BadRequest,Forbidden,RetryAfter):
            status="failed"
        except Exception:
            status="unknown"
        with _transaction(db):
            db.execute("UPDATE exam_congrats_external_receipts SET send_status=?,message_id=? WHERE run_id=? AND chat_id=?",(status,mid,RUN_ID,cid))
        await asyncio.sleep(.7)
    counts=dict(db.execute("SELECT send_status,COUNT(*) FROM exam_congrats_external_receipts WHERE run_id=? GROUP BY send_status",(RUN_ID,)).fetchall())
    LOG.info("External congratulations run=%s complete intended=%d external_sent=%d internal_sent=0 pinned=0 failed=%d unknown=%d skipped=%d pending=%d",RUN_ID,sum(counts.values()),counts.get("sent",0),counts.get("failed",0),counts.get("unknown",0)+counts.get("sending",0),counts.get("skipped",0),counts.get("pending",0))
