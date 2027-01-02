"""One-time internal-only staff hierarchy announcement, approved 2027-01-02."""
from datetime import datetime, timezone
import asyncio
import logging
import os
from telegram.error import BadRequest, Forbidden, RetryAfter

LOG=logging.getLogger("groupbot.staff_hierarchy")
RUN="staff-hierarchy-internal-20270102T111349Z"
START=datetime(2027,1,2,11,13,49,tzinfo=timezone.utc)
END=datetime(2027,1,2,12,30,tzinfo=timezone.utc)

def now():return datetime.now(timezone.utc)

def active():return START<=now()<END

def eligible(db,cid):
    return bool(db.execute("""SELECT 1 FROM external_group_control e
        JOIN watched_groups w ON w.chat_id=e.chat_id
        WHERE e.chat_id=? AND e.is_external=0 AND e.enabled=1 AND e.is_member=1""",(cid,)).fetchone())

async def call(fn,**kwargs):
    for attempt in range(3):
        try:return await fn(**kwargs)
        except RetryAfter as exc:
            delay=exc.retry_after
            if hasattr(delay,"total_seconds"):delay=delay.total_seconds()
            if attempt==2 or delay>60 or now().timestamp()+float(delay)+1>=END.timestamp():raise
            await asyncio.sleep(float(delay)+1)

async def publish(bot,db):
    if not active():return
    try:
        await _publish(bot,db)
        await edit_heading(bot,db)
    except Exception as exc:LOG.error("Staff hierarchy stopped error=%s",type(exc).__name__)

async def _publish(bot,db):
    if not active():return
    body=os.environ.get("DURR_INTERNAL_STAFF_HIERARCHY_BODY","").strip()
    if not body or len(body)>4096:
        LOG.warning("Staff hierarchy announcement unavailable");return
    me=await bot.get_me()
    if (me.username or "").lower()!="khaled211_bot":return
    # Snapshot only active internal group destinations. The body (names) stays
    # private to the hosting service and the owner's authorized audience.
    candidates=[int(r[0]) for r in db.execute("""SELECT e.chat_id FROM external_group_control e
        JOIN watched_groups w ON w.chat_id=e.chat_id
        WHERE e.is_external=0 AND e.is_member=1 AND e.enabled=1 AND e.chat_id<0 ORDER BY e.chat_id""").fetchall()]
    db.execute("CREATE TABLE IF NOT EXISTS staff_hierarchy_runs(run TEXT PRIMARY KEY,created_at TEXT NOT NULL)")
    db.execute("""CREATE TABLE IF NOT EXISTS staff_hierarchy_receipts(
        run TEXT NOT NULL,chat_id INTEGER NOT NULL,status TEXT NOT NULL,message_id INTEGER,
        PRIMARY KEY(run,chat_id)) WITHOUT ROWID""")
    try:
        claimed=db.execute("INSERT OR IGNORE INTO staff_hierarchy_runs VALUES(?,?)",(RUN,now().isoformat())).rowcount
        if claimed==1:
            db.executemany("INSERT INTO staff_hierarchy_receipts VALUES(?,?,'pending',NULL)",[(RUN,cid) for cid in candidates])
        # Restart while sending is uncertain; never resend that destination.
        db.execute("UPDATE staff_hierarchy_receipts SET status='unknown' WHERE run=? AND status='sending'",(RUN,))
        db.commit()
    except BaseException:db.rollback();raise
    pending=[r[0] for r in db.execute("SELECT chat_id FROM staff_hierarchy_receipts WHERE run=? AND status='pending' ORDER BY chat_id",(RUN,))]
    for cid in pending:
        if not active():break
        allowed=False
        if eligible(db,cid):
            try:
                member=await call(bot.get_chat_member,chat_id=cid,user_id=me.id)
                allowed=member.status in ("administrator","creator")
            except Exception:pass
        if not allowed or not eligible(db,cid):
            db.execute("UPDATE staff_hierarchy_receipts SET status='skipped' WHERE run=? AND chat_id=? AND status='pending'",(RUN,cid));db.commit();continue
        if not active():break
        changed=db.execute("UPDATE staff_hierarchy_receipts SET status='sending' WHERE run=? AND chat_id=? AND status='pending'",(RUN,cid)).rowcount
        db.commit()
        if changed!=1:continue
        status="unknown";mid=None
        try:
            result=await call(bot.send_message,chat_id=cid,text=body,parse_mode="HTML",disable_web_page_preview=True)
            mid=getattr(result,"message_id",None)
            if mid:status="sent"
        except (BadRequest,Forbidden,RetryAfter):status="failed"
        except Exception:pass
        db.execute("UPDATE staff_hierarchy_receipts SET status=?,message_id=? WHERE run=? AND chat_id=?",(status,mid,RUN,cid));db.commit()
        await asyncio.sleep(.65)
    counts=dict(db.execute("SELECT status,COUNT(*) FROM staff_hierarchy_receipts WHERE run=? GROUP BY status",(RUN,)))
    LOG.info("Staff hierarchy complete intended=%s internal_sent=%s external_sent=0 failed=%s unknown=%s skipped=%s pending=%s pinned=0",
             sum(counts.values()),counts.get("sent",0),counts.get("failed",0),counts.get("unknown",0)+counts.get("sending",0),counts.get("skipped",0),counts.get("pending",0))


