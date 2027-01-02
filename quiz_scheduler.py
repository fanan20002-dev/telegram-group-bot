"""Durable, owner-approved native Telegram quiz batches.

Only active internal groups with the actual owner as creator are eligible.
Network ambiguity stops a batch instead of automatically duplicating a poll.
"""
import asyncio
import base64
import io
import zipfile
from contextlib import contextmanager, closing
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import inspect
import html
import unicodedata
import hashlib
from urllib.parse import urlparse
import json
import logging
import math
import os
import tempfile
from pathlib import Path
import re
import sqlite3
import time
import uuid

log = logging.getLogger("groupbot.scheduled_quiz")
PRESET = Path(__file__).with_name("quiz_general_30.json")
ACTIVE = ("active", "attention", "waiting")
RESULT_LIMIT = 10
MAX_QUESTIONS = 100
MAX_DAYS = 7
MAX_LATE = 300
SCHEMA = """
CREATE TABLE IF NOT EXISTS scheduled_quiz_jobs(
 id TEXT PRIMARY KEY, request_id TEXT NOT NULL UNIQUE, owner_id INTEGER NOT NULL,
 chat_id INTEGER NOT NULL, title TEXT NOT NULL, questions TEXT NOT NULL,
 interval_sec INTEGER NOT NULL, days INTEGER NOT NULL, start_at INTEGER NOT NULL,
 status TEXT NOT NULL, created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS scheduled_quiz_items(
 job_id TEXT NOT NULL, occurrence INTEGER NOT NULL, position INTEGER NOT NULL,
 due_at INTEGER NOT NULL, status TEXT NOT NULL, poll_id TEXT UNIQUE,
 message_id INTEGER, total_votes INTEGER NOT NULL DEFAULT 0,
 correct_votes INTEGER NOT NULL DEFAULT 0, is_closed INTEGER NOT NULL DEFAULT 0,
 sent_at INTEGER, error TEXT NOT NULL DEFAULT '',
 PRIMARY KEY(job_id,occurrence,position)
);
CREATE TABLE IF NOT EXISTS scheduled_quiz_oneoffs(key TEXT PRIMARY KEY,status TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS scheduled_quiz_scope(singleton INTEGER PRIMARY KEY CHECK(singleton=1),chat_id INTEGER);
CREATE TABLE IF NOT EXISTS scheduled_quiz_announcements(job_id TEXT PRIMARY KEY,caption TEXT NOT NULL,photo TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS scheduled_quiz_chains(
 parent_id TEXT PRIMARY KEY,child_id TEXT NOT NULL UNIQUE,gap_sec INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS scheduled_quiz_item_media(
 job_id TEXT NOT NULL, occurrence INTEGER NOT NULL, position INTEGER NOT NULL,
 message_id INTEGER NOT NULL, PRIMARY KEY(job_id,occurrence,position)
);
CREATE TABLE IF NOT EXISTS scheduled_quiz_credits(job_id TEXT PRIMARY KEY,body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS scheduled_quiz_votes(
 job_id TEXT NOT NULL, occurrence INTEGER NOT NULL, position INTEGER NOT NULL,
 user_id INTEGER NOT NULL, name TEXT NOT NULL, correct INTEGER NOT NULL,
 elapsed_ms INTEGER NOT NULL, PRIMARY KEY(job_id,occurrence,position,user_id)
);
CREATE INDEX IF NOT EXISTS scheduled_quiz_due ON scheduled_quiz_items(status,due_at);
CREATE INDEX IF NOT EXISTS scheduled_quiz_chat ON scheduled_quiz_jobs(chat_id,status);
"""
def install(db):
    db.executescript(SCHEMA)
    db.commit()

@contextmanager
def connection(path, write=False):
    uri=Path(path).resolve().as_uri()+"?mode="+("rw" if write else "ro")
    with closing(sqlite3.connect(uri,uri=True,timeout=2)) as db:
        db.row_factory=sqlite3.Row
        if write: db.execute("BEGIN IMMEDIATE")
        try:
            yield db
            if write:db.commit()
        except BaseException:
            if write:db.rollback()
            raise

def validate_questions(raw):
    if not isinstance(raw,list) or not 1<=len(raw)<=MAX_QUESTIONS:
        raise ValueError("أدخل من سؤال واحد إلى ١٠٠ سؤال.")
    result=[]; seen=set()
    for i,q in enumerate(raw,1):
        if not isinstance(q,dict) or set(q)!={"question","options","correct"}:
            raise ValueError(f"تنسيق السؤال {i} غير صحيح.")
        prompt,opts,correct=q["question"],q["options"],q["correct"]
        if not isinstance(prompt,str) or not 1<=len(prompt.strip())<=270 or not isinstance(opts,list) or not 2<=len(opts)<=10 or type(correct) is not int or not 0<=correct<len(opts):
            raise ValueError(f"راجع نص السؤال {i} وخياراته والإجابة الصحيحة.")
        if any(not isinstance(o,str) or not 1<=len(o.strip())<=100 for o in opts):
            raise ValueError(f"خيارات السؤال {i} يجب ألا تتجاوز ١٠٠ حرف.")
        clean=[o.strip() for o in opts]
        if len(set(o.casefold() for o in clean))!=len(clean):
            raise ValueError(f"السؤال {i} يحتوي خيارات مكررة.")
        prompt=prompt.strip()
        if prompt.casefold() in seen:raise ValueError(f"السؤال {i} مكرر.")
        seen.add(prompt.casefold())
        result.append({"question":prompt,"options":clean,"correct":correct})
    return result

def announcement_text(title,count,interval):
    return (f"🏆 مسابقة {title} 🏆\n\n"
            f"📝 عدد الأسئلة: {count} سؤالًا\n"
            f"⏱️ مدة كل سؤال: {interval} ثانية\n"
            "🎯 اختر الإجابة الصحيحة قبل انتهاء العداد.\n"
            "تظهر الإجابة الصحيحة بعد اختيارك.\n"
            "الأصوات غير مجهولة، وستُعلن أسماء أوائل ١٠ مشاركين حسب الصواب ثم سرعة الإجابة.\n\n"
            f"🚀 نبدأ بعد {interval} ثانية… بالتوفيق للجميع!")

def preset(): return validate_questions(json.loads(PRESET.read_text(encoding="utf-8")))

def allowed_group(db, chat):
    return db.execute("""SELECT w.title FROM watched_groups w JOIN external_group_control e ON e.chat_id=w.chat_id
                         WHERE w.chat_id=? AND e.is_external=0 AND e.enabled=1 AND e.is_member=1""",(chat,)).fetchone()

def scope_allowed(db,chat):
    row=db.execute("SELECT chat_id FROM scheduled_quiz_scope WHERE singleton=1").fetchone()
    return row is None or (row[0] is not None and int(row[0])==int(chat))

def enable_forum_scope(db):
    # This release is explicitly requested to limit scheduled contests to one forum.
    # Fail closed until its identity and creator are verified, preserve prior records.
    db.execute("INSERT OR IGNORE INTO scheduled_quiz_scope(singleton,chat_id) VALUES(1,NULL)")
    db.commit()

def catalog(path,owner):
    with connection(path) as db:
        groups=[{"id":str(r[0]),"title":r[1]} for r in db.execute("""SELECT w.chat_id,COALESCE(NULLIF(w.title,''),'قروب داخلي')
                 FROM watched_groups w JOIN external_group_control e ON e.chat_id=w.chat_id
                 WHERE e.is_external=0 AND e.enabled=1 AND e.is_member=1 ORDER BY w.title LIMIT 500""")]
        groups=[g for g in groups if scope_allowed(db,int(g["id"]))]
        jobs=[]
        for row in db.execute("""SELECT j.id,j.title,j.chat_id,j.interval_sec,j.days,j.start_at,j.status,w.title group_title
          FROM scheduled_quiz_jobs j LEFT JOIN watched_groups w ON w.chat_id=j.chat_id
          WHERE j.owner_id=? AND EXISTS(SELECT 1 FROM external_group_control e WHERE e.chat_id=j.chat_id AND e.is_external=0)
          ORDER BY j.created_at DESC LIMIT 30""",(owner,)):
            job=dict(row);job["chat_id"]=str(job["chat_id"])
            job["counts"]={r[0]:r[1] for r in db.execute("SELECT status,COUNT(*) FROM scheduled_quiz_items WHERE job_id=? GROUP BY status",(job["id"],))}
            job["next_at"]=None if job["status"]=="waiting" else db.execute("SELECT MIN(due_at) FROM scheduled_quiz_items WHERE job_id=? AND status='queued'",(job["id"],)).fetchone()[0]
            jobs.append(job)
        return {"groups":groups,"jobs":jobs,"preset":preset()}

def announcement_asset_path(path,photo):
    if photo!="forum_midnight_announcement.jpg":raise ValueError("صورة غير معتمدة.")
    return Path(path).resolve().parent/".quiz-assets"/photo

def materialize_forum_announcement(path):
    from cryptography.fernet import Fernet
    key=os.environ.get("DURR_FORUM_ANNOUNCEMENT_KEY","").strip()
    caption=os.environ.get("DURR_FORUM_ANNOUNCEMENT_CAPTION","").strip()
    if not key or not caption or len(caption)>900:raise ValueError("الإعلان غير متاح.")
    encrypted=(PRESET.parent/"forum_midnight_announcement.enc").read_bytes()
    raw=Fernet(key.encode("ascii")).decrypt(encrypted)
    if not raw.startswith(b"\xff\xd8") or not raw.endswith(b"\xff\xd9") or len(raw)>2_000_000:
        raise ValueError("صورة غير صالحة.")
    dest=announcement_asset_path(path,"forum_midnight_announcement.jpg")
    dest.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    if not dest.is_file() or hashlib.sha256(dest.read_bytes()).digest()!=hashlib.sha256(raw).digest():
        with tempfile.NamedTemporaryFile(dir=dest.parent,delete=False) as stream:
            stream.write(raw);temp=stream.name
        try:os.replace(temp,dest)
        finally:
            if os.path.exists(temp):os.unlink(temp)
    return caption,"forum_midnight_announcement.jpg"

