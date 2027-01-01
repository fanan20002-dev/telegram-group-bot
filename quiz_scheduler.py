"""Durable, owner-approved native Telegram quiz batches.

Only active internal groups with the actual owner as creator are eligible.
Network ambiguity stops a batch instead of automatically duplicating a poll.
"""
import asyncio
from contextlib import contextmanager, closing
from datetime import datetime, timezone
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
ACTIVE = ("active", "attention")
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
            "الأصوات غير مجهولة، وستُعلن أسماء أوائل ٥ مشاركين حسب الصواب ثم سرعة الإجابة.\n\n"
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
            job["next_at"]=db.execute("SELECT MIN(due_at) FROM scheduled_quiz_items WHERE job_id=? AND status='queued'",(job["id"],)).fetchone()[0]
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
        if db.execute("SELECT 1 FROM scheduled_quiz_jobs WHERE chat_id=? AND status IN ('active','attention')",(chat,)).fetchone():
            raise ValueError("لهذا القروب جدولة قائمة؛ أوقفها أولًا.")
        if db.execute("SELECT COUNT(*) FROM scheduled_quiz_jobs WHERE status IN ('active','attention')").fetchone()[0]>=8:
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
            item=dict(r);item["question"]="استدعاء الأعضاء" if r["position"]==-2 else ("إعلان المسابقة" if r["position"]==-1 else ("النتائج" if r["position"]==len(qs) else qs[r["position"]]["question"]));items.append(item)
        return {"title":job["title"],"status":job["status"],"items":items,"leaders":[{"day":n+1,"top":leaders(db,ident,n)} for n in range(job["days"])]}

def cancel(path,owner,ident):
    if not isinstance(ident,str) or len(ident)!=36:raise ValueError("معرّف الاختبار غير صالح.")
    with connection(path,True) as db:
        row=db.execute("SELECT owner_id,status,chat_id FROM scheduled_quiz_jobs WHERE id=?",(ident,)).fetchone()
        if not row or row["owner_id"]!=owner or not db.execute("SELECT 1 FROM external_group_control WHERE chat_id=? AND is_external=0",(row["chat_id"],)).fetchone():raise PermissionError
        if row["status"] in ACTIVE:
            db.execute("UPDATE scheduled_quiz_jobs SET status='cancelled' WHERE id=?",(ident,))
            db.execute("UPDATE scheduled_quiz_items SET status='cancelled' WHERE job_id=? AND status='queued'",(ident,))
        return {"ok":True}

def recover(path):
    # A prior process may have sent a poll just before interruption. No retry.
    with connection(path,True) as db:
        db.execute("""UPDATE scheduled_quiz_jobs SET status='attention' WHERE status='active' AND id IN
            (SELECT job_id FROM scheduled_quiz_items WHERE status='sending')""")
        db.execute("UPDATE scheduled_quiz_items SET status='uncertain',error='لم يتأكد الإرسال قبل توقف الخدمة' WHERE status='sending'")

def claim(path,owner,now):
    with connection(path) as db:
        if not db.execute("""SELECT 1 FROM scheduled_quiz_items i JOIN scheduled_quiz_jobs j ON j.id=i.job_id
            WHERE i.status='queued' AND j.status='active' AND i.due_at<=? LIMIT 1""",(now,)).fetchone():return None
    with connection(path,True) as db:
        row=db.execute("""SELECT i.*,j.owner_id,j.chat_id,j.title,j.questions,j.interval_sec,j.status job_status,a.caption custom_caption,a.photo custom_photo
            FROM scheduled_quiz_items i JOIN scheduled_quiz_jobs j ON j.id=i.job_id LEFT JOIN scheduled_quiz_announcements a ON a.job_id=j.id
            WHERE i.status='queued' AND j.status='active' AND i.due_at<=?
            ORDER BY i.due_at,i.job_id,i.occurrence,i.position LIMIT 1""",(now,)).fetchone()
        if not row:return None
        key=(row["job_id"],row["occurrence"],row["position"])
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

