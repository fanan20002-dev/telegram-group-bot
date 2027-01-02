"""Authenticated Telegram student Mini App, sharing the bot's persistent SQLite data.
Only static assets are public. Every data operation validates Telegram initData
and derives the account ID from its signed user object, never request fields.
"""
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from functools import lru_cache
import gzip
import hashlib
import hmac
import json
import logging
import re
import sqlite3
import threading
import time
import unicodedata
import uuid
from zipfile import ZipFile, BadZipFile
import httpx
import usage_stats
import student_art
import arena_voice
import dir3_ratings

log=logging.getLogger("groupbot.student_web")
BASE=Path(__file__).resolve().parent
LIMIT=32768
MAX_PAGES=30
MAX_TEXT=70
AUTH_AGE=21600
RENDER_SLOTS=threading.BoundedSemaphore(2)
EXPORT_LOCK=threading.Lock()
EXPORT_TIMES={}
TRANSLATE=str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫،","01234567890123456789..")
TEXT_FIELDS=("name","major","level")
SUB_FIELDS=("name","lecture","discussion")
MASKS={"follow":28,"live":3,"homework":3}
ASSETS={
 "/academy-owner/":("academy_owner.html","text/html; charset=utf-8"),
 "/academy-owner/style.css":("academy_owner.css","text/css; charset=utf-8"),
 "/academy-owner/main.js":("academy_owner.js","application/javascript; charset=utf-8"),
 "/study/":("study_smart.html","text/html; charset=utf-8"),
 "/study/style.css":("study_smart.css","text/css; charset=utf-8"),
 "/study/engine.js":("study_smart_engine.js","application/javascript; charset=utf-8"),
 "/study/main.js":("study_smart.js","application/javascript; charset=utf-8"),
 "/study/sw.js":("study_smart_sw.js","application/javascript; charset=utf-8"),
 "/arena/quiz-score-v1.mp3":("quiz_score_v1.mp3","audio/mpeg"),
 "/arena/quiz-score-v2.mp3":("quiz_score_v2.mp3","audio/mpeg"),
 "/arena/applause-correct-v1.mp3":("quiz_applause_correct_v1.mp3","audio/mpeg"),
 "/arena/applause-win-v1.mp3":("quiz_applause_win_v1.mp3","audio/mpeg"),
 "/arena/quiz-hero-v1.svg":("quiz_hero_v1.svg","image/svg+xml"),
 "/colors/":("color_control.html","text/html; charset=utf-8"),
 "/colors/style.css":("color_control.css","text/css; charset=utf-8"),
 "/colors/main.js":("color_control.js","application/javascript; charset=utf-8"),
 "/colors/voice.js":("color_voice.js","application/javascript; charset=utf-8"),
 "/seal/":("seal.html","text/html; charset=utf-8"),
 "/seal/style.css":("seal.css","text/css; charset=utf-8"),
 "/seal/engine.js":("seal_engine.js","application/javascript; charset=utf-8"),
 "/seal/main.js":("seal.js","application/javascript; charset=utf-8"),
 "/seal/scene.js":("seal_3d.js","application/javascript; charset=utf-8"),
 "/seal/water.webp":("seal_water.webp","image/webp"),
 "/seal/ice.webp":("seal_ice.webp","image/webp"),
 "/lounge/":("arcade_lobby.html","text/html; charset=utf-8"),
 "/lounge/style.css":("arcade_lobby.css","text/css; charset=utf-8"),
 "/lounge/main.js":("arcade_lobby.js","application/javascript; charset=utf-8"),
 "/farm/":("farm.html","text/html; charset=utf-8"),
 "/farm/style.css":("farm.css","text/css; charset=utf-8"),
 "/farm/world.js":("farm_scene.js","application/javascript; charset=utf-8"),
 "/farm/main.js":("farm.js","application/javascript; charset=utf-8"),
 "/farm/tutorial.js":("farm_tutorial.js","application/javascript; charset=utf-8"),
 "/farm/guide/":("farm_guide.html","text/html; charset=utf-8"),
 "/farm/manual.pdf":("farm_manual.pdf","application/pdf"),
 "/farm/landscape.webp":("farm_landscape.webp","image/webp"),
 "/farm/grazing.webp":("farm_grazing.webp","image/webp"),
 "/farm/equipment.webp":("farm_equipment.webp","image/webp"),
 "/farm/animals.webp":("farm_animals.webp","image/webp"),
 "/farm/buildings.webp":("farm_buildings.webp","image/webp"),

 "/farm/audio/hen.mp3":("farm_hen.mp3","audio/mpeg"),
 "/farm/audio/sheep.mp3":("farm_sheep.mp3","audio/mpeg"),
 "/farm/audio/cow.mp3":("farm_cow.mp3","audio/mpeg"),
 "/farm/audio/goat.mp3":("farm_goat.mp3","audio/mpeg"),
 "/farm/audio/wind.mp3":("farm_wind.mp3","audio/mpeg"),
 "/farm/audio/tractor.mp3":("farm_tractor.mp3","audio/mpeg"),
 "/farm/audio/feeder.mp3":("farm_feeder.mp3","audio/mpeg"),
 "/farm/audio/gate.mp3":("farm_gate.mp3","audio/mpeg"),
 "/farm/audio/mill.mp3":("farm_mill.mp3","audio/mpeg"),
 "/farm/audio/oven.mp3":("farm_oven.mp3","audio/mpeg"),
 "/farm/audio/dairy.mp3":("farm_dairy.mp3","audio/mpeg"),
 "/farm/audio/wolf.mp3":("farm_wolf.mp3","audio/mpeg"),
 "/bank/":("bank.html","text/html; charset=utf-8"),
 "/bank/style.css":("bank.css","text/css; charset=utf-8"),
 "/bank/main.js":("bank.js","application/javascript; charset=utf-8"),
 "/bank/studio-live.webp":("bank_studio_live.webp","image/webp"),
 "/bank/studio.webp":("bank_studio.webp","image/webp"),
 "/ludo/":("ludo.html","text/html; charset=utf-8"),
 "/ludo/style.css":("ludo.css","text/css; charset=utf-8"),
 "/ludo/main.js":("ludo.js","application/javascript; charset=utf-8"),
 "/carrom/":("carrom.html","text/html; charset=utf-8"),
 "/carrom/style.css":("carrom.css","text/css; charset=utf-8"),
 "/carrom/voice.css":("carrom_voice.css","text/css; charset=utf-8"),
 "/carrom/voice.js":("carrom_voice.js","application/javascript; charset=utf-8"),
 "/carrom/main.js":("carrom.js","application/javascript; charset=utf-8"),
 "/pool/":("pool.html","text/html; charset=utf-8"),
 "/pool/style.css":("pool.css","text/css; charset=utf-8"),
 "/pool/main.js":("pool.js","application/javascript; charset=utf-8"),
 "/arena/":("arena.html","text/html; charset=utf-8"),
 "/arena/leaderboard.js":("arena_leaderboard.js","application/javascript; charset=utf-8"),
 "/arena/leaderboard.css":("arena_leaderboard.css","text/css; charset=utf-8"),
 "/arena/style.css":("arena.css","text/css; charset=utf-8"),
 "/arena/main.js":("arena.js","application/javascript; charset=utf-8"),
 "/arena/invite.js":("arena_invite.js","application/javascript; charset=utf-8"),
 "/arena/invite.css":("arena_invite.css","text/css; charset=utf-8"),
 "/arena/voice.js":("voice.js","application/javascript; charset=utf-8"),
 "/arena/stream.js":("voice_stream.js","application/javascript; charset=utf-8"),
 "/academic/":("academic_ui.html","text/html; charset=utf-8"),
 "/academic/style.css":("academic_ui.css","text/css; charset=utf-8"),
 "/academic/main.js":("academic_ui.js","application/javascript; charset=utf-8"),
 "/game-join/":("game_join.html","text/html; charset=utf-8"),
 "/game-join/main.js":("game_join.js","application/javascript; charset=utf-8"),
 "/apps/theme.css":("theme.css","text/css; charset=utf-8"),
 "/apps/":("hub.html","text/html; charset=utf-8"),
 "/dir3/":("dir3_reader.html","text/html; charset=utf-8"),
 "/dir3/style.css":("dir3_reader.css","text/css; charset=utf-8"),
 "/dir3/sections-210.json":("dir3_sections_interactive.json","application/json; charset=utf-8"),
 "/dir3/photos/dir3-civil-jeddah.webp":("dir3-civil-jeddah.webp","image/webp"),
 "/dir3/photos/dir3-civil-ahsa.webp":("dir3-civil-ahsa.webp","image/webp"),
 "/dir3/photos/dir3-civil-zubarah.webp":("dir3-civil-zubarah.webp","image/webp"),
 "/dir3/photos/dir3-civil-dilmun.webp":("dir3-civil-dilmun.webp","image/webp"),
 "/dir3/photos/dir3-civil-qalhat.webp":("dir3-civil-qalhat.webp","image/webp"),
 "/dir3/photos/dir3-civil-fez.webp":("dir3-civil-fez.webp","image/webp"),
 "/dir3/photos/dir3-civil-djenne.webp":("dir3-civil-djenne.webp","image/webp"),
 "/dir3/photos/dir3-civil-lamu.webp":("dir3-civil-lamu.webp","image/webp"),
 "/dir3/photos/dir3-civil-pompeii.webp":("dir3-civil-pompeii.webp","image/webp"),
 "/dir3/photos/dir3-civil-ostia.webp":("dir3-civil-ostia.webp","image/webp"),
 "/dir3/photos/dir3-civil-suzhou.webp":("dir3-civil-suzhou.webp","image/webp"),
 "/dir3/photos/dir3-civil-teotihuacan.webp":("dir3-civil-teotihuacan.webp","image/webp"),
 "/dir3/photos/dir3-civil-patan.webp":("dir3-civil-patan.webp","image/webp"),
 "/dir3/photos/dir3-civil-bukhara.webp":("dir3-civil-bukhara.webp","image/webp"),
 "/dir3/photos/dir3-civil-venice.webp":("dir3-civil-venice.webp","image/webp"),
 "/dir3/photos/dir3-civil-machupicchu.webp":("dir3-civil-machupicchu.webp","image/webp"),
 "/dir3/photos/dir3-civil-egypt.webp":("dir3-civil-egypt.webp","image/webp"),
 "/dir3/room-entry.js":("dir3_room_entry.js","application/javascript; charset=utf-8"),
 "/dir3/room.js":("dir3_room.js","application/javascript; charset=utf-8"),
 "/dir3/novels.js":("dir3_novels.js","application/javascript; charset=utf-8"),
 "/dir3/novels/catalog.json":("dir3_novel_catalog.json","application/json; charset=utf-8"),
 "/dir3/novels/text/paddy.json":("dir3-novel-text-paddy.json","application/json; charset=utf-8"),
 "/dir3/novels/text/reddy.json":("dir3-novel-text-reddy.json","application/json; charset=utf-8"),
 "/dir3/novels/text/bob.json":("dir3-novel-text-bob.json","application/json; charset=utf-8"),
 "/dir3/novels/text/porky.json":("dir3-novel-text-porky.json","application/json; charset=utf-8"),
 "/dir3/novels/text/blacky.json":("dir3-novel-text-blacky.json","application/json; charset=utf-8"),
 "/dir3/novels/text/peter.json":("dir3-novel-text-peter.json","application/json; charset=utf-8"),
 "/dir3/novels/pages/peter.json":("dir3-novel-pages-peter.json","application/json; charset=utf-8"),
 "/dir3/novels/text/alice.json":("dir3-novel-text-alice.json","application/json; charset=utf-8"),
 "/dir3/novels/pages/alice.json":("dir3-novel-pages-alice.json","application/json; charset=utf-8"),
 "/dir3/novels/text/danny.json":("dir3-novel-text-danny.json","application/json; charset=utf-8"),
 "/dir3/novels/pages/danny.json":("dir3-novel-pages-danny.json","application/json; charset=utf-8"),
 "/dir3/novels/text/littleprincess.json":("dir3-novel-text-littleprincess.json","application/json; charset=utf-8"),
 "/dir3/novels/pages/littleprincess.json":("dir3-novel-pages-littleprincess.json","application/json; charset=utf-8"),
 "/dir3/novels/text/pollyanna.json":("dir3-novel-text-pollyanna.json","application/json; charset=utf-8"),
 "/dir3/novels/pages/pollyanna.json":("dir3-novel-pages-pollyanna.json","application/json; charset=utf-8"),
 "/dir3/novels/text/jerry.json":("dir3-novel-text-jerry.json","application/json; charset=utf-8"),
 "/dir3/novels/pages/jerry.json":("dir3-novel-pages-jerry.json","application/json; charset=utf-8"),
 "/dir3/novels/text/persuasion.json":("dir3-novel-text-persuasion.json","application/json; charset=utf-8"),
 "/dir3/novels/text/buster.json":("dir3-novel-text-buster.json","application/json; charset=utf-8"),
 "/dir3/novels/pages/persuasion.json":("dir3-novel-pages-persuasion.json","application/json; charset=utf-8"),
 "/dir3/novels/pages/buster.json":("dir3-novel-pages-buster.json","application/json; charset=utf-8"),
 "/dir3/main.js":("dir3_reader.js","application/javascript; charset=utf-8"),
 "/apps/navigation.css":("app_navigation.css","text/css; charset=utf-8"),
 "/apps/navigation.js":("app_navigation.js","application/javascript; charset=utf-8"),
 "/apps/style.css":("hub.css","text/css; charset=utf-8"),
 "/apps/main.js":("hub.js","application/javascript; charset=utf-8"),
 "/student":("student_ui.html","text/html; charset=utf-8"),
 "/student/":("student_ui.html","text/html; charset=utf-8"),
 "/student/app.css":("student_ui.css","text/css; charset=utf-8"),
 "/student/app.js":("student_ui.js","application/javascript; charset=utf-8")
}