def create(path,owner,body,now=None,approved_announcement=None,announcement_at=None,tag_at=None):
    now=int(time.time() if now is None else now)
    request_id=body.get("request_id")
    if not isinstance(request_id,str) or not re.fullmatch(r"[a-f0-9-]{36}",request_id):raise ValueError("معرّف الطلب غير صالح.")
    raw=body.get("chat")
    if not isinstance(raw,str) or not re.fullmatch(r"-[0-9]{1,18}",raw):raise ValueError("اختر قروبًا داخليًا.")
    chat=int(raw)
    title=body.get("title")
    if not isinstance(title,str) or not 1<=len(title.strip())<=100:raise ValueError("اكتب عنوان الاختبار.")
    questions=validate_questions(body.get("questions"))
    interval=body.get("interval");days=body.get("days");start=body.get("start_at")
    if type(interval) is not int or not 15<=interval<=600 or type(days) is not int or not 1<=days<=MAX_DAYS:
        raise ValueError("الفاصل ١٥–٦٠٠ ثانية، وعدد الأيام ١–٧.")
    if start is not None and (type(start) is not int or not now-10<=start<=now+90*86400):
        raise ValueError("حدد وقتًا صالحًا خلال ٩٠ يومًا.")
    announcement=body.get("announcement",True)
    if type(announcement) is not bool:raise ValueError("خيار الإعلان غير صحيح.")
    start=max(now+5,start or 0)
    if announcement_at is not None:
        if approved_announcement is None or not announcement or days!=1 or type(announcement_at) is not int or not now+5<=announcement_at<=start-interval:
            raise ValueError("وقت الإعلان يجب أن يسبق المسابقة.")
    if tag_at is not None and (announcement_at is None or type(tag_at) is not int or not announcement_at<tag_at<=start-15):
        raise ValueError("موعد التاق غير صالح.")
    def due(day,position):
        if position==-2:return tag_at
        if announcement_at is not None:
            return announcement_at if position==-1 else start+position*interval+(5 if position==len(questions) else 0)
        return start+day*86400+(0 if position==-1 else (position+int(announcement))*interval+(5 if position==len(questions) else 0))
    with connection(path,True) as db:
        prev=db.execute("SELECT id,owner_id FROM scheduled_quiz_jobs WHERE request_id=?",(request_id,)).fetchone()
        if prev:
            if prev["owner_id"]!=owner:raise PermissionError
            return {"ok":True,"id":prev["id"],"already":True}
        if not owner or not allowed_group(db,chat) or not scope_allowed(db,chat):raise PermissionError
        if db.execute("SELECT 1 FROM scheduled_quiz_jobs WHERE chat_id=? AND status IN ('active','attention','waiting')",(chat,)).fetchone():
            raise ValueError("لهذا القروب جدولة قائمة؛ أوقفها أولًا.")
        if db.execute("SELECT COUNT(*) FROM scheduled_quiz_jobs WHERE status IN ('active','attention','waiting')").fetchone()[0]>=8:
            raise ValueError("يوجد ٨ اختبارات مجدولة بالفعل.")
        ident=str(uuid.uuid4())
        db.execute("INSERT INTO scheduled_quiz_jobs VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                   (ident,request_id,owner,chat,title.strip(),json.dumps(questions,ensure_ascii=False),interval,days,start,"active",now))
        if approved_announcement is not None:
            caption,photo=approved_announcement
            if not announcement or photo!="forum_midnight_announcement.jpg" or not isinstance(caption,str) or len(caption)>900 or not announcement_asset_path(path,photo).is_file():
                raise ValueError("الإعلان المعتمد غير متاح.")
            db.execute("INSERT INTO scheduled_quiz_announcements VALUES(?,?,?)",(ident,caption,photo))
        db.executemany("INSERT INTO scheduled_quiz_items(job_id,occurrence,position,due_at,status) VALUES(?,?,?,?,'queued')",
                       ((ident,d,k,due(d,k)) for d in range(days) for k in range(-2 if tag_at is not None else (-1 if announcement else 0),len(questions)+1)))
        return {"ok":True,"id":ident}

def detail(path,owner,ident):
    if not isinstance(ident,str) or len(ident)!=36:raise ValueError("معرّف الاختبار غير صالح.")
    with connection(path) as db:
        job=db.execute("SELECT * FROM scheduled_quiz_jobs WHERE id=? AND owner_id=?",(ident,owner)).fetchone()
        if not job or not db.execute("SELECT 1 FROM external_group_control WHERE chat_id=? AND is_external=0",(job["chat_id"],)).fetchone():raise PermissionError
        qs=json.loads(job["questions"])
        items=[]
        for r in db.execute("""SELECT occurrence,position,status,due_at,total_votes,correct_votes,is_closed,error
                 FROM scheduled_quiz_items WHERE job_id=? ORDER BY due_at,occurrence,position""",(ident,)):
            item=dict(r);item["question"]="تنبيه الساعة ١:٣٠ ظهرًا" if r["position"]==-3 else ("استدعاء الأعضاء" if r["position"]==-2 else ("إعلان المسابقة" if r["position"]==-1 else ("النتائج" if r["position"]==len(qs) else qs[r["position"]]["question"])));items.append(item)
        return {"title":job["title"],"status":job["status"],"items":items,"leaders":[{"day":n+1,"top":leaders(db,ident,n)} for n in range(job["days"])]}

def cancel(path,owner,ident):
    if not isinstance(ident,str) or len(ident)!=36:raise ValueError("معرّف الاختبار غير صالح.")
    with connection(path,True) as db:
        row=db.execute("SELECT owner_id,status,chat_id FROM scheduled_quiz_jobs WHERE id=?",(ident,)).fetchone()
        if not row or row["owner_id"]!=owner or not db.execute("SELECT 1 FROM external_group_control WHERE chat_id=? AND is_external=0",(row["chat_id"],)).fetchone():raise PermissionError
        if row["status"] in ACTIVE:
            db.execute("UPDATE scheduled_quiz_jobs SET status='cancelled' WHERE id=?",(ident,))
            db.execute("UPDATE scheduled_quiz_items SET status='cancelled' WHERE job_id=? AND status='queued'",(ident,))
            child=db.execute("SELECT child_id FROM scheduled_quiz_chains WHERE parent_id=?",(ident,)).fetchone()
            if child:
                db.execute("UPDATE scheduled_quiz_jobs SET status='cancelled' WHERE id=? AND status='waiting'",(child[0],))
                if db.execute("SELECT status FROM scheduled_quiz_jobs WHERE id=?",(child[0],)).fetchone()[0]=="cancelled":
                    db.execute("UPDATE scheduled_quiz_items SET status='cancelled' WHERE job_id=? AND status='queued'",(child[0],))
        return {"ok":True}

def recover(path):
    # A prior process may have sent a poll just before interruption. No retry.
    with connection(path,True) as db:
        db.execute("UPDATE scheduled_quiz_items SET status='partial',error='لم يتأكد التنبيه المبكر قبل توقف الخدمة' WHERE status='sending' AND position=-3")
        db.execute("""UPDATE scheduled_quiz_jobs SET status='attention' WHERE status='active' AND id IN
            (SELECT job_id FROM scheduled_quiz_items WHERE status='sending')""")
        db.execute("UPDATE scheduled_quiz_items SET status='uncertain',error='لم يتأكد الإرسال قبل توقف الخدمة' WHERE status='sending'")

def claim(path,owner,now):
    with connection(path) as db:
        if not db.execute("""SELECT 1 FROM scheduled_quiz_items i JOIN scheduled_quiz_jobs j ON j.id=i.job_id
            WHERE i.status='queued' AND j.status='active' AND i.due_at<=? LIMIT 1""",(now,)).fetchone():return None
    with connection(path,True) as db:
        row=db.execute("""SELECT i.*,j.owner_id,j.chat_id,j.title,j.questions,j.interval_sec,j.start_at job_start_at,j.status job_status,a.caption custom_caption,a.photo custom_photo
            FROM scheduled_quiz_items i JOIN scheduled_quiz_jobs j ON j.id=i.job_id LEFT JOIN scheduled_quiz_announcements a ON a.job_id=j.id
            WHERE i.status='queued' AND j.status='active' AND i.due_at<=?
            ORDER BY i.due_at,i.job_id,i.occurrence,i.position LIMIT 1""",(now,)).fetchone()
        if not row:return None
        key=(row["job_id"],row["occurrence"],row["position"])
        if row["position"]==-3 and now-row["due_at"]>MAX_LATE:
            db.execute("UPDATE scheduled_quiz_items SET status='partial',error='فات وقت التنبيه المبكر' WHERE job_id=? AND occurrence=? AND position=?",key)
            log.warning("Scheduled quiz afternoon reminder skipped: batch=%s",row["job_id"])
            return None
        if row["owner_id"]!=owner or not allowed_group(db,row["chat_id"]) or not scope_allowed(db,row["chat_id"]):
            db.execute("UPDATE scheduled_quiz_jobs SET status='attention' WHERE id=?",(row["job_id"],))
            db.execute("UPDATE scheduled_quiz_items SET status='failed',error='القروب غير مخول حاليًا' WHERE job_id=? AND occurrence=? AND position=?",key)
            log.warning("Scheduled quiz stopped: batch=%s position=%s eligibility_or_late",row["job_id"],row["position"])
            return None
        if row["position"]==-2 and now-row["due_at"]>45:
            db.execute("UPDATE scheduled_quiz_items SET status='partial',error='فات توقيت التاق' WHERE job_id=? AND occurrence=? AND position=?",key)
            log.warning("Scheduled quiz forum tag skipped: batch=%s",row["job_id"])
            return None
        if now-row["due_at"]>MAX_LATE:
            db.execute("UPDATE scheduled_quiz_jobs SET status='attention' WHERE id=?",(row["job_id"],))
            db.execute("UPDATE scheduled_quiz_items SET status='failed',error='فات وقت النشر؛ أوقفت الدفعة لتجنب التزاحم' WHERE job_id=? AND occurrence=? AND position=?",key)
            log.warning("Scheduled quiz stopped: batch=%s position=%s eligibility_or_late",row["job_id"],row["position"])
            return None
        db.execute("UPDATE scheduled_quiz_items SET status='sending' WHERE job_id=? AND occurrence=? AND position=?",key)
        return dict(row)

def still_active(path,item,owner):
    with connection(path) as db:
        r=db.execute("SELECT status,owner_id FROM scheduled_quiz_jobs WHERE id=?",(item["job_id"],)).fetchone()
        return bool(r and r[0]=="active" and r[1]==owner and allowed_group(db,item["chat_id"]) and scope_allowed(db,item["chat_id"]))

def shift_pending_timeline(db,job_id,occurrence,delta):
    """Shift one occurrence, preserving later daily start times unless they overlap."""
    if delta<=0:return
    groups=db.execute("""SELECT occurrence,MIN(due_at) first_due,MAX(due_at) last_due
        FROM scheduled_quiz_items WHERE job_id=? AND status='queued' AND occurrence>=?
        GROUP BY occurrence ORDER BY occurrence""",(job_id,occurrence)).fetchall()
    previous_end=None
    for group in groups:
        shift=delta if group["occurrence"]==occurrence else max(0,previous_end+5-group["first_due"])
        if shift:
            db.execute("""UPDATE scheduled_quiz_items SET due_at=due_at+?
                WHERE job_id=? AND occurrence=? AND status='queued'""",(shift,job_id,group["occurrence"]))
        previous_end=group["last_due"]+shift


def finish(path,item,status,now,error="",poll_id=None,message_id=None,retry=None):
    key=(item["job_id"],item["occurrence"],item["position"])
    with connection(path,True) as db:
        job=db.execute("SELECT status FROM scheduled_quiz_jobs WHERE id=?",(item["job_id"],)).fetchone()
        if not job:return
        if retry is not None:
            # RetryAfter means Telegram explicitly refused this request.
            if job[0]!="active":status="cancelled";retry=None
            else:
                retry_at=now+retry
                # Keep subsequent sends behind this explicitly refused request.
                # Shift only when its retry would overlap their original schedule.
                following=db.execute("""SELECT occurrence,position,due_at FROM scheduled_quiz_items
                    WHERE job_id=? AND status='queued' ORDER BY occurrence,due_at,position LIMIT 1""",(item["job_id"],)).fetchone()
                if following:
                    qcount=len(json.loads(item["questions"]))
                    gap=item["interval_sec"]+(5 if following["position"]==qcount else 0)
                    if item["position"]==qcount:gap=5
                    if item["position"] in (-3,-2):gap=1
                    delta=max(0,retry_at+gap-following["due_at"])
                    shift_pending_timeline(db,item["job_id"],following["occurrence"],delta)
                db.execute("UPDATE scheduled_quiz_items SET status='queued',due_at=?,error='' WHERE job_id=? AND occurrence=? AND position=? AND status='sending'",(retry_at,*key))
                return
        db.execute("""UPDATE scheduled_quiz_items SET status=?,error=?,poll_id=?,message_id=?,sent_at=?
          WHERE job_id=? AND occurrence=? AND position=? AND status='sending'""",
          (status,error,poll_id,message_id,now if status=="sent" else None,*key))
        if status in ("uncertain","failed"):
            log.warning("Scheduled quiz stopped: batch=%s status=%s position=%s",item["job_id"],status,item["position"])
        if status in ("uncertain","failed") and job[0]=="active":
            db.execute("UPDATE scheduled_quiz_jobs SET status='attention' WHERE id=?",(item["job_id"],))
        if status=="sent" and job[0]=="active":
            following=db.execute("""SELECT occurrence,position,due_at FROM scheduled_quiz_items WHERE job_id=? AND status='queued'
                ORDER BY occurrence,due_at,position LIMIT 1""",(item["job_id"],)).fetchone()
            if following:
                # Ensure actual sends are separated, even if an earlier request was delayed.
                qcount=len(json.loads(item["questions"]))
                # End-of-quiz ranking waits for the poll's closure and late update grace.
                delay=item["interval_sec"]+(5 if following["position"]==qcount else 0)
                # A result announcement need not delay the next day's planned start.
                if item["position"]==qcount:delay=5
                if item["position"] in (-3,-2):delay=0
                due=max(following["due_at"],now+delay)
                # Shift the queued timeline as a unit so delaying one question cannot
                # allow a later scheduled question to overtake it.
                delta=due-following["due_at"]
                shift_pending_timeline(db,item["job_id"],following["occurrence"],delta)
            else:
                db.execute("UPDATE scheduled_quiz_jobs SET status='complete' WHERE id=?",(item["job_id"],))
                activate_waiting_chain(db,item["job_id"],now)

def activate_waiting_chain(db,parent_id,now):
    row=db.execute("""SELECT c.child_id,c.gap_sec,j.chat_id,j.status,j.questions,j.interval_sec,p.chat_id parent_chat,p.status parent_status
                      FROM scheduled_quiz_chains c JOIN scheduled_quiz_jobs j ON j.id=c.child_id
                      JOIN scheduled_quiz_jobs p ON p.id=c.parent_id WHERE c.parent_id=?""",(parent_id,)).fetchone()
    if not row or row["status"]!="waiting" or row["parent_status"]!="complete":return
    if row["chat_id"]!=row["parent_chat"] or not allowed_group(db,row["chat_id"]) or not scope_allowed(db,row["chat_id"]):
        db.execute("UPDATE scheduled_quiz_jobs SET status='attention' WHERE id=?",(row["child_id"],))
        return
    start=now+row["gap_sec"];qcount=len(json.loads(row["questions"]));interval=row["interval_sec"]
    db.execute("UPDATE scheduled_quiz_jobs SET status='active',start_at=? WHERE id=? AND status='waiting'",(start,row["child_id"]))
    db.execute("""UPDATE scheduled_quiz_items SET due_at=CASE WHEN position=-1 THEN ? ELSE ?+position*?+CASE WHEN position=? THEN 5 ELSE 0 END END
                  WHERE job_id=? AND status='queued'""",(now,start,interval,qcount,row["child_id"]))
    log.info("Scheduled quiz continuation activated: parent=%s child=%s start_UTC=%s",parent_id,row["child_id"],datetime.fromtimestamp(start,timezone.utc).isoformat())

def leaders(db,job,occurrence,limit=None):
    return [dict(r) for r in db.execute("""SELECT name,SUM(correct) score,SUM(CASE WHEN correct=1 THEN elapsed_ms ELSE 0 END) speed
        FROM scheduled_quiz_votes WHERE job_id=? AND occurrence=?
        GROUP BY user_id ORDER BY score DESC,speed ASC,user_id ASC LIMIT ?""",(job,occurrence,RESULT_LIMIT if limit is None else limit))]

def store_vote(path,answer,received_ms=None):
    user=getattr(answer,"user",None);pid=getattr(answer,"poll_id",None)
    if not user or getattr(user,"is_bot",False) or not pid:return
    options=getattr(answer,"option_ids",())
    with connection(path) as db:
        row=db.execute("SELECT 1 FROM scheduled_quiz_items WHERE poll_id=? AND status='sent'",(pid,)).fetchone()
        if not row:return
    with connection(path,True) as db:
        row=db.execute("""SELECT i.job_id,i.occurrence,i.position,i.sent_at,j.questions,j.interval_sec
          FROM scheduled_quiz_items i JOIN scheduled_quiz_jobs j ON j.id=i.job_id
          WHERE i.poll_id=? AND i.status='sent' AND json_array_length(j.questions) > i.position
            AND EXISTS(SELECT 1 FROM scheduled_quiz_items r WHERE r.job_id=i.job_id AND r.occurrence=i.occurrence AND r.position=json_array_length(j.questions) AND r.status='queued')""",(pid,)).fetchone()
        if not row:return
        key=(row["job_id"],row["occurrence"],row["position"],int(user.id))
        if not options:
            db.execute("DELETE FROM scheduled_quiz_votes WHERE job_id=? AND occurrence=? AND position=? AND user_id=?",key);return
        q=json.loads(row["questions"])[row["position"]]
        if len(options)!=1 or not 0<=options[0]<len(q["options"]):return
        received_ms=int(time.time()*1000) if received_ms is None else received_ms
        elapsed=max(0,min(row["interval_sec"]*1000,received_ms-row["sent_at"]*1000))
        name=" ".join(str(getattr(user,"full_name","") or "مشارك").split())[:100]
        db.execute("""INSERT OR IGNORE INTO scheduled_quiz_votes VALUES(?,?,?,?,?,?,?)""",
                   (*key,name,int(options[0]==q["correct"]),elapsed))

def store_poll(path,poll):
    pid=getattr(poll,"id",None)
    if not pid:return
    with connection(path) as db:
        if not db.execute("SELECT 1 FROM scheduled_quiz_items WHERE poll_id=? AND status='sent'",(pid,)).fetchone():return
    with connection(path,True) as db:
        row=db.execute("""SELECT i.position,j.questions FROM scheduled_quiz_items i JOIN scheduled_quiz_jobs j ON j.id=i.job_id
          WHERE i.poll_id=? AND i.status='sent'""",(pid,)).fetchone()
        if not row:return
        key=json.loads(row["questions"])[row["position"]]["correct"]
        opts=poll.options
        if not 0<=key<len(opts):return
        # Aggregate only; no member identities or individual answers are retained.
        db.execute("UPDATE scheduled_quiz_items SET total_votes=?,correct_votes=?,is_closed=? WHERE poll_id=? AND is_closed=0",
                   (max(0,int(poll.total_voter_count)),max(0,int(opts[key].voter_count)),int(bool(poll.is_closed)),pid))

async def send_forum_tag(path,bot,item,owner):
    """One-minute reminder; cap group messages and never delay quiz start."""
    with connection(path) as conn:
        if not scope_allowed(conn,item["chat_id"]):return 0,0,0
        members=conn.execute("""SELECT user_id,display_name FROM member_activity WHERE chat_id=?
                           AND user_id>0 ORDER BY display_name COLLATE NOCASE,user_id""",(item["chat_id"],)).fetchall()
    seen=set();mentions=[]
    for uid,name in members:
        if uid in seen or uid in (777000,1087968824,136817688) or uid==getattr(bot,"id",None):continue
        seen.add(uid)
        label=html.escape(" ".join(str(name or "عضو").split())[:80])
        mentions.append(f'<a href="tg://user?id={uid}">{label}</a>')
    header="🚨 <b>تنبيه | ستبدأ مسابقة «تحدّي الأبطال» بعد دقيقة، استعدّوا!</b>\n"
    chunks=[];current=header;count=0
    for mention in mentions:
        addition=mention if current==header else " ، "+mention
        if len(current)+len(addition)>3500 and count:
            chunks.append((current,count));current=header;count=0;addition=mention
        current+=addition;count+=1
    if count or not chunks:chunks.append((current,count))
    sent=0;confirmed=0
    # Bound to 18 messages and 50 seconds from scheduled tag time; no retries.
    deadline=item["due_at"]+50
    for text,count in chunks[:18]:
        remaining=deadline-time.time()
        if remaining<=2 or not still_active(path,item,owner):break
        try:
            message=await asyncio.wait_for(bot.send_message(chat_id=item["chat_id"],text=text,parse_mode="HTML",disable_web_page_preview=True),timeout=min(8,remaining))
            if not getattr(message,"message_id",None):break
            sent+=count;confirmed+=1
        except Exception:
            break
        if confirmed<len(chunks):await asyncio.sleep(1.1)
    return sent,confirmed,len(mentions)

def riyadh_datetime(timestamp):
    local=datetime.fromtimestamp(timestamp,ZoneInfo("Asia/Riyadh"))
    day=("الاثنين","الثلاثاء","الأربعاء","الخميس","الجمعة","السبت","الأحد")[local.weekday()]
    clock=f"{(local.hour%12 or 12):02d}:{local.minute:02d} {'ص' if local.hour<12 else 'م'}"
    return f"{day} {local:%d/%m/%Y}م | الساعة {clock}"

def results_html(title,top,count,credits="",continuation=False,now=None):
    lines=[f"🏆 <b>النتائج النهائية | {html.escape(str(title))}</b> 🏆",f"🗓️ <b>{riyadh_datetime(time.time() if now is None else now)}</b>","━━━━━━━━━━━━━━"]
    medals=["🏆 <b>المركز الأول</b>","🥈 <b>المركز الثاني</b>","🥉 <b>المركز الثالث</b>"]
    for i,r in enumerate(top,1):
        name=html.escape(str(r["name"]));score=int(r["score"])
        if i<=3:lines.append(f"{medals[i-1]} | <b>{name} — {score}/{count}</b>")
        else:
            if i==4:lines.append("━━━━━━━━━━━━━━")
            lines.append(f"{str(i).translate(str.maketrans('0123456789','٠١٢٣٤٥٦٧٨٩'))}. {name} — {score}/{count}")
    if top:lines+=["━━━━━━━━━━━━━━","🎉 مبارك للأوائل، وشكرًا لجميع المشاركين!"]
    else:lines.append("لم تُسجّل أي إجابات للمسابقة.")
    # Attribution, deliberately after the answers to avoid giving away picture questions.
    if credits:lines+=["","مصادر الصور وتراخيصها:",html.escape(credits[:2400])]
    lines+=["","🛡️ <b>برعاية بوت درع القروبات | حماية وخدمات</b>","🤍 شكر خاص لقروبات الابتكار على منحي صلاحية تنظيم هذه المسابقة. سعدت بمشاركتكم."]
    if continuation:lines.append("🔔 <b>نلتقي بكم في تحدٍّ جديد بعد ١٠ دقائق.</b>")
    return "\n".join(lines)

def pair_image_path(path,image):
    if not isinstance(image,str) or not re.fullmatch(r"q(?:0[1-9]|1[0-3])\.jpg",image):raise ValueError("صورة غير معتمدة.")
    return Path(path).resolve().parent/".quiz-assets"/"second"/image

def validate_photo_questions(raw):
    if not isinstance(raw,list) or len(raw)!=30:raise ValueError("المسابقة الثانية تتطلب ٣٠ سؤالًا.")
    core=[];images=[]
    for v in raw:
        if not isinstance(v,dict) or not set(v).issubset({"question","options","correct","image","credit"}):raise ValueError("تنسيق السؤال المصوّر غير صالح.")
        core.append({k:v.get(k) for k in ("question","options","correct")})
        img=v.get("image")
        if img is not None:
            if not isinstance(img,str) or not re.fullmatch(r"q(?:0[1-9]|1[0-3])\.jpg",img):raise ValueError("اسم الصورة غير صالح.")
            images.append(img)
    clean=validate_questions(core)
    if len(images)!=13 or len(set(images))!=13:raise ValueError("يجب توفير ١٣ صورة مختلفة.")
    for src,dst in zip(raw,clean):
        if src.get("image") is not None:
            dst["image"]=src["image"]
            credit=src.get("credit","")
            if not isinstance(credit,str) or len(credit)>200:raise ValueError("بيانات اعتماد الصورة غير صالحة.")
            dst["credit"]=credit
    return clean

def materialize_second_pack(path):
    from cryptography.fernet import Fernet
    secret=os.environ.get("DURR_FORUM_SECOND_KEY","").strip()
    if not secret:raise ValueError("حزمة المسابقة الثانية غير متاحة.")
    raw=Fernet(secret.encode("ascii")).decrypt(base64.urlsafe_b64encode((PRESET.parent/"forum_second_quiz.enc").read_bytes()))
    if len(raw)>12_000_000:raise ValueError("الحزمة أكبر من المسموح.")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        expected={"questions.json","credits.txt",*(f"q{i:02}.jpg" for i in range(1,14))}
        if set(z.namelist())!=expected or len(z.infolist())!=len(expected) or sum(i.file_size for i in z.infolist())>12_000_000:
            raise ValueError("حزمة الصور غير صالحة.")
        questions=validate_photo_questions(json.loads(z.read("questions.json")))
        credits=z.read("credits.txt").decode("utf-8").strip()
        if not credits or len(credits)>3000:raise ValueError("بيانات تراخيص الصور غير صالحة.")
        for name in sorted(expected-{"questions.json","credits.txt"}):
            photo=z.read(name)
            if not photo.startswith(b"\xff\xd8") or not photo.endswith(b"\xff\xd9") or len(photo)>1_500_000:
                raise ValueError("صورة السؤال غير صالحة.")
            dest=pair_image_path(path,name);dest.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
            if not dest.is_file() or hashlib.sha256(dest.read_bytes()).digest()!=hashlib.sha256(photo).digest():
                with tempfile.NamedTemporaryFile(dir=dest.parent,delete=False) as stream:
                    stream.write(photo);temp=stream.name
                try:os.replace(temp,dest)
                finally:
                    if os.path.exists(temp):os.unlink(temp)
    return questions,credits

def register_second_chain(path,owner,questions,credits,now=None):
    """Prepare one 30-question successor; publication waits for confirmed parent result."""
    now=int(time.time() if now is None else now)
    key=str(uuid.uuid5(uuid.NAMESPACE_URL,"durr-forum-quiz-2027-01-02-second-photo"))
    parent_key=str(uuid.uuid5(uuid.NAMESPACE_URL,"durr-forum-quiz-2027-01-02-midnight"))
    questions=validate_photo_questions(questions)
    if not credits or len(credits)>3000:raise ValueError("بيانات تراخيص غير صالحة.")
    with connection(path,True) as db:
        previous=db.execute("SELECT id,status,start_at,questions,chat_id FROM scheduled_quiz_jobs WHERE request_id=? AND owner_id=?",(key,owner)).fetchone()
        if previous:
            # The owner revised only the waiting second contest from 8 to 13 images.
            # Keep the existing batch, chain and item schedule; never revise a started quiz.
            old_questions=json.loads(previous["questions"])
            old_image_count=sum(bool(q.get("image")) for q in old_questions)
            if (previous["status"]=="waiting" and previous["start_at"]==0
                and len(old_questions)==30 and old_image_count==8 and now<FORUM_START):
                ident=previous["id"]
                parent=db.execute("""SELECT j.id,j.chat_id,j.status,c.gap_sec
                   FROM scheduled_quiz_chains c JOIN scheduled_quiz_jobs j ON j.id=c.parent_id
                   WHERE c.child_id=? AND j.request_id=? AND j.owner_id=?""",(ident,parent_key,owner)).fetchone()
                items=db.execute("SELECT status,due_at,poll_id,message_id FROM scheduled_quiz_items WHERE job_id=?",(ident,)).fetchall()
                if (parent and parent["status"]=="active" and parent["chat_id"]==previous["chat_id"]
                    and parent["gap_sec"]==600 and allowed_group(db,parent["chat_id"]) and scope_allowed(db,parent["chat_id"])
                    and len(items)==32 and all(i["status"]=="queued" and i["due_at"]==0 and i["poll_id"] is None and i["message_id"] is None for i in items)
                    and not db.execute("SELECT 1 FROM scheduled_quiz_item_media WHERE job_id=?",(ident,)).fetchone()
                    and not db.execute("SELECT 1 FROM scheduled_quiz_votes WHERE job_id=?",(ident,)).fetchone()):
                    db.execute("UPDATE scheduled_quiz_jobs SET questions=? WHERE id=?",(json.dumps(questions,ensure_ascii=False),ident))
                    db.execute("UPDATE scheduled_quiz_announcements SET caption=? WHERE job_id=?",("🔔 **تنبيه | المسابقة الثانية تبدأ بعد ١٠ دقائق.**\n٣٠ سؤالًا متنوعًا، منها ١٣ مصوّرة. استعدّوا للتحدي!",ident))
                    db.execute("UPDATE scheduled_quiz_credits SET body=? WHERE job_id=?",(credits,ident))
                    log.info("Scheduled quiz second chain updated: parent=%s child=%s photos=13 gap=600",parent["id"],ident)
                    return {"status":"waiting_updated_13_photos","id":ident}
                return {"status":"revision_blocked","id":ident}
            return {"status":"already_"+previous["status"],"id":previous["id"]}
        parent=db.execute("SELECT id,chat_id,status FROM scheduled_quiz_jobs WHERE request_id=? AND owner_id=?",(parent_key,owner)).fetchone()
        if not parent or parent["status"]!="active" or not allowed_group(db,parent["chat_id"]) or not scope_allowed(db,parent["chat_id"]):
            return {"status":"parent_unavailable"}
        ident=str(uuid.uuid4());title="تحدّي الأبطال | ثقافة نفسية وجولة حول العالم"
        db.execute("INSERT INTO scheduled_quiz_jobs VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                   (ident,key,owner,parent["chat_id"],title,json.dumps(questions,ensure_ascii=False),30,1,0,"waiting",now))
        db.execute("INSERT INTO scheduled_quiz_chains VALUES(?,?,600)",(parent["id"],ident))
        db.execute("INSERT INTO scheduled_quiz_announcements VALUES(?,?,?)",(ident,
            "🔔 **تنبيه | المسابقة الثانية تبدأ بعد ١٠ دقائق.**\n٣٠ سؤالًا متنوعًا، منها ١٣ مصوّرة. استعدّوا للتحدي!",""))
        db.execute("INSERT INTO scheduled_quiz_credits VALUES(?,?)",(ident,credits))
        db.executemany("INSERT INTO scheduled_quiz_items(job_id,occurrence,position,due_at,status) VALUES(?,0,?,0,'queued')",
                       ((ident,k) for k in range(-1,len(questions)+1)))
        log.info("Scheduled quiz second chain registered: parent=%s child=%s gap=600",parent["id"],ident)
        return {"status":"waiting","id":ident}

async def ensure_question_photo(path,bot,item,q):
    if not q.get("image"):return None
    key=(item["job_id"],item["occurrence"],item["position"])
    with connection(path) as db:
        prev=db.execute("SELECT message_id FROM scheduled_quiz_item_media WHERE job_id=? AND occurrence=? AND position=?",key).fetchone()
        if prev:return prev[0]
    with open(pair_image_path(path,q["image"]),"rb") as image:
        message=await bot.send_photo(chat_id=item["chat_id"],photo=image,caption=f"🖼️ صورة السؤال {item['position']+1}"+("\n"+q["credit"] if q.get("credit") else ""))
    mid=getattr(message,"message_id",None)
    if not mid:raise RuntimeError("missing photo confirmation")
    with connection(path,True) as db:
        db.execute("INSERT INTO scheduled_quiz_item_media VALUES(?,?,?,?)",(*key,mid))
    log.info("Scheduled quiz photo confirmed: batch=%s question=%d",item["job_id"],item["position"]+1)
    return mid

async def send_one(path,bot,owner,now=None):
    from telegram.error import RetryAfter, BadRequest, Forbidden
    now=int(time.time() if now is None else now)
    item=claim(path,owner,now)
    if not item:return False
    # Verify actual creator before each publication; do not expose outside groups.
    try:
        member=await bot.get_chat_member(item["chat_id"],owner)
        if getattr(member,"status","")!="creator":
            finish(path,item,"partial" if item["position"]==-3 else "failed",now,"تعذر إثبات ملكية القروب");return False
    except RetryAfter as exc:
        delay=exc.retry_after
        if hasattr(delay,"total_seconds"):delay=delay.total_seconds()
        if item["position"] in (-3,-2):
            finish(path,item,"partial",now,"تعذر التنبيه بسبب حد تيليجرام");return False
        finish(path,item,"queued",now,retry=max(1,int(delay)+1));return False
    except Exception:
        finish(path,item,"partial" if item["position"]==-3 else "failed",now,"تعذر التحقق من الصلاحيات");return False
    if not still_active(path,item,owner):
        finish(path,item,"cancelled",now);return False
    qs=json.loads(item["questions"])
    if item["position"]==-3:
        try:
            text=("📣 <b>تنبيه | ملتقى الابتكار الطلابي</b>\n"
                  "استعدوا الليلة لمسابقتَي تحدّي الأبطال! 🏆\n"
                  "المسابقة الأولى الساعة <b>12:00 ص</b> (منتصف الليل)، والثانية بعدها بـ١٠ دقائق من انتهاء الأولى.\n"
                  "انتظروا الإعلان الكامل الساعة ٩ مساءً، وبالتوفيق للجميع.\n\n")
            # The owner's selected group-only name is in private service configuration,
            # not in the public GitHub repository.
            welcome_name=os.environ.get("DURR_FORUM_AFTERNOON_WELCOME_NAME","").strip()
            if welcome_name and len(welcome_name)<=80:
                text+=("✨ <b>تهنئة وترحيب</b>\n"
                       f"نبارك للأخت <b>{html.escape(welcome_name)}</b> "
                       "صدور قرار تعيينها مساعدةً لمالك ملتقى الابتكار الطلابي. "
                       "نسعد بانضمامها لفريق الإدارة، ونتمنى لها التوفيق والسداد في مهامها الجديدة. 🌷\n\n")
            text+="🛡️ درع القروبات | حماية وخدمات"
            message=await bot.send_message(chat_id=item["chat_id"],text=text,parse_mode="HTML",disable_web_page_preview=True)
            mid=getattr(message,"message_id",None)
            if not mid:raise RuntimeError("missing reminder confirmation")
            finish(path,item,"sent",max(now,math.ceil(time.time())),message_id=mid)
            log.info("Scheduled quiz afternoon reminder confirmed: batch=%s",item["job_id"])
        except asyncio.CancelledError:
            finish(path,item,"partial",now,"توقف التنبيه المبكر قبل التأكيد");raise
        except Exception:
            finish(path,item,"partial",now,"لم يتأكد التنبيه المبكر؛ لا إعادة تلقائية")
            log.warning("Scheduled quiz afternoon reminder unconfirmed: batch=%s",item["job_id"])
        return True
    if item["position"]==-2:
        try:
            members,chunks,total=await send_forum_tag(path,bot,item,owner)
            status="sent" if chunks and members==total else "partial"
            finish(path,item,status,max(now,math.ceil(time.time())),error="" if status=="sent" else "تعذر تأكيد بعض المنشنات")
            log.info("Scheduled quiz forum tag %s: batch=%s members=%d registered=%d chunks=%d",status,item["job_id"],members,total,chunks)
        except asyncio.CancelledError:
            finish(path,item,"partial",now,"توقف التاق قبل اكتماله");raise
        except Exception:
            finish(path,item,"partial",now,"تعذر التاق")
            log.warning("Scheduled quiz forum tag unconfirmed")
        return True
    if item["position"] in (-1,len(qs)):
        try:
            result_html=False
            if item["position"]==-1:
                message_text=announcement_text(item["title"],len(qs),item["interval_sec"])
                if item.get("custom_caption") and not item.get("custom_photo"):
                    message_text=re.sub(r"\*\*([^*]+)\*\*",r"<b>\1</b>",html.escape(item["custom_caption"]))
                    message_text+=f"\n\n🗓️ <b>{riyadh_datetime(item['job_start_at'])}</b>"
                    result_html=True
            else:
                with connection(path) as conn:
                    top=leaders(conn,item["job_id"],item["occurrence"])
                    row=conn.execute("SELECT body FROM scheduled_quiz_credits WHERE job_id=?",(item["job_id"],)).fetchone()
                    credits=row[0] if row else ""
                    continuation=bool(conn.execute("""SELECT 1 FROM scheduled_quiz_chains c JOIN scheduled_quiz_jobs j ON j.id=c.child_id
                                WHERE c.parent_id=? AND j.status='waiting'""",(item["job_id"],)).fetchone())
                message_text=results_html(item["title"],top,len(qs),credits,continuation,now)
                result_html=True
            if item["position"]==-1 and item.get("custom_photo")=="forum_midnight_announcement.jpg":
                caption=html.escape(item["custom_caption"])
                caption=re.sub(r"\*\*([^*]+)\*\*",r"<b>\1</b>",caption)
                with open(announcement_asset_path(path,item["custom_photo"]),"rb") as photo:
                    message=await bot.send_photo(chat_id=item["chat_id"],photo=photo,caption=caption,parse_mode="HTML")
            else:
                message=await bot.send_message(chat_id=item["chat_id"],text=message_text,**({"parse_mode":"HTML","disable_web_page_preview":True} if result_html else {}))
            mid=getattr(message,"message_id",None)
            if not mid:raise RuntimeError("missing announcement confirmation")
            finish(path,item,"sent",max(now,math.ceil(time.time())),message_id=mid)
            log.info("Scheduled quiz %s confirmed: %s", "announcement" if item["position"]==-1 else "results", item["job_id"])
            if item["position"]==-1 and item.get("custom_photo")=="forum_midnight_announcement.jpg":
                try:
                    pinned=await bot.pin_chat_message(chat_id=item["chat_id"],message_id=mid,disable_notification=True)
                    log.info("Scheduled quiz forum announcement pin %s: batch=%s","confirmed" if pinned is True else "unconfirmed",item["job_id"])
                except Exception:
                    log.warning("Scheduled quiz forum announcement pin failed: batch=%s",item["job_id"])
        except RetryAfter as exc:
            delay=exc.retry_after
            if hasattr(delay,"total_seconds"):delay=delay.total_seconds()
            finish(path,item,"queued",max(now,math.ceil(time.time())),retry=max(1,int(delay)+1))
        except (BadRequest,Forbidden):
            finish(path,item,"failed",now,"رفض تيليجرام إعلان المسابقة")
        except asyncio.CancelledError:
            finish(path,item,"uncertain",now,"توقف أثناء الإرسال؛ راجع القروب");raise
        except Exception:
            finish(path,item,"uncertain",now,"لم يتأكد الإعلان؛ راجع القروب")
        return True
    q=qs[item["position"]]
    prompt=f"سؤال {item['position']+1}/{len(qs)} | {q['question']}"
    params=dict(chat_id=item["chat_id"],question=prompt,options=q["options"],type="quiz",
                is_anonymous=False,open_period=item["interval_sec"],allows_multiple_answers=False)
    # New Bot API supports correct_option_ids. Older PTB sends this through API kwargs.
    if "correct_option_ids" in inspect.signature(bot.send_poll).parameters:
        params["correct_option_ids"]=[q["correct"]]
    else:
        params["api_kwargs"]={"correct_option_ids":[q["correct"]]}
    if "shuffle_options" in inspect.signature(bot.send_poll).parameters:params["shuffle_options"]=False
    if "hide_results_until_closes" in inspect.signature(bot.send_poll).parameters:params["hide_results_until_closes"]=False
    if "allows_revoting" in inspect.signature(bot.send_poll).parameters:
        params["allows_revoting"]=False
    else:params.setdefault("api_kwargs",{})["allows_revoting"]=False
    try:
        photo_mid=await ensure_question_photo(path,bot,item,q)
        if photo_mid:
            # Link the poll to its immediately preceding picture.
            params["reply_to_message_id"]=photo_mid
        if not still_active(path,item,owner):
            finish(path,item,"cancelled",now);return False
        message=await bot.send_poll(**params)
        pid=getattr(getattr(message,"poll",None),"id",None)
        mid=getattr(message,"message_id",None)
        if not pid or not mid:raise RuntimeError("missing poll confirmation")
        finish(path,item,"sent",max(now,math.ceil(time.time())),poll_id=pid,message_id=mid)
        log.info("Scheduled quiz poll confirmed: batch=%s question=%d/%d",item["job_id"],item["position"]+1,len(qs))
    except RetryAfter as exc:
        delay=exc.retry_after
        if hasattr(delay,"total_seconds"):delay=delay.total_seconds()
        finish(path,item,"queued",max(now,math.ceil(time.time())),retry=max(1,int(delay)+1))
    except (BadRequest,Forbidden):
        finish(path,item,"failed",now,"رفض تيليجرام النشر؛ تحقق من صلاحيات البوت")
    except asyncio.CancelledError:
        finish(path,item,"uncertain",now,"توقف أثناء الإرسال؛ راجع القروب");raise
    except Exception:
        finish(path,item,"uncertain",now,"غير مؤكد؛ راجع القروب قبل إعادة الجدولة")
    return True

def pause_forum_once(path,owner):
    """Owner requested a temporary hold on the two forum contests only.
    Keep votes, sent and queued items; no automatic restart or repeat.
    """
    if not owner:return
    parent="44756a5b-bb8e-4582-9662-500a3c5f67c2"
    child="baf765dd-1bec-40f1-b6f7-c5ac22007ce8"
    operation=str(uuid.uuid5(uuid.NAMESPACE_URL,"durr-forum-owner-pause-2027-01-02-0005"))
    with connection(path,True) as db:
        if db.execute("SELECT 1 FROM scheduled_quiz_oneoffs WHERE key=?",(operation,)).fetchone():return
        rows=db.execute("SELECT id,status,chat_id FROM scheduled_quiz_jobs WHERE owner_id=? AND id IN (?,?)",(owner,parent,child)).fetchall()
        if not rows:return
        held=[]
        for row in rows:
            if not allowed_group(db,row["chat_id"]) or not scope_allowed(db,row["chat_id"]):continue
            if row["status"] in ("active","waiting"):
                db.execute("UPDATE scheduled_quiz_jobs SET status='attention' WHERE id=? AND status IN ('active','waiting')",(row["id"],))
                held.append(row["id"])
            elif row["status"]=="attention":
                held.append(row["id"])
        db.execute("INSERT INTO scheduled_quiz_oneoffs VALUES(?,?)",(operation,"paused" if held else "already_finished"))
        for batch in held:
            delivered=db.execute("SELECT COUNT(*) FROM scheduled_quiz_items WHERE job_id=? AND status='sent' AND position>=0 AND poll_id IS NOT NULL",(batch,)).fetchone()[0]
            log.info("Scheduled quiz owner pause confirmed: batch=%s delivered=%d",batch,delivered)

async def announce_forum_pause_once(path,bot,owner,now=None):
    """Send the owner-requested pause notice once, only after the hold is durable."""
    now=int(time.time() if now is None else now)
    if not owner or now>=int(datetime(2027,1,2,0,0,tzinfo=timezone.utc).timestamp()):return
    parent="44756a5b-bb8e-4582-9662-500a3c5f67c2"
    child="baf765dd-1bec-40f1-b6f7-c5ac22007ce8"
    operation=str(uuid.uuid5(uuid.NAMESPACE_URL,"durr-forum-owner-pause-notice-2027-01-02-0007"))
    with connection(path) as db:
        rows=db.execute("SELECT id,status,chat_id FROM scheduled_quiz_jobs WHERE owner_id=? AND id IN (?,?)",(owner,parent,child)).fetchall()
        if not rows or not any(r["status"] in ("attention","cancelled") for r in rows):return
        if any(r["status"] in ("active","waiting") for r in rows):return
        chats={r["chat_id"] for r in rows}
        if len(chats)!=1:return
        chat=chats.pop()
        if not allowed_group(db,chat) or not scope_allowed(db,chat):return
        if db.execute("SELECT 1 FROM scheduled_quiz_oneoffs WHERE key=?",(operation,)).fetchone():return
    try:
        member=await bot.get_chat_member(chat,owner)
        if getattr(member,"status","")!="creator":return
    except Exception:
        log.warning("Scheduled quiz owner pause notice reviewer unavailable");return
    with connection(path,True) as db:
        if db.execute("SELECT 1 FROM scheduled_quiz_oneoffs WHERE key=?",(operation,)).fetchone():return
        if db.execute("SELECT 1 FROM scheduled_quiz_jobs WHERE id IN (?,?) AND status IN ('active','waiting')",(parent,child)).fetchone():return
        db.execute("INSERT INTO scheduled_quiz_oneoffs VALUES(?,?)",(operation,"sending"))
    try:
        msg=await bot.send_message(chat_id=chat,text="📢 تم إيقاف المسابقة مؤقتًا لعدم اكتمال العدد المطلوب من المشاركين. نلتقي بكم في تحدٍّ جديد عند استئنافها، وشكرًا لحماسكم ومشاركتكم.")
        if not getattr(msg,"message_id",None):raise RuntimeError("missing confirmation")
        status="sent"
        log.info("Scheduled quiz owner pause notice confirmed")
    except Exception:
        status="uncertain"
        log.warning("Scheduled quiz owner pause notice not confirmed")
    with connection(path,True) as db:
        db.execute("UPDATE scheduled_quiz_oneoffs SET status=? WHERE key=?",(status,operation))

def resume_forum_once(path,owner,now=None):
    """Resume only the owner's paused forum contest from the next unsent question."""
    now=int(time.time() if now is None else now)
    if not owner or now>=int(datetime(2027,1,2,0,0,tzinfo=timezone.utc).timestamp()):return
    parent="44756a5b-bb8e-4582-9662-500a3c5f67c2"
    child="baf765dd-1bec-40f1-b6f7-c5ac22007ce8"
    pause_key=str(uuid.uuid5(uuid.NAMESPACE_URL,"durr-forum-owner-pause-2027-01-02-0005"))
    op=str(uuid.uuid5(uuid.NAMESPACE_URL,"durr-forum-owner-resume-2027-01-02-0012"))
    with connection(path,True) as db:
        if db.execute("SELECT 1 FROM scheduled_quiz_oneoffs WHERE key=?",(op,)).fetchone():return
        if not db.execute("SELECT 1 FROM scheduled_quiz_oneoffs WHERE key=? AND status='paused'",(pause_key,)).fetchone():return
        a=db.execute("SELECT * FROM scheduled_quiz_jobs WHERE id=? AND owner_id=?",(parent,owner)).fetchone()
        b=db.execute("SELECT * FROM scheduled_quiz_jobs WHERE id=? AND owner_id=?",(child,owner)).fetchone()
        if not a or not b or a["status"]!="attention" or b["status"]!="attention" or a["chat_id"]!=b["chat_id"]:return
        if not allowed_group(db,a["chat_id"]) or not scope_allowed(db,a["chat_id"]):return
        if not db.execute("SELECT 1 FROM scheduled_quiz_chains WHERE parent_id=? AND child_id=? AND gap_sec=600",(parent,child)).fetchone():return
        items=db.execute("SELECT position,status,poll_id FROM scheduled_quiz_items WHERE job_id=? AND occurrence=0 AND position>=0 ORDER BY position",(parent,)).fetchall()
        if len(items)!=31 or [r["position"] for r in items]!=list(range(31)):return
        if any(r["status"]!="sent" or not r["poll_id"] for r in items[:16]) or any(r["status"]!="queued" for r in items[16:]):
            log.warning("Scheduled quiz owner resume blocked: unexpected first contest state");return
        if db.execute("SELECT 1 FROM scheduled_quiz_items WHERE job_id=? AND status!='queued'",(child,)).fetchone():
            log.warning("Scheduled quiz owner resume blocked: unexpected second contest state");return
        if len(json.loads(a["questions"]))!=30 or a["interval_sec"]!=30:return
        start=now+5
        db.execute("UPDATE scheduled_quiz_items SET due_at=?+(position-16)*30+CASE WHEN position=30 THEN 5 ELSE 0 END WHERE job_id=? AND occurrence=0 AND position>=16 AND status='queued'",(start,parent))
        db.execute("UPDATE scheduled_quiz_jobs SET status='waiting' WHERE id=? AND status='attention'",(child,))
        db.execute("UPDATE scheduled_quiz_jobs SET status='active' WHERE id=? AND status='attention'",(parent,))
        db.execute("INSERT INTO scheduled_quiz_oneoffs VALUES(?,?)",(op,"resumed"))
        log.info("Scheduled quiz owner resume confirmed: batch=%s next_question=17 child_waiting=%s",parent,child)

def recover_second_owner_once(path,owner,now=None):
    """Owner checked the group and confirmed question 23 was not delivered."""
    now=int(time.time() if now is None else now)
    if not owner or now>=int(datetime(2027,1,2,0,0,tzinfo=timezone.utc).timestamp()):return
    batch="baf765dd-1bec-40f1-b6f7-c5ac22007ce8"
    parent="44756a5b-bb8e-4582-9662-500a3c5f67c2"
    op=str(uuid.uuid5(uuid.NAMESPACE_URL,"durr-forum-second-resume-2027-01-02-0045"))
    with connection(path,True) as db:
        if db.execute("SELECT 1 FROM scheduled_quiz_oneoffs WHERE key=?",(op,)).fetchone():return
        job=db.execute("SELECT * FROM scheduled_quiz_jobs WHERE id=? AND owner_id=?",(batch,owner)).fetchone()
        previous=db.execute("SELECT status,chat_id FROM scheduled_quiz_jobs WHERE id=? AND owner_id=?",(parent,owner)).fetchone()
        if not job or not previous or previous["status"]!="complete" or job["status"]!="attention" or previous["chat_id"]!=job["chat_id"]:return
        if not allowed_group(db,job["chat_id"]) or not scope_allowed(db,job["chat_id"]):return
        if not db.execute("SELECT 1 FROM scheduled_quiz_chains WHERE parent_id=? AND child_id=?",(parent,batch)).fetchone():return
        items=db.execute("SELECT position,status,poll_id FROM scheduled_quiz_items WHERE job_id=? AND occurrence=0 AND position>=0 ORDER BY position",(batch,)).fetchall()
        if len(items)!=31 or [r["position"] for r in items]!=list(range(31)):return
        # An older due item can be overtaken by a later one if the former alone was
        # deferred. A still-queued item has never had an ambiguous delivery; catch it up.
        earlier_pending=[r["position"] for r in items[:22] if r["status"]=="queued" and not r["poll_id"]]
        if any(not (r["status"]=="sent" and r["poll_id"] or r["status"]=="queued" and not r["poll_id"]) for r in items[:22]) or items[22]["status"]!="uncertain" or items[22]["poll_id"] or any(r["status"]!="queued" for r in items[23:]):
            log.warning("Scheduled quiz second recovery blocked: states=%s",[(r["position"]+1,r["status"],bool(r["poll_id"])) for r in items]);return
        for pos in earlier_pending:
            if db.execute("SELECT 1 FROM scheduled_quiz_votes WHERE job_id=? AND position=?",(batch,pos)).fetchone():return
        if len(json.loads(job["questions"]))!=30 or job["interval_sec"]!=30:return
        if db.execute("SELECT 1 FROM scheduled_quiz_votes WHERE job_id=? AND position>=22",(batch,)).fetchone():return
        db.execute("UPDATE scheduled_quiz_items SET status='queued',error='' WHERE job_id=? AND occurrence=0 AND position=22 AND status='uncertain'",(batch,))
        start=now+5
        pending=earlier_pending+list(range(22,31))
        for n,pos in enumerate(pending):
            db.execute("UPDATE scheduled_quiz_items SET due_at=? WHERE job_id=? AND occurrence=0 AND position=? AND status='queued'",(start+n*30+(5 if pos==30 else 0),batch,pos))
        log.info("Scheduled quiz second prior unsent catchup positions=%s", [p+1 for p in earlier_pending])
        db.execute("UPDATE scheduled_quiz_jobs SET status='active' WHERE id=? AND status='attention'",(batch,))
        db.execute("INSERT INTO scheduled_quiz_oneoffs VALUES(?,?)",(op,"resumed"))
        log.info("Scheduled quiz second owner resume confirmed: batch=%s next_question=%d",batch,pending[0]+1)

def combined_forum_result(db,parent,child,now):
    # Join by account, never by display name. Only votes on confirmed polls count.
    rows=db.execute("""WITH eligible AS (
       SELECT v.user_id,v.name,v.correct,v.elapsed_ms,v.job_id,v.position
       FROM scheduled_quiz_votes v JOIN scheduled_quiz_items i
       ON i.job_id=v.job_id AND i.occurrence=v.occurrence AND i.position=v.position
       WHERE v.job_id IN (?,?) AND v.occurrence=0 AND i.status='sent'
       AND i.poll_id IS NOT NULL AND v.position BETWEEN 0 AND 29
    ), tally AS (
       SELECT user_id,SUM(CASE WHEN job_id=? THEN correct ELSE 0 END) first_score,
       SUM(CASE WHEN job_id=? THEN correct ELSE 0 END) second_score,
       SUM(correct) score,SUM(CASE WHEN correct=1 THEN elapsed_ms ELSE 0 END) speed
       FROM eligible GROUP BY user_id
    )
    SELECT (SELECT name FROM eligible e WHERE e.user_id=t.user_id
            ORDER BY CASE WHEN e.job_id=? THEN 1 ELSE 0 END DESC,e.position DESC LIMIT 1) AS name,
           first_score,second_score,score FROM tally t
    ORDER BY score DESC,speed ASC,user_id ASC LIMIT 10""",(parent,child,parent,child,child)).fetchall()
    lines=["🏆 <b>الترتيب العام | تحدّي الأبطال</b> 🏆",f"🗓️ <b>{riyadh_datetime(now)}</b>","━━━━━━━━━━━━━━","نتائج المسابقتين مجتمعتين | ٦٠ سؤالًا",""]
    medals=["🏆 <b>المركز الأول</b>","🥈 <b>المركز الثاني</b>","🥉 <b>المركز الثالث</b>"]
    for i,r in enumerate(rows,1):
        name=html.escape(str(r["name"] or "مشارك")[:100]);score=int(r["score"]);first=int(r["first_score"]);second=int(r["second_score"])
        if i==4:lines.append("━━━━━━━━━━━━━━")
        rank=medals[i-1] if i<=3 else f"{i}."
        lines.append(f"{rank} | <b>{name}</b>\n   الأولى {first}/30 | الثانية {second}/30\n   <b>{score}/60 | {score/60*100:.1f}٪</b>")
    if not rows:lines.append("لم تُسجَّل إجابات قابلة للترتيب.")
    lines+=["━━━━━━━━━━━━━━","🎉 ألف مبروك للأوائل، وشكرًا لجميع المشاركين على حماسهم وتفاعلهم!","🛡️ <b>برعاية وتنظيم بوت درع القروبات | حماية وخدمات</b>","👑 <b>تحت إشراف وإدارة قروبات الابتكار</b>"]
    return "\n".join(lines),len(rows)

async def publish_combined_forum_once(path,bot,owner,now=None):
    """Owner requested the combined percentage ranking in the forum only."""
    now=int(time.time() if now is None else now)
    if not owner or now>=int(datetime(2027,1,2,6,0,tzinfo=timezone.utc).timestamp()):return
    parent="44756a5b-bb8e-4582-9662-500a3c5f67c2"
    child="baf765dd-1bec-40f1-b6f7-c5ac22007ce8"
    op=str(uuid.uuid5(uuid.NAMESPACE_URL,"durr-forum-combined-results-2027-01-02-0058"))
    with connection(path) as db:
        if db.execute("SELECT 1 FROM scheduled_quiz_oneoffs WHERE key=?",(op,)).fetchone():return
        jobs=db.execute("SELECT id,chat_id,status FROM scheduled_quiz_jobs WHERE owner_id=? AND id IN (?,?)",(owner,parent,child)).fetchall()
        if len(jobs)!=2 or any(j["status"]!="complete" for j in jobs) or jobs[0]["chat_id"]!=jobs[1]["chat_id"]:return
        chat=jobs[0]["chat_id"]
        if not allowed_group(db,chat) or not scope_allowed(db,chat):return
        if not db.execute("SELECT 1 FROM scheduled_quiz_chains WHERE parent_id=? AND child_id=?",(parent,child)).fetchone():return
        for ident in (parent,child):
            count=db.execute("SELECT COUNT(*) FROM scheduled_quiz_items WHERE job_id=? AND occurrence=0 AND position BETWEEN 0 AND 29 AND status='sent' AND poll_id IS NOT NULL",(ident,)).fetchone()[0]
            result=db.execute("SELECT 1 FROM scheduled_quiz_items WHERE job_id=? AND occurrence=0 AND position=30 AND status='sent' AND message_id IS NOT NULL",(ident,)).fetchone()
            if count!=30 or not result:return
        body,count=combined_forum_result(db,parent,child,now)
    try:
        member=await bot.get_chat_member(chat,owner)
        if getattr(member,"status","")!="creator":return
    except Exception:
        log.warning("Scheduled quiz combined results owner check unavailable");return
    with connection(path,True) as db:
        if db.execute("SELECT 1 FROM scheduled_quiz_oneoffs WHERE key=?",(op,)).fetchone():return
        db.execute("INSERT INTO scheduled_quiz_oneoffs VALUES(?,?)",(op,"sending"))
    try:
        msg=await bot.send_message(chat_id=chat,text=body,parse_mode="HTML",disable_web_page_preview=True)
        if not getattr(msg,"message_id",None):raise RuntimeError("missing confirmation")
        status="sent"
        log.info("Scheduled quiz combined results confirmed: ranks=%d",count)
    except Exception:
        status="uncertain"
        log.warning("Scheduled quiz combined results delivery unconfirmed")
    with connection(path,True) as db:
        db.execute("UPDATE scheduled_quiz_oneoffs SET status=? WHERE key=?",(status,op))

async def worker(app,path,owner):
    # Only startup/replacement recovery; all claimed sends belong to this single worker.
    recover(path)
    pause_forum_once(path,owner)
    await announce_forum_pause_once(path,app.bot,owner)
    resume_forum_once(path,owner)
    recover_second_owner_once(path,owner)
    await publish_combined_forum_once(path,app.bot,owner)
    while True:
        try:await send_one(path,app.bot,owner)
        except asyncio.CancelledError:raise
        except Exception:log.exception("Scheduled quiz worker error")
        try:
            with connection(path) as conn:
                due=conn.execute("""SELECT MIN(i.due_at) FROM scheduled_quiz_items i JOIN scheduled_quiz_jobs j ON j.id=i.job_id
                    WHERE i.status='queued' AND j.status='active'""").fetchone()[0]
            delay=5 if due is None else max(.25,min(5,due-time.time()))
        except sqlite3.Error:delay=5
        await asyncio.sleep(delay)

def title_key(value):
    return " ".join("".join(c if unicodedata.category(c)[0] in ("L","N") else " " for c in str(value or "")).split()).replace("ة","ه")

def resolve_test_group(conn, fingerprint, expected_title="تجربه"):
    """Match the owner's supplied invite without storing or logging the raw link.
    If unavailable in the bot's link directory, accept only one exact title across
    known active groups, provided that group is internal. Never guess another group.
    """
    def link_matches(value):
        if not isinstance(value,str) or not value:return 0
        try:
            url=urlparse(value.strip())
            if url.hostname not in ("t.me","telegram.me"):return 0
            path=url.path.rstrip("/").split("/")
            token=path[-1]
            if len(path)>2 and path[-2]=="joinchat":token="+"+token
            return int(hashlib.sha256(token.encode()).hexdigest()==fingerprint)
        except (ValueError,UnicodeError):return 0
    conn.create_function("scheduled_test_invite_matches",1,link_matches)
    matches=set()
    for table in ("group_link_directory","managed_join_invite_links"):
        if conn.execute("SELECT 1 FROM sqlite_master WHERE name=? AND type='table'",(table,)).fetchone():
            restriction=" AND active=1" if table=="managed_join_invite_links" else ""
            matches.update(int(r[0]) for r in conn.execute(f"SELECT chat_id FROM {table} WHERE scheduled_test_invite_matches(invite_link)=1"+restriction))
    if matches:
        if len(matches)!=1:return None
        chat=next(iter(matches))
        return chat if allowed_group(conn,chat) else None
    def title_matches(value):
        return int(title_key(value)==title_key(expected_title))
    conn.create_function("scheduled_test_title_matches",1,title_matches)
    names=conn.execute("""SELECT DISTINCT e.chat_id,e.is_external FROM external_group_control e
        LEFT JOIN watched_groups w ON w.chat_id=e.chat_id
        WHERE e.enabled=1 AND e.is_member=1 AND scheduled_test_title_matches(w.title)=1""").fetchall()
    if len(names)!=1 or names[0]["is_external"]!=0:return None
    chat=int(names[0]["chat_id"])
    return chat if allowed_group(conn,chat) else None

def register_test_once(path,owner,now=None):
    """Owner corrected the exact test-group reference by sending its invite.
    Expiring, durable and restricted to the uniquely resolved internal destination.
    """
    now=int(time.time() if now is None else now)
    key=str(uuid.uuid5(uuid.NAMESPACE_URL,"durr-test-quiz-2027-01-01-1120"))
    previous=str(uuid.uuid5(uuid.NAMESPACE_URL,"durr-test-quiz-2027-01-01-1108"))
    expiry=int(datetime(2027,1,1,9,0,tzinfo=timezone.utc).timestamp())
    if now>=expiry or not owner:return "expired"
    # SHA-256 digest only; the invite itself is never written to the repository.
    fingerprint="55f6559e6ba6d8a71baa672c2d540b19035b8e02241e1b489f35e71e82db2e7d"
    with connection(path,True) as conn:
        if conn.execute("SELECT 1 FROM scheduled_quiz_oneoffs WHERE key=?",(key,)).fetchone():return "already_registered"
        prior=conn.execute("SELECT status FROM scheduled_quiz_oneoffs WHERE key=?",(previous,)).fetchone()
        if prior and prior[0] in ("scheduled","registering"):
            conn.execute("INSERT INTO scheduled_quiz_oneoffs VALUES(?,?)",(key,"previous_attempt_exists"))
            return "previous_attempt_exists"
        chat=resolve_test_group(conn,fingerprint)
        if chat is None:
            conn.execute("INSERT INTO scheduled_quiz_oneoffs VALUES(?,?)",(key,"no_unique_group"))
            return "no_unique_group"
        conn.execute("INSERT INTO scheduled_quiz_oneoffs VALUES(?,?)",(key,"registering"))
    try:
        create(path,owner,{"request_id":key,"chat":str(chat),"title":"الثقافة العامة","questions":preset(),"interval":30,"days":1,"start_at":None,"announcement":True},now)
        status="scheduled"
    except (ValueError,PermissionError,sqlite3.Error):status="blocked"
    with connection(path,True) as conn:
        conn.execute("UPDATE scheduled_quiz_oneoffs SET status=? WHERE key=?",(status,key))
    return status

async def end_test_once(path,bot,owner,now=None):
    """Explicit owner stop request at 11:33 Saudi time. This batch only."""
    from telegram.error import BadRequest
    now=int(time.time() if now is None else now)
    # Identify the already-confirmed, active test batch; never select a group by guess.
    batch=str(uuid.UUID("4c299f22-bbe6-4e78-9e63-1ed238983fe7"))
    operation=str(uuid.uuid5(uuid.NAMESPACE_URL,"durr-test-end-2027-01-01-1133"))
    expiry=int(datetime(2027,1,1,9,0,tzinfo=timezone.utc).timestamp())
    if not owner or now>=expiry:return "expired"
    with connection(path,True) as conn:
        previous=conn.execute("SELECT status FROM scheduled_quiz_oneoffs WHERE key=?",(operation,)).fetchone()
        if previous:return "already_"+previous[0]
        job=conn.execute("SELECT * FROM scheduled_quiz_jobs WHERE id=? AND owner_id=?",(batch,owner)).fetchone()
        if not job or not allowed_group(conn,job["chat_id"]):
            return "not_found_or_not_internal"
        if job["status"]=="complete":
            conn.execute("INSERT INTO scheduled_quiz_oneoffs VALUES(?,?)",(operation,"already_complete"))
            return "already_complete"
        # Persist stop before any network call; never restart the unposted questions.
        conn.execute("INSERT INTO scheduled_quiz_oneoffs VALUES(?,?)",(operation,"stopping"))
        conn.execute("UPDATE scheduled_quiz_jobs SET status='cancelled' WHERE id=?",(batch,))
        conn.execute("UPDATE scheduled_quiz_items SET status='cancelled' WHERE job_id=? AND status='queued'",(batch,))
        qs=json.loads(job["questions"]); qcount=len(qs)
        delivered=conn.execute("""SELECT COUNT(*) FROM scheduled_quiz_items WHERE job_id=? AND status='sent'
                              AND position>=0 AND position<?""",(batch,qcount)).fetchone()[0]
        top=leaders(conn,batch,0,limit=5)
        latest=conn.execute("""SELECT message_id,poll_id FROM scheduled_quiz_items WHERE job_id=? AND status='sent'
                            AND position>=0 AND position<? AND poll_id IS NOT NULL AND is_closed=0
                            ORDER BY sent_at DESC LIMIT 1""",(batch,qcount)).fetchone()
        chat=job["chat_id"]
    status="stopped_unconfirmed"
    try:
        member=await bot.get_chat_member(chat,owner)
        if getattr(member,"status","")!="creator":raise PermissionError
        if latest and latest["message_id"]:
            try:
                poll=await bot.stop_poll(chat_id=chat,message_id=latest["message_id"])
                store_poll(path,poll)
            except BadRequest:
                # The 30-second poll may already have closed.
                pass
            except Exception:
                # Do not attempt another closure; queued questions are already stopped.
                log.warning("Scheduled quiz test last poll closure not confirmed")
        text="🏁 انتهت تجربة المسابقة 🏁\n\n"
        text+=f"عدد الأسئلة التي أُرسلت قبل الإيقاف: {delivered}\n"
        if top:
            text+="🏆 الأوائل حسب الإجابات المسجلة:\n\n"
            text+="\n".join(f"{n}. {r['name']} — {r['score']} إجابة صحيحة" for n,r in enumerate(top,1))
        else:text+="لم تُسجّل مشاركات قابلة للترتيب."
        text+="\n\nشكرًا لجميع المشاركين في التجربة."
        message=await bot.send_message(chat_id=chat,text=text)
        if not getattr(message,"message_id",None):raise RuntimeError("no closing message confirmation")
        status="stopped_results_confirmed"
        log.info("Scheduled quiz test ended: result confirmed; delivered=%d",delivered)
    except Exception:
        log.warning("Scheduled quiz test stopped; final result unconfirmed")
    with connection(path,True) as conn:
        conn.execute("UPDATE scheduled_quiz_oneoffs SET status=? WHERE key=?",(status,operation))
    return status

FORUM_ANNOUNCEMENT_APPROVED = True
FORUM_ANNOUNCE_AT = int(datetime(2027,1,1,18,0,tzinfo=timezone.utc).timestamp())
FORUM_START = int(datetime(2027,1,1,21,0,tzinfo=timezone.utc).timestamp())
FORUM_TAG_AT = FORUM_START-60
FORUM_AFTERNOON_OLD_AT = int(datetime(2027,1,1,11,0,tzinfo=timezone.utc).timestamp())
FORUM_AFTERNOON_AT = int(datetime(2027,1,1,10,30,tzinfo=timezone.utc).timestamp())


def register_afternoon_reminder(path,owner,chat,key,now):
    """Add or advance exactly one authorized afternoon reminder to the existing midnight job."""
    with connection(path,True) as conn:
        row=conn.execute("SELECT id,status,chat_id,start_at FROM scheduled_quiz_jobs WHERE request_id=? AND owner_id=?",(key,owner)).fetchone()
        if not row or row["status"]!="active" or row["chat_id"]!=chat or row["start_at"]!=FORUM_START:return "unavailable"
        if not allowed_group(conn,chat) or not scope_allowed(conn,chat):return "unavailable"
        prev=conn.execute("SELECT status,due_at FROM scheduled_quiz_items WHERE job_id=? AND occurrence=0 AND position=-3",(row["id"],)).fetchone()
        if prev:
            # Owner advanced today’s 2 PM reminder to 1:30 PM. Only move the
            # already queued item; never create another or replay a sent item.
            if prev["status"]=="queued" and prev["due_at"]==FORUM_AFTERNOON_OLD_AT:
                if now+5>FORUM_AFTERNOON_AT:
                    conn.execute("UPDATE scheduled_quiz_items SET status='partial',error='فات الموعد المعدل للتنبيه' WHERE job_id=? AND occurrence=0 AND position=-3",(row["id"],))
                    return "revised_window_expired"
                conn.execute("UPDATE scheduled_quiz_items SET due_at=? WHERE job_id=? AND occurrence=0 AND position=-3 AND status='queued'",(FORUM_AFTERNOON_AT,row["id"]))
                log.info("Scheduled quiz afternoon reminder rescheduled: batch=%s reminder_UTC=%s",row["id"],datetime.fromtimestamp(FORUM_AFTERNOON_AT,timezone.utc).isoformat())
                return "rescheduled"
            return "already_"+prev["status"]
        if now+5>FORUM_AFTERNOON_AT:return "window_expired"
        if not conn.execute("SELECT 1 FROM scheduled_quiz_items WHERE job_id=? AND occurrence=0 AND position=-1 AND status='queued' AND due_at=?",(row["id"],FORUM_ANNOUNCE_AT)).fetchone():return "unavailable"
        conn.execute("INSERT INTO scheduled_quiz_items(job_id,occurrence,position,due_at,status) VALUES(?,0,-3,?,'queued')",(row["id"],FORUM_AFTERNOON_AT))
        log.info("Scheduled quiz afternoon reminder registered: batch=%s reminder_UTC=%s",row["id"],datetime.fromtimestamp(FORUM_AFTERNOON_AT,timezone.utc).isoformat())
        return "queued"

async def bind_forum_and_register(path,bot,owner,now=None):
    """Owner confined scheduled competitions to the single Innovation Forum."""
    now=int(time.time() if now is None else now)
    if not owner:return "no_owner"
    with connection(path,True) as conn:
        conn.execute("INSERT OR IGNORE INTO scheduled_quiz_scope(singleton,chat_id) VALUES(1,NULL)")
        row=conn.execute("SELECT chat_id FROM scheduled_quiz_scope WHERE singleton=1").fetchone()
        chat=row[0] if row[0] is not None else resolve_test_group(conn,
                "aa44ae9756ee008e278c2fa6100576332c53e00926cca1e0c5c0da4d20f91747",
                "ملتقى الابتكار الطلابي👥")
        if chat is None or not allowed_group(conn,chat):return "no_unique_internal_forum"
    try:
        creator=await bot.get_chat_member(chat,owner)
        if getattr(creator,"status","")!="creator":return "forum_owner_unverified"
        bot_member=await bot.get_chat_member(chat,bot.id)
        if getattr(bot_member,"status","") not in ("administrator","creator"):return "forum_bot_not_admin"
    except Exception:return "forum_verification_unavailable"
    with connection(path,True) as conn:
        if not allowed_group(conn,chat):return "forum_not_active"
        conn.execute("UPDATE scheduled_quiz_scope SET chat_id=? WHERE singleton=1 AND (chat_id IS NULL OR chat_id=?)",(chat,chat))
        if not scope_allowed(conn,chat):return "forum_binding_conflict"
    if not FORUM_ANNOUNCEMENT_APPROVED:return "forum_bound_waiting_approval"
    # Decode the user-approved asset from an encrypted repository object using the
    # service's private configuration; never expose the image or caption on GitHub.
    try:
        approved=materialize_forum_announcement(path)
    except Exception:
        return "forum_approved_asset_unavailable"
    key=str(uuid.uuid5(uuid.NAMESPACE_URL,"durr-forum-quiz-2027-01-02-midnight"))
    with connection(path) as conn:
        row=conn.execute("SELECT id,status FROM scheduled_quiz_jobs WHERE request_id=? AND owner_id=?",(key,owner)).fetchone()
    if row:
        reminder=register_afternoon_reminder(path,owner,chat,key,now)
        log.info("Scheduled quiz afternoon reminder status: %s; welcome_configured=%s",reminder,
                 bool(0<len(os.environ.get("DURR_FORUM_AFTERNOON_WELCOME_NAME","").strip())<=80))
        return "forum_midnight_already_"+row["status"]
    if now+5>FORUM_ANNOUNCE_AT:return "forum_announcement_window_expired"
    try:
        result=create(path,owner,{"request_id":key,"chat":str(chat),"title":"تحدّي الأبطال | مسابقة ثقافية",
            "questions":preset(),"interval":30,"days":1,"start_at":FORUM_START,"announcement":True},now,
            approved_announcement=approved,announcement_at=FORUM_ANNOUNCE_AT,tag_at=FORUM_TAG_AT)
    except (ValueError,PermissionError,sqlite3.Error):return "forum_midnight_blocked"
    reminder=register_afternoon_reminder(path,owner,chat,key,now)
    log.info("Scheduled quiz afternoon reminder status: %s",reminder)
    log.info("Scheduled quiz forum midnight registered: batch=%s announcement_UTC=%s tag_UTC=%s quiz_UTC=%s",result["id"],datetime.fromtimestamp(FORUM_ANNOUNCE_AT,timezone.utc).isoformat(),datetime.fromtimestamp(FORUM_TAG_AT,timezone.utc).isoformat(),datetime.fromtimestamp(FORUM_START,timezone.utc).isoformat())
    return "forum_midnight_scheduled"

def api(path,owner,route,body):
    if route=="catalog":return catalog(path,owner)
    if route=="create":return create(path,owner,body)
    if route=="cancel":return cancel(path,owner,body.get("id"))
    if route=="detail":return detail(path,owner,body.get("id"))
    raise ValueError("طلب غير صالح.")