def finish(path,item,status,now,error="",poll_id=None,message_id=None,retry=None):
    key=(item["job_id"],item["occurrence"],item["position"])
    with connection(path,True) as db:
        job=db.execute("SELECT status FROM scheduled_quiz_jobs WHERE id=?",(item["job_id"],)).fetchone()
        if not job:return
        if retry is not None:
            # RetryAfter means Telegram explicitly refused this request.
            if job[0]!="active":status="cancelled";retry=None
            else:
                db.execute("UPDATE scheduled_quiz_items SET status='queued',due_at=?,error='' WHERE job_id=? AND occurrence=? AND position=? AND status='sending'",(now+retry,*key))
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
                ORDER BY occurrence,position LIMIT 1""",(item["job_id"],)).fetchone()
            if following:
                # Ensure actual sends are separated, even if an earlier request was delayed.
                qcount=len(json.loads(item["questions"]))
                # End-of-quiz ranking waits for the poll's closure and late update grace.
                delay=item["interval_sec"]+(5 if following["position"]==qcount else 0)
                # A result announcement need not delay the next day's planned start.
                if item["position"]==qcount:delay=5
                if item["position"]==-2:delay=0
                due=max(following["due_at"],now+delay)
                db.execute("UPDATE scheduled_quiz_items SET due_at=? WHERE job_id=? AND occurrence=? AND position=?",
                           (due,item["job_id"],following["occurrence"],following["position"]))
            else:db.execute("UPDATE scheduled_quiz_jobs SET status='complete' WHERE id=?",(item["job_id"],))

def leaders(db,job,occurrence):
    return [dict(r) for r in db.execute("""SELECT name,SUM(correct) score,SUM(CASE WHEN correct=1 THEN elapsed_ms ELSE 0 END) speed
        FROM scheduled_quiz_votes WHERE job_id=? AND occurrence=?
        GROUP BY user_id ORDER BY score DESC,speed ASC,user_id ASC LIMIT 5""",(job,occurrence))]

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

async def send_one(path,bot,owner,now=None):
    from telegram.error import RetryAfter, BadRequest, Forbidden
    now=int(time.time() if now is None else now)
    item=claim(path,owner,now)
    if not item:return False
    # Verify actual creator before each publication; do not expose outside groups.
    try:
        member=await bot.get_chat_member(item["chat_id"],owner)
        if getattr(member,"status","")!="creator":
            finish(path,item,"failed",now,"تعذر إثبات ملكية القروب");return False
    except RetryAfter as exc:
        delay=exc.retry_after
        if hasattr(delay,"total_seconds"):delay=delay.total_seconds()
        if item["position"]==-2:
            finish(path,item,"partial",now,"تعذر التاق بسبب حد تيليجرام");return False
        finish(path,item,"queued",now,retry=max(1,int(delay)+1));return False
    except Exception:
        finish(path,item,"failed",now,"تعذر التحقق من الصلاحيات");return False
    if not still_active(path,item,owner):
        finish(path,item,"cancelled",now);return False
    qs=json.loads(item["questions"])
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
            if item["position"]==-1:
                message_text=announcement_text(item["title"],len(qs),item["interval_sec"])
            else:
                with connection(path) as conn:
                    top=leaders(conn,item["job_id"],item["occurrence"])
                message_text=f"🏆 نتائج مسابقة {item['title']} 🏆\n\n"
                if top:
                    message_text+="\n".join(f"{n}. {r['name']} — {r['score']}/{len(qs)}" for n,r in enumerate(top,1))
                    message_text+="\n\n🎉 مبروك للأوائل وشكرًا لجميع المشاركين."
                else:message_text+="لم تُسجّل أي إجابات للمسابقة."
            if item["position"]==-1 and item.get("custom_photo")=="forum_midnight_announcement.jpg":
                caption=html.escape(item["custom_caption"])
                caption=re.sub(r"\*\*([^*]+)\*\*",r"<b>\1</b>",caption)
                with open(announcement_asset_path(path,item["custom_photo"]),"rb") as photo:
                    message=await bot.send_photo(chat_id=item["chat_id"],photo=photo,caption=caption,parse_mode="HTML")
            else:
                message=await bot.send_message(chat_id=item["chat_id"],text=message_text)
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

async def worker(app,path,owner):
    # Only startup/replacement recovery; all claimed sends belong to this single worker.
    recover(path)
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
        top=leaders(conn,batch,0)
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
        if row:return "forum_midnight_already_"+row["status"]
    if now+5>FORUM_ANNOUNCE_AT:return "forum_announcement_window_expired"
    try:
        result=create(path,owner,{"request_id":key,"chat":str(chat),"title":"تحدّي الأبطال | مسابقة ثقافية",
            "questions":preset(),"interval":30,"days":1,"start_at":FORUM_START,"announcement":True},now,
            approved_announcement=approved,announcement_at=FORUM_ANNOUNCE_AT,tag_at=FORUM_TAG_AT)
    except (ValueError,PermissionError,sqlite3.Error):return "forum_midnight_blocked"
    log.info("Scheduled quiz forum midnight registered: batch=%s announcement_UTC=%s tag_UTC=%s quiz_UTC=%s",result["id"],datetime.fromtimestamp(FORUM_ANNOUNCE_AT,timezone.utc).isoformat(),datetime.fromtimestamp(FORUM_TAG_AT,timezone.utc).isoformat(),datetime.fromtimestamp(FORUM_START,timezone.utc).isoformat())
    return "forum_midnight_scheduled"

def api(path,owner,route,body):
    if route=="catalog":return catalog(path,owner)
    if route=="create":return create(path,owner,body)
    if route=="cancel":return cancel(path,owner,body.get("id"))
    if route=="detail":return detail(path,owner,body.get("id"))
    raise ValueError("طلب غير صالح.")
