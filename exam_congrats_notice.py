"""One-time, owner-approved congratulations image, internal groups only; no unpin."""
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import asyncio
import hashlib
import logging
from telegram import InputFile
from telegram.error import BadRequest, Forbidden, RetryAfter

RUN_KEY = "exam-congrats-internal-approved-20261231T144156Z"
START = datetime(2026, 12, 31, 14, 41, 56, tzinfo=timezone.utc)
EXPIRES = datetime(2026, 12, 31, 15, 40, tzinfo=timezone.utc)
ASSET = Path(__file__).with_name("exam-congrats-approved-20261231.jpg")
ASSET_SHA256 = "342da189b57452983426fcf5d953f9e56b18d5b1253d829a58663fd86384d2d1"
LOG = logging.getLogger("groupbot.exam_congrats_notice")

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

def _report(db):
    rows=db.execute(
        "SELECT is_external,send_status,pin_status FROM exam_congrats_notice_receipts WHERE run_key=?",
        (RUN_KEY,)).fetchall()
    sent_in=sum(ext==0 and send=="sent" for ext,send,pin in rows)
    sent_out=sum(ext==1 and send=="sent" for ext,send,pin in rows)
    pin_in=sum(ext==0 and pin=="pinned" for ext,send,pin in rows)
    pin_out=sum(ext==1 and pin=="pinned" for ext,send,pin in rows)
    LOG.info("Exam congratulations notice run=%s complete intended=%d internal_sent=%d external_sent=%d internal_pinned=%d external_pinned=%d send_failed=%d send_unknown=%d skipped=%d pin_failed=%d pin_unknown=%d pin_no_permission=%d pending=%d",
             RUN_KEY,len(rows),sent_in,sent_out,pin_in,pin_out,
             sum(s=="failed" for _,s,p in rows),sum(s in ("unknown","sending") for _,s,p in rows),
             sum(s=="skipped" for _,s,p in rows),sum(p=="failed" for _,s,p in rows),
             sum(p in ("unknown","pinning") for _,s,p in rows),sum(p=="no_permission" for _,s,p in rows),
             sum(s=="pending" or (s=="sent" and p=="pending") for _,s,p in rows))

async def publish(bot, db):
    if not _active():
        return
    try:
        await _publish(bot,db)
    except Exception as exc:
        LOG.error("Exam congratulations notice run=%s stopped error_type=%s",RUN_KEY,type(exc).__name__)