EDIT_RUN="staff-hierarchy-heading-20270102T111729Z"

async def edit_heading(bot,db):
    if not active():return
    body=os.environ.get("DURR_INTERNAL_STAFF_HIERARCHY_BODY","").strip()
    if not body or "<b>المشرف العام</b>" not in body or len(body)>4096:return
    me=await bot.get_me()
    if (me.username or "").lower()!="khaled211_bot":return
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='staff_hierarchy_receipts'").fetchone():return
    db.execute("""CREATE TABLE IF NOT EXISTS staff_hierarchy_edit_receipts(
        run TEXT NOT NULL,chat_id INTEGER NOT NULL,status TEXT NOT NULL,
        PRIMARY KEY(run,chat_id)) WITHOUT ROWID""")
    # Only update existing confirmed messages; never post a duplicate.
    rows=db.execute("SELECT chat_id,message_id FROM staff_hierarchy_receipts WHERE run=? AND status='sent' AND message_id IS NOT NULL ORDER BY chat_id",(RUN,)).fetchall()
    db.executemany("INSERT OR IGNORE INTO staff_hierarchy_edit_receipts VALUES(?,?,'pending')",[(EDIT_RUN,cid) for cid,mid in rows])
    db.execute("UPDATE staff_hierarchy_edit_receipts SET status='unknown' WHERE run=? AND status='editing'",(EDIT_RUN,));db.commit()
    for cid,mid in rows:
        if not active():break
        if not db.execute("SELECT 1 FROM staff_hierarchy_edit_receipts WHERE run=? AND chat_id=? AND status='pending'",(EDIT_RUN,cid)).fetchone():continue
        allowed=False
        if eligible(db,cid):
            try:allowed=(await call(bot.get_chat_member,chat_id=cid,user_id=me.id)).status in ("administrator","creator")
            except Exception:pass
        if not allowed or not eligible(db,cid):
            db.execute("UPDATE staff_hierarchy_edit_receipts SET status='skipped' WHERE run=? AND chat_id=?",(EDIT_RUN,cid));db.commit();continue
        if db.execute("UPDATE staff_hierarchy_edit_receipts SET status='editing' WHERE run=? AND chat_id=? AND status='pending'",(EDIT_RUN,cid)).rowcount!=1:continue
        db.commit();status="unknown"
        try:
            result=await call(bot.edit_message_text,chat_id=cid,message_id=mid,text=body,parse_mode="HTML",disable_web_page_preview=True)
            if result is True or getattr(result,"message_id",None):status="edited"
        except BadRequest as exc:
            status="edited" if "message is not modified" in str(exc).lower() else "failed"
        except (Forbidden,RetryAfter):status="failed"
        except Exception:pass
        db.execute("UPDATE staff_hierarchy_edit_receipts SET status=? WHERE run=? AND chat_id=?",(status,EDIT_RUN,cid));db.commit()
        await asyncio.sleep(.65)
    counts=dict(db.execute("SELECT status,COUNT(*) FROM staff_hierarchy_edit_receipts WHERE run=? GROUP BY status",(EDIT_RUN,)))
    LOG.info("Staff hierarchy heading edit complete intended=%s edited=%s external=0 failed=%s unknown=%s skipped=%s pending=%s",
             sum(counts.values()),counts.get("edited",0),counts.get("failed",0),counts.get("unknown",0)+counts.get("editing",0),counts.get("skipped",0),counts.get("pending",0))