class Problem(Exception):
    def __init__(self,status,message):self.status=status;self.message=message;super().__init__(message)

def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS tg_student_gpa(
       uid INTEGER PRIMARY KEY, data TEXT NOT NULL, modified REAL NOT NULL
    )""")
    dir3_ratings.install(db)
    db.commit()

def verify_init_data(raw,token,now=None):
    """Telegram first-party bot-token HMAC. Reject duplicates and stale launch data."""
    if not isinstance(raw,str) or not raw or len(raw)>16384 or not token:return None
    try:
        parsed=parse_qsl(raw,keep_blank_values=True,strict_parsing=True,max_num_fields=50,encoding="utf-8",errors="strict")
        pairs=dict(parsed)
        if len(pairs)!=len(parsed):return None
        supplied=pairs.pop("hash","")
        if not re.fullmatch(r"[a-fA-F0-9]{64}",supplied):return None
        check="\n".join(f"{key}={value}" for key,value in sorted(pairs.items()))
        secret=hmac.new(b"WebAppData",token.encode("utf-8"),hashlib.sha256).digest()
        actual=hmac.new(secret,check.encode("utf-8"),hashlib.sha256).hexdigest()
        if not hmac.compare_digest(actual,supplied.lower()):return None
        age=(time.time() if now is None else now)-int(pairs.get("auth_date","0"))
        if not -60<=age<=AUTH_AGE:return None
        user=json.loads(pairs["user"]);uid=user.get("id")
        if type(uid) is not int or not 0<uid<2**63 or user.get("is_bot"):return None
        return uid
    except (ValueError,TypeError,KeyError,AttributeError,UnicodeError,OverflowError):return None

def empty_page():
    return {"name":"","major":"","level":"","subjects":[{"name":"","lecture":"","discussion":"","follow":0,"live":0,"homework":0} for _ in range(6)]}
def empty_courses():
    return [{"name":"","hours":"","score":""} for _ in range(6)]
def empty_terms():
    return [{"mode":"courses","gpa":"","hours":"","courses":empty_courses()} for _ in range(4)]
# Match the existing bot's five-point letter scale. Score bands are explicit in the UI.
SCORE_BANDS=((95,"A+","5"),(90,"A","4.75"),(85,"B+","4.5"),(80,"B","4"),(75,"C+","3.5"),(70,"C","3"),(65,"D+","2.5"),(60,"D","2"),(0,"F","1"))
def score_grade(score):
    if score=="":return None
    value=Decimal(score)
    return next((label,Decimal(points)) for minimum,label,points in SCORE_BANDS if value>=minimum)
def text_field(value,limit=MAX_TEXT):
    if not isinstance(value,str):raise Problem(400,"قيمة نصية غير صالحة.")
    if len(value)>limit:raise Problem(400,f"الحد الأقصى {limit} حرفًا في الخانة.")
    return "".join(c for c in value.replace("\n"," ").replace("\r"," ") if not unicodedata.category(c).startswith("C"))
def validate_page(raw):
    if not isinstance(raw,dict):raise Problem(400,"بيانات الجدول غير صحيحة.")
    result={k:text_field(raw.get(k,"")) for k in TEXT_FIELDS}
    subs=raw.get("subjects")
    if not isinstance(subs,list) or len(subs)!=6:raise Problem(400,"يجب أن يحتوي الجدول على ست مواد.")
    rows=[]
    for s in subs:
        if not isinstance(s,dict):raise Problem(400,"بيانات المادة غير صحيحة.")
        row={k:text_field(s.get(k,"")) for k in SUB_FIELDS}
        for k,bits in MASKS.items():
            v=s.get(k,0)
            if type(v) is not int or not 0<=v<(1<<bits):raise Problem(400,"قيمة الإنجاز غير صحيحة.")
            row[k]=v
        rows.append(row)
    result["subjects"]=rows
    return result
def valid_terms(raw):
    if not isinstance(raw,list) or len(raw)!=4:raise Problem(400,"يجب أن تحتوي الصفحة على أربعة فصول.")
    terms=[]
    for t in raw:
        if not isinstance(t,dict):raise Problem(400,"بيانات الفصل غير صحيحة.")
        grade=t.get("gpa","");hours=t.get("hours","")
        if not isinstance(grade,str) or not isinstance(hours,str):raise Problem(400,"المعدل والساعات يجب أن يكونا رقمين.")
        grade=grade.translate(TRANSLATE).strip();hours=hours.translate(TRANSLATE).strip()
        if grade and (not re.fullmatch(r"(?:[0-5](?:\.\d{0,6})?|\.\d{1,6})",grade) or not 0<=Decimal(grade)<=5):
            raise Problem(400,"المعدل الفصلي يجب أن يكون بين 0 و5.")
        if hours and (not re.fullmatch(r"\d{1,3}",hours) or not 1<=int(hours)<=200):
            raise Problem(400,"عدد الساعات يجب أن يكون عددًا صحيحًا من 1 إلى 200.")
        # Legacy saved semesters are retained in summary mode, without inventing course data.
        mode=t.get("mode","summary" if grade or hours else "courses")
        if mode not in ("courses","summary"):raise Problem(400,"طريقة حساب الفصل غير صالحة.")
        courses=t.get("courses",empty_courses())
        if not isinstance(courses,list) or len(courses)!=6:raise Problem(400,"يجب أن يحتوي كل فصل على ست مواد.")
        clean=[]
        for c in courses:
            if not isinstance(c,dict):raise Problem(400,"بيانات المادة غير صحيحة.")
            name=text_field(c.get("name",""))
            h=c.get("hours","");score=c.get("score","")
            if not isinstance(h,str) or not isinstance(score,str):raise Problem(400,"الساعات والدرجة يجب أن تكونا رقمين.")
            h=h.translate(TRANSLATE).strip();score=score.translate(TRANSLATE).strip()
            if h and (not re.fullmatch(r"\d{1,2}",h) or not 1<=int(h)<=30):
                raise Problem(400,"ساعات المادة يجب أن تكون من 1 إلى 30.")
            if score and (not re.fullmatch(r"(?:\d{1,3}(?:\.\d{0,2})?|\.\d{1,2})",score) or not 0<=Decimal(score)<=100):
                raise Problem(400,"درجة المادة يجب أن تكون من 0 إلى 100.")
            clean.append({"name":name,"hours":h,"score":score})
        terms.append({"mode":mode,"gpa":grade,"hours":hours,"courses":clean})
    return terms
def calc_terms(terms):
    total_h=0;total_p=Decimal(0);cumulative=[];semester=[];semester_hours=[];grades=[]
    def rounded(points,hours):
        return str((points/hours).quantize(Decimal(".01"),rounding=ROUND_HALF_UP)) if hours else None
    for t in terms:
        h=0;p=Decimal(0);labels=[]
        for c in t["courses"]:
            grade=score_grade(c["score"]);labels.append(grade[0] if grade else None)
            if t["mode"]=="courses" and grade is not None and c["hours"]:
                hours=int(c["hours"]);h+=hours;p+=grade[1]*hours
        if t["mode"]=="summary" and t["gpa"]!="" and t["hours"]!="":
            h=int(t["hours"]);p=Decimal(t["gpa"])*h
        semester.append(rounded(p,h));semester_hours.append(h);grades.append(labels)
        total_h+=h;total_p+=p
        cumulative.append(rounded(total_p,total_h) if h else None)
    return {"cumulative":cumulative,"semester":semester,"semester_hours":semester_hours,"grades":grades,"total_hours":total_h,"final":rounded(total_p,total_h)}
def encode(obj):return json.dumps(obj,ensure_ascii=False,separators=(",",":"))
def uid_page(db,uid,pid):
    if not isinstance(pid,str) or not re.fullmatch(r"[a-f0-9]{12}",pid):raise Problem(404,"الجدول غير متاح.")
    row=db.execute("SELECT title,data,modified FROM tg_student_pages WHERE id=? AND uid=?",(pid,uid)).fetchone()
    if not row:raise Problem(404,"الجدول غير متاح.")
    return {"id":pid,"title":row[0],"data":json.loads(row[1]),"revision":str(row[2])}
def list_pages(db,uid):
    return [{"id":p,"title":t} for p,t in db.execute("SELECT id,title FROM tg_student_pages WHERE uid=? ORDER BY modified DESC,id",(uid,))]
def get_gpa(db,uid):
    row=db.execute("SELECT data,modified FROM tg_student_gpa WHERE uid=?",(uid,)).fetchone()
    terms=valid_terms(json.loads(row[0])) if row else empty_terms()
    return {"terms":terms,"revision":str(row[1]) if row else "0","result":calc_terms(terms)}
def new_page(db,uid,title=None,data=None):
    used=list_pages(db,uid)
    if len(used)>=MAX_PAGES:raise Problem(400,"الحد الأقصى 30 جدولًا لكل طالب.")
    if title is None:
        n=len(used)+1;existing={x["title"] for x in used}
        while f"جدول {n}" in existing:n+=1
        title=f"جدول {n}"
    pid=uuid.uuid4().hex[:12];now=time.time()
    db.execute("INSERT INTO tg_student_pages(id,uid,created,modified,title,data) VALUES(?,?,?,?,?,?)",(pid,uid,now,now,title,encode(data if data is not None else empty_page())))
    return uid_page(db,uid,pid)
def check_revision(actual,expected):
    if not isinstance(expected,str) or actual!=expected:
        raise Problem(409,"تغيّرت البيانات في نافذة أخرى. أعد تحميل الصفحة قبل المتابعة.")
def operation(db,uid,action,body):
    if action=="daily":return daily_state(db,uid,body)
    """Mutations use short transactions and optimistic revision checking."""
    if not isinstance(body,dict):raise Problem(400,"طلب غير صالح.")
    if action=="load":return {"pages":list_pages(db,uid),"gpa":get_gpa(db,uid)}
    if action=="page":return {"page":uid_page(db,uid,body.get("id"))}
    if action not in {"create","copy","delete","save","save-gpa"}:raise Problem(404,"الخدمة غير موجودة.")
    db.execute("BEGIN IMMEDIATE")
    try:
        if action=="create":
            result={"page":new_page(db,uid),"pages":list_pages(db,uid)}
        elif action=="save-gpa":
            old=get_gpa(db,uid);check_revision(old["revision"],body.get("revision"))
            terms=valid_terms(body.get("terms"))
            db.execute("INSERT INTO tg_student_gpa(uid,data,modified) VALUES(?,?,?) ON CONFLICT(uid) DO UPDATE SET data=excluded.data,modified=excluded.modified",(uid,encode(terms),time.time()))
            result={"gpa":get_gpa(db,uid)}
        else:
            old=uid_page(db,uid,body.get("id"))
            check_revision(old["revision"],body.get("revision"))
            if action=="copy":
                result={"page":new_page(db,uid,(old["title"]+" - نسخة")[:MAX_TEXT],old["data"]),"pages":list_pages(db,uid)}
            elif action=="delete":
                db.execute("DELETE FROM tg_student_pages WHERE uid=? AND id=?",(uid,old["id"]))
                result={"pages":list_pages(db,uid)}
            else:
                title=text_field(body.get("title","")).strip() or "جدول"
                data=validate_page(body.get("data"))
                db.execute("UPDATE tg_student_pages SET title=?,data=?,modified=? WHERE uid=? AND id=?",(title,encode(data),time.time(),uid,old["id"]))
                result={"page":uid_page(db,uid,old["id"]),"pages":list_pages(db,uid)}
        db.commit();return result
    except Exception:db.rollback();raise

def export_image(db,uid,body):
    if body.get("kind")=="gpa":
        gpa=get_gpa(db,uid)
        return student_art.gpa_image(gpa["terms"],gpa["result"])
    if body.get("kind")=="study":
        page=uid_page(db,uid,body.get("id"))
        return student_art.tracker_image(page["data"],png=True)
    raise Problem(400,"نوع الصورة غير صالح.")
def reserve_export(uid):
    now=time.monotonic()
    with EXPORT_LOCK:
        for k,t in list(EXPORT_TIMES.items()):
            if now-t>120:EXPORT_TIMES.pop(k,None)
        if now-EXPORT_TIMES.get(uid,-1000)<3:raise Problem(429,"انتظر قليلًا قبل طلب صورة أخرى.")
        EXPORT_TIMES[uid]=now

def send_private_png(token,uid,photo):
    # Only the authenticated account's own private chat can receive its export.
    name=photo.name;photo.seek(0)
    try:
        r=httpx.post(f"https://api.telegram.org/bot{token}/sendDocument",data={"chat_id":str(uid),"caption":"صورتك المحفوظة من الخدمات الطلابية."},
            files={"document":(name,photo,"image/png")},timeout=httpx.Timeout(25.0,connect=5.0))
        if r.status_code!=200 or not r.json().get("ok"):raise Problem(502,"تعذر إرسال الصورة إلى محادثتك الخاصة مع البوت. حاول مجددًا.")
    except (httpx.HTTPError,ValueError):
        raise Problem(502,"تعذر إرسال الصورة إلى محادثتك الخاصة مع البوت. حاول مجددًا.")

# Only fixed public application CSS/JS and shared calendar readings use ETags
# and compression. Never use this path for authenticated JSON or images.
_PUBLIC_APP_ASSETS = frozenset({
    "/academy-owner/style.css", "/academy-owner/main.js",
    "/study/style.css", "/study/engine.js", "/study/main.js",
    "/apps/theme.css", "/apps/style.css", "/apps/main.js", "/apps/navigation.css", "/apps/navigation.js",
    "/student/app.css", "/student/app.js", "/academic/style.css", "/academic/main.js",
    "/dir3/style.css", "/dir3/main.js", "/dir3/sections-210.json", "/dir3/room-entry.js", "/dir3/room.js", "/dir3/novels.js", "/dir3/novels/catalog.json",
    "/dir3/novels/text/paddy.json", "/dir3/novels/text/reddy.json", "/dir3/novels/text/bob.json", "/dir3/novels/text/porky.json", "/dir3/novels/text/blacky.json",
    "/dir3/novels/text/peter.json", "/dir3/novels/pages/peter.json",
    "/dir3/novels/text/alice.json", "/dir3/novels/pages/alice.json",
    "/dir3/novels/text/danny.json", "/dir3/novels/pages/danny.json",
    "/dir3/novels/text/littleprincess.json", "/dir3/novels/pages/littleprincess.json",
    "/dir3/novels/text/pollyanna.json", "/dir3/novels/pages/pollyanna.json",
    "/dir3/novels/text/jerry.json", "/dir3/novels/pages/jerry.json",
    "/dir3/novels/text/persuasion.json", "/dir3/novels/pages/persuasion.json",
    "/dir3/novels/text/buster.json", "/dir3/novels/pages/buster.json",
})

def _app_asset(path):
    name, ctype = ASSETS[path]
    f = BASE / name
    stat = f.stat()
    return ctype, _app_asset_payload(name, stat.st_mtime_ns, stat.st_size)

@lru_cache(maxsize=len(_PUBLIC_APP_ASSETS) * 2)
def _app_asset_payload(name, _mtime_ns, _size):
    return _public_payload((BASE / name).read_bytes())

def _public_payload(raw):
    compressed = gzip.compress(raw, compresslevel=5, mtime=0)
    return tuple((data, '"' + hashlib.sha256(data).hexdigest() + '"') for data in (raw, compressed))

# Older Telegram WebViews can remain open across a deployment. Their novel
# JS validates a fixed set of IDs; a newer catalog would reject the WHOLE list.
# Version 1 was shared by multiple historical releases, so return the five
# books supported by every v1 reader. Fresh readers get the complete catalog.
_NOVEL_LEGACY_IDS = {
    "1": frozenset(("paddy", "reddy", "bob", "porky", "blacky")),
    "20261231-jerry": frozenset(("paddy", "reddy", "bob", "porky", "blacky", "peter", "alice", "danny", "littleprincess", "pollyanna", "jerry")),
    "20270101-persuasion": frozenset(("paddy", "reddy", "bob", "porky", "blacky", "peter", "alice", "danny", "littleprincess", "pollyanna", "jerry", "persuasion")),
}

@lru_cache(maxsize=6)
def _legacy_novel_catalog(version, _mtime_ns, _size):
    allowed = _NOVEL_LEGACY_IDS[version]
    rows = json.loads((BASE / "dir3_novel_catalog.json").read_text(encoding="utf-8"))
    return _public_payload(encode([row for row in rows if row["id"] in allowed]).encode("utf-8"))

# Fetch only the chosen chapter or typeset page. Keep the original whole-book
# URLs for older readers. The route always resolves through the static ASSETS
# allowlist, never through an arbitrary client-supplied filename.
@lru_cache(maxsize=4)
def _novel_parts(name, _mtime_ns, _size):
    return json.loads((BASE / name).read_text(encoding="utf-8"))

@lru_cache(maxsize=128)
def _novel_part_payload(name, mtime_ns, size, part):
    rows = _novel_parts(name, mtime_ns, size)
    if part == "index":
        value = [row[0] for row in rows]
    else:
        number = int(part)
        if not 1 <= number <= len(rows):
            return None
        value = rows[number - 1]
    return _public_payload(encode(value).encode("utf-8"))

def _serve_novel_part(handler, path):
    matched = re.fullmatch(r"/dir3/novels/(text|pages)/([a-z][a-z0-9-]{0,39})/(index|[1-9][0-9]{0,4})[.]json", path)
    if not matched:
        return False
    kind, book, part = matched.groups()
    if kind == "pages" and part == "index":
        return False
    spec = ASSETS.get(f"/dir3/novels/{kind}/{book}.json")
    if not spec:
        return False
    name, ctype = spec
    try:
        stat = (BASE / name).stat()
        payload = _novel_part_payload(name, stat.st_mtime_ns, stat.st_size, part)
    except (OSError, ValueError, IndexError, TypeError):
        response(handler, 503, {"error": "تعذّر تحميل هذا الجزء مؤقتًا."})
        return True
    if payload is None:
        return False
    _serve_public(handler, ctype, payload)
    return True

def _accepts_gzip(header):
    values = {}
    for field in header.split(","):
        coding, *options = field.lower().split(";")
        q = 1.0
        for option in options:
            name, _, value = option.strip().partition("=")
            if name == "q":
                try:
                    q = float(value)
                except ValueError:
                    q = 0.0
        values[coding.strip()] = 0 < q <= 1
    return values.get("gzip", values.get("*", False))

def _serve_public(handler, ctype, versions):
    gz = _accepts_gzip(handler.headers.get("Accept-Encoding", ""))
    content, etag = versions[gz]
    tags = handler.headers.get("If-None-Match", "").split(",")
    match = any(tag.strip().removeprefix("W/") in ("*", etag) for tag in tags)
    headers = {"Cache-Control": "public, no-cache", "Vary": "Accept-Encoding", "ETag": etag}
    if gz:
        headers["Content-Encoding"] = "gzip"
    send(handler, 304 if match else 200, b"" if match else content, ctype, extra=headers)

_public_data_lock = threading.Lock()
_public_data_cache = (None, None)

def _daily_app_data():
    import member_services as services
    import saudi_prayer as prayer
    global _public_data_cache
    # Read the day while holding the lock so a delayed request cannot replace
    # recently generated data with yesterday's entries at Riyadh midnight.
    with _public_data_lock:
        day = services.now_riyadh().date()
        if _public_data_cache[0] == day:
            return _public_data_cache[1]
        ramadan = services.student_services.ramadan(day)
        cities = {}
        for key, (name, _, _) in prayer.CITIES.items():
            times = prayer.timings(day, key, ramadan)
            cities[key] = [name, list(zip(prayer.NAMES, map(prayer.fmt, times)))]
        readings = [services.adhkar(k).split("\n\n")[1:] for k in ("morning", "evening")]
        payload = _public_payload(encode({"cities": cities, "readings": readings}).encode("utf-8"))
        _public_data_cache = (day, payload)
        return payload

def send(handler,status,content,ctype,extra=None):
    handler.send_response(status)
    handler.send_header("Content-Type",ctype)
    if status != 304:handler.send_header("Content-Length",str(len(content)))
    if not extra or "Cache-Control" not in extra:
        handler.send_header("Cache-Control", "public, max-age=31536000, immutable" if getattr(handler,"path","").split("?",1)[0] in ("/arena/quiz-score-v1.mp3","/arena/quiz-score-v2.mp3","/arena/applause-correct-v1.mp3","/arena/applause-win-v1.mp3","/arena/quiz-hero-v1.svg") and status==200 else "no-store, private, max-age=0")
    handler.send_header("X-Content-Type-Options","nosniff");handler.send_header("Referrer-Policy","no-referrer")
    if ctype.startswith("text/html"):
        ws = ""
        if getattr(handler,"path","").startswith(("/arena/","/colors/","/carrom/","/ludo/")):
            ws = " " + arena_voice.ORIGIN.replace("https://","wss://",1)
            handler.send_header("Permissions-Policy","microphone=(self), camera=()")
        media = " media-src 'self' blob: data:;" if getattr(handler,"path","").startswith("/bank/") else ""
        fonts = " font-src 'self';" if getattr(handler,"path","").split("?",1)[0] == "/dir3/" else ""
        worker = " worker-src 'self';" if getattr(handler,"path","").split("?",1)[0] == "/study/" else ""
        handler.send_header("Content-Security-Policy",f"default-src 'none'; script-src 'self' https://telegram.org; style-src 'self'; img-src 'self' blob: data:; connect-src 'self'{ws};{media}{fonts} base-uri 'none'; form-action 'none'; frame-ancestors 'self' https://web.telegram.org https://*.telegram.org; object-src 'none';{worker}")
    if extra:
        for name,value in extra.items():handler.send_header(name,value)
    handler.end_headers()
    try:handler.wfile.write(content)
    except (BrokenPipeError,ConnectionResetError):pass
def response(handler,status,data):send(handler,status,encode(data).encode("utf-8"),"application/json; charset=utf-8")
_NOVEL_BOUNDS = {"paddy": 52, "reddy": 56, "bob": 56, "porky": 56, "blacky": 80}

def handle_get(handler,path):
    # Retired game: old direct links return to the games lounge, not a cached board.
    if path in ("/hockey", "/hockey/"):
        handler.send_response(302)
        handler.send_header("Location", "/lounge/?mode=solo")
        handler.send_header("Cache-Control", "no-store")
        handler.send_header("Content-Length", "0")
        handler.end_headers()
        return True
    if path.startswith("/dir3/novels/") and _serve_novel_part(handler, path):
        return True
    if path.startswith("/dir3/novels/pages/") and path not in ("/dir3/novels/pages/peter.json", "/dir3/novels/pages/alice.json", "/dir3/novels/pages/danny.json", "/dir3/novels/pages/littleprincess.json", "/dir3/novels/pages/pollyanna.json", "/dir3/novels/pages/jerry.json", "/dir3/novels/pages/persuasion.json", "/dir3/novels/pages/buster.json"):
        match = re.fullmatch(r"/dir3/novels/pages/([a-z]{3,6})/([1-9][0-9]?)[.]webp", path)
        if not match:
            return False
        name, number = match.groups()
        if int(number) > _NOVEL_BOUNDS.get(name, 0):
            return False
        try:
            with ZipFile(BASE / f"dir3-novel-{name}.zip") as book:
                content = book.read(f"{number}.webp")
        except (OSError, BadZipFile, KeyError):
            response(handler, 503, {"error": "صفحة الرواية غير متاحة مؤقتًا."})
        else:
            send(handler, 200, content, "image/webp", extra={"Cache-Control": "public, max-age=604800"})
        return True
    if path=="/arena/voice":
        arena_voice.socket_handler(handler)
        return True
    if path.startswith("/apps/feed/"):return daily_feed(handler,path.split("/")[-1])
    if path=="/apps/data.json":
        _serve_public(handler, "application/json; charset=utf-8", _daily_app_data())
        return True
    if path == "/dir3/novels/catalog.json":
        query = dict(parse_qsl(urlsplit(getattr(handler, "path", "")).query))
        version = query.get("v")
        if version in _NOVEL_LEGACY_IDS:
            try:
                info = (BASE / "dir3_novel_catalog.json").stat()
                payload = _legacy_novel_catalog(version, info.st_mtime_ns, info.st_size)
            except (OSError, ValueError, KeyError):
                response(handler, 503, {"error": "المكتبة غير متاحة مؤقتًا."})
            else:
                _serve_public(handler, "application/json; charset=utf-8", payload)
            return True
    if path in _PUBLIC_APP_ASSETS:
        try:
            ctype, versions = _app_asset(path)
        except OSError:
            response(handler,503,{"error":"واجهة الطلاب غير متاحة."})
        else:
            _serve_public(handler, ctype, versions)
        return True
    spec=ASSETS.get(path)
    if not spec:return False
    name,ctype=spec
    try:content=(BASE/name).read_bytes()
    except OSError:
        return response(handler,503,{"error":"واجهة الطلاب غير متاحة."}) or True
    extra={"Content-Disposition":"inline; filename=mzrati-guide.pdf"} if path=="/farm/manual.pdf" else None
    if path.startswith("/dir3/photos/"):
        extra={"Cache-Control":"public, max-age=86400"}
    send(handler,200,content,ctype,extra=extra);return True

def handle_post(handler,path,token,db_path):
    if path == dir3_ratings.ROUTE:
        dir3_ratings.handle(handler, token, db_path, verify_init_data, response)
        return True
    if path=="/api/card-gallery":
        import os
        import card_gallery
        try:owner_id=int(os.getenv("OWNER_ID","0") or "0")
        except ValueError:owner_id=0
        card_gallery.handle(handler,token,db_path,owner_id)
        return True
    if not path.startswith("/api/student/"):return False
    uid=verify_init_data(handler.headers.get("X-Telegram-Init-Data",""),token)
    if not uid:
        response(handler,401,{"error":"افتح الصفحة من زر البوت في تيليجرام من جديد."});return True
    try:
        length=int(handler.headers.get("Content-Length","0"))
        if length<2 or length>LIMIT:raise Problem(413,"حجم الطلب غير صالح.")
        if handler.headers.get("Content-Type","").split(";")[0].strip().lower()!="application/json":raise Problem(415,"صيغة الطلب غير صالحة.")
        body=json.loads(handler.rfile.read(length).decode("utf-8"))
        if not isinstance(body,dict):raise Problem(400,"طلب غير صالح.")
        action=path[len("/api/student/"):]
        if action=="visit":
            ok=usage_stats.visit(db_path,uid)
            response(handler,200 if ok else 503,{"ok":ok})
            return True
        if action in ("load","daily"):
            usage_stats.visit(db_path,uid)
        # Independent connection per request, sharing the mounted bot database.
        db=sqlite3.connect(db_path,timeout=8)
        try:
            if action in ("preview","export"):
                if not RENDER_SLOTS.acquire(blocking=False):raise Problem(503,"يتم إعداد صور أخرى. حاول مجددًا بعد قليل.")
                try:photo=export_image(db,uid,body)
                finally:RENDER_SLOTS.release()
            else:
                result=operation(db,uid,action,body)
        finally:db.close()
        if action=="preview":send(handler,200,photo.getvalue(),"image/png")
        elif action=="export":
            reserve_export(uid)
            send_private_png(token,uid,photo)
            response(handler,200,{"ok":True})
        else:response(handler,200,result)
    except Problem as exc:response(handler,exc.status,{"error":exc.message})
    except (ValueError,UnicodeError,InvalidOperation):response(handler,400,{"error":"بيانات الطلب غير صالحة."})
    except sqlite3.OperationalError:response(handler,503,{"error":"قاعدة البيانات مشغولة. حاول الحفظ مجددًا."})
    except Exception as exc:
        # Never log request payload, student data, initData or token.
        log.error("Student Mini App operation failed: %s",type(exc).__name__)
        response(handler,500,{"error":"تعذر تنفيذ الطلب. حاول مجددًا."})
    return True

_daily_cache={}
_daily_lock=threading.Lock()

def daily_feed(handler,key):
    import saudi_prayer as prayer
    if key!='rates' and key not in prayer.CITIES:
        response(handler,404,{});return True
    with _daily_lock:
        until,data=_daily_cache.get(key,(0,None))
        refresh=until<time.monotonic()
        if refresh:_daily_cache[key]=(time.monotonic()+15,data)
    if refresh:
        try:
            if key=='rates':
                r=httpx.get('https://open.er-api.com/v6/latest/SAR',timeout=7)
                r.raise_for_status()
                payload=r.json()
                data=dict(rates=payload['rates'],stamp=payload['time_last_update_unix'])
                ttl=3600
            else:
                name,lat,lon=prayer.CITIES[key]
                r=httpx.get('https://api.open-meteo.com/v1/forecast',params=dict(latitude=lat,longitude=lon,current='temperature_2m,relative_humidity_2m,wind_speed_10m,weather_code',timezone='Asia/Riyadh'),timeout=7)
                r.raise_for_status()
                data=r.json()['current']
                ttl=900
            with _daily_lock:_daily_cache[key]=(time.monotonic()+ttl,data)
        except (httpx.HTTPError,ValueError,KeyError,TypeError):
            pass
    response(handler,200 if data else 503,data or {})
    return True

def daily_state(db,uid,body):
    from datetime import date
    day=body.get('day')
    if day!='quran':
        if not isinstance(day,str) or date.fromisoformat(day).isoformat()!=day:raise ValueError
    db.execute("CREATE TABLE IF NOT EXISTS daily_records(uid INTEGER,day TEXT,rev INTEGER,payload TEXT,PRIMARY KEY(uid,day))")
    if 'value' in body:
        value=body['value']
        if day=='quran':
            if type(value)!=int or not 0<=value<=604:raise ValueError
        elif not isinstance(value,list) or len(value)>60 or any(
            not isinstance(t,list) or len(t)!=2 or not isinstance(t[0],str) or not 1<=len(t[0])<=120 or type(t[1])!=bool for t in value):raise ValueError
        db.execute('BEGIN IMMEDIATE')
    row=db.execute('SELECT rev,payload FROM daily_records WHERE uid=? AND day=?',(uid,day)).fetchone()
    rev,data=(row[0],json.loads(row[1])) if row else (0,0 if day=='quran' else [])
    if 'value' in body:
        if body.get('rev')!=rev:raise Problem(409,"تغيّرت البيانات على جهاز آخر. أعد فتح الخدمة.")
        rev+=1
        data=value
        db.execute('INSERT OR REPLACE INTO daily_records VALUES(?,?,?,?)',(uid,day,rev,encode(data)))
        db.commit()
    return dict(rev=rev,value=data)