async def _publish(bot, db):
    if not _active():
        return
    data=ASSET.read_bytes()
    if hashlib.sha256(data).hexdigest()!=ASSET_SHA256:
        LOG.error("Exam congratulations notice run=%s asset_mismatch",RUN_KEY)
        return
    me=await bot.get_me()
    if (me.username or "").lower()!="khaled211_bot":
        LOG.error("Exam congratulations notice run=%s identity_mismatch",RUN_KEY)
        return
    # This approval is internal groups only. Snapshot the intersection of active internal and watched groups.
    candidates={int(cid):int(ext) for cid,ext in db.execute("""
        SELECT e.chat_id,e.is_external FROM external_group_control e
        JOIN watched_groups w ON w.chat_id=e.chat_id
        WHERE e.is_external=0 AND e.is_member=1 AND e.enabled=1
        """).fetchall() if int(cid)<0}
    with _transaction(db):
        db.execute("CREATE TABLE IF NOT EXISTS bot_ad_manual_runs(ad_date TEXT PRIMARY KEY, claimed_at TEXT NOT NULL)")
        db.execute("""CREATE TABLE IF NOT EXISTS exam_congrats_notice_receipts(
            run_key TEXT NOT NULL,chat_id INTEGER NOT NULL,is_external INTEGER NOT NULL CHECK(is_external=0),
            send_status TEXT NOT NULL,pin_status TEXT NOT NULL,message_id INTEGER,
            PRIMARY KEY(run_key,chat_id)) WITHOUT ROWID""")
        claim=db.execute("INSERT OR IGNORE INTO bot_ad_manual_runs VALUES(?,?)",(RUN_KEY,_utc().isoformat()))
        if claim.rowcount==1:
            db.executemany("INSERT INTO exam_congrats_notice_receipts VALUES(?,?,?,'pending','not_sent',NULL)",
                           [(RUN_KEY,cid,ext) for cid,ext in candidates.items()])
        # A previously interrupted API request may have succeeded; never send it again.
        db.execute("UPDATE exam_congrats_notice_receipts SET send_status='unknown' WHERE run_key=? AND send_status='sending'", (RUN_KEY,))
        # pin is idempotent for exact message id; use no repeat after ambiguous transport.
        db.execute("UPDATE exam_congrats_notice_receipts SET pin_status='unknown' WHERE run_key=? AND pin_status='pinning'", (RUN_KEY,))
    rows=db.execute("SELECT chat_id,send_status,pin_status,message_id FROM exam_congrats_notice_receipts WHERE run_key=? AND is_external=0 ORDER BY chat_id",(RUN_KEY,)).fetchall()
    for cid,send,pin,mid in rows:
        if not _active():
            break
        if send not in ("pending","sent") or (send=="sent" and pin!="pending"):
            continue
        # Revalidate current membership/enablement and permissions before action.
        member=None
        if cid in candidates and db.execute("""SELECT 1 FROM external_group_control e JOIN watched_groups w ON w.chat_id=e.chat_id WHERE e.chat_id=? AND e.is_external=0 AND e.enabled=1 AND e.is_member=1""", (cid,)).fetchone():
            try:
                chat=await _call(bot.get_chat,chat_id=cid)
                if chat.type in ("group","supergroup"):
                    m=await _call(bot.get_chat_member,chat_id=cid,user_id=me.id)
                    if m.status in ("administrator","creator"):
                        member=m
            except Exception:
                pass
        if member is None:
            with _transaction(db):
                if send=="pending":
                    db.execute("UPDATE exam_congrats_notice_receipts SET send_status='skipped' WHERE run_key=? AND chat_id=? AND send_status='pending'",(RUN_KEY,cid))
                else:
                    db.execute("UPDATE exam_congrats_notice_receipts SET pin_status='no_permission' WHERE run_key=? AND chat_id=? AND pin_status='pending'",(RUN_KEY,cid))
            continue
        if send=="pending":
            with _transaction(db):
                if not db.execute("""SELECT 1 FROM external_group_control e JOIN watched_groups w ON w.chat_id=e.chat_id WHERE e.chat_id=? AND e.is_external=0 AND e.enabled=1 AND e.is_member=1""", (cid,)).fetchone():
                    db.execute("UPDATE exam_congrats_notice_receipts SET send_status='skipped' WHERE run_key=? AND chat_id=?", (RUN_KEY,cid))
                    continue
                claimed=db.execute("UPDATE exam_congrats_notice_receipts SET send_status='sending' WHERE run_key=? AND chat_id=? AND send_status='pending'",(RUN_KEY,cid)).rowcount
            if claimed!=1:
                continue
            try:
                result=await _call(bot.send_photo,chat_id=cid,photo=InputFile(data,filename="exam-congrats-approved.jpg"))
                mid=int(result.message_id)
                send="sent" if mid>0 else "unknown"
            except (BadRequest,Forbidden,RetryAfter):
                send,mid="failed",None
            except Exception:
                send,mid="unknown",None
            pin="pending" if send=="sent" else "not_sent"
            with _transaction(db):
                db.execute("UPDATE exam_congrats_notice_receipts SET send_status=?,pin_status=?,message_id=? WHERE run_key=? AND chat_id=?",(send,pin,mid,RUN_KEY,cid))
        if send=="sent" and pin=="pending" and mid and _active():
            if not db.execute("""SELECT 1 FROM external_group_control e JOIN watched_groups w ON w.chat_id=e.chat_id WHERE e.chat_id=? AND e.is_external=0 AND e.enabled=1 AND e.is_member=1""", (cid,)).fetchone():
                with _transaction(db):
                    db.execute("UPDATE exam_congrats_notice_receipts SET pin_status='no_permission' WHERE run_key=? AND chat_id=?", (RUN_KEY,cid))
                continue
            if member.status!="creator" and not getattr(member,"can_pin_messages",False):
                with _transaction(db):
                    db.execute("UPDATE exam_congrats_notice_receipts SET pin_status='no_permission' WHERE run_key=? AND chat_id=? AND pin_status='pending'",(RUN_KEY,cid))
            else:
                with _transaction(db):
                    claimed=db.execute("UPDATE exam_congrats_notice_receipts SET pin_status='pinning' WHERE run_key=? AND chat_id=? AND pin_status='pending'",(RUN_KEY,cid)).rowcount
                if claimed!=1:
                    continue
                try:
                    ok=await _call(bot.pin_chat_message,chat_id=cid,message_id=mid,disable_notification=True)
                    status="pinned" if ok is True else "unknown"
                except (BadRequest,Forbidden,RetryAfter):
                    status="failed"
                except Exception:
                    status="unknown"
                with _transaction(db):
                    db.execute("UPDATE exam_congrats_notice_receipts SET pin_status=? WHERE run_key=? AND chat_id=?",(status,RUN_KEY,cid))
        await asyncio.sleep(.7)
    _report(db)
