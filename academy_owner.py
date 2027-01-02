"""Owner-only draft authoring for Durr Academy. No publication endpoint."""
from contextlib import closing
import json
import logging
import sqlite3
import time
import uuid
import re
from threading import BoundedSemaphore

LOG=logging.getLogger("groupbot.academy")
SLOTS=BoundedSemaphore(2)
LEVELS={"1":"المستوى الأول","2":"المستوى الثاني","3":"المستوى الثالث","practice":"التدريب التطبيقي","graduation":"التخرج"}
# Titles previously supplied by the owner; course mappings are intentionally empty.
SPECIALTIES=("عام ومشترك","إدارة الأعمال","الإدارة العامة","المحاسبة المهنية","المالية","المصرفية والتأمين",
"التسويق والمبيعات","إدارة وتنظيم الموارد البشرية","السكرتارية التنفيذية","إدارة المستودعات وسلاسل الإمداد",
"الابتكار وريادة الأعمال","السياحة والسفر","الضيافة والفندقة","إدارة المطاعم","تقنية المعلومات",
"علوم الحاسب وتحليل البيانات","الذكاء الاصطناعي وعلوم البيانات","تحليل وتصميم نظم المعلومات الحاسوبية",
"تطوير تطبيقات الويب","أمن الفضاء السيبراني","شبكات الحاسب")

class Problem(Exception):
    def __init__(self,code,message):self.code=code;super().__init__(message)

def install(db):
    db.execute("CREATE TABLE IF NOT EXISTS academy_meta(key TEXT PRIMARY KEY,value TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS academy_specialties(id TEXT PRIMARY KEY,name TEXT NOT NULL UNIQUE)")
    db.execute("""CREATE TABLE IF NOT EXISTS academy_courses(
        id TEXT PRIMARY KEY,specialty TEXT NOT NULL,level TEXT NOT NULL,title TEXT NOT NULL,description TEXT NOT NULL DEFAULT '',
        rev INTEGER NOT NULL DEFAULT 1,UNIQUE(specialty,level,title),
        FOREIGN KEY(specialty) REFERENCES academy_specialties(id) ON DELETE RESTRICT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS academy_chapters(
        id TEXT PRIMARY KEY,course TEXT NOT NULL,position INTEGER NOT NULL,title TEXT NOT NULL,
        explanation TEXT NOT NULL DEFAULT '',exercise TEXT NOT NULL DEFAULT '',notes TEXT NOT NULL DEFAULT '',
        source TEXT NOT NULL DEFAULT '',questions TEXT NOT NULL DEFAULT '[]',seconds INTEGER NOT NULL DEFAULT 30,
        rev INTEGER NOT NULL DEFAULT 1,updated_at INTEGER NOT NULL,UNIQUE(course,position),
        FOREIGN KEY(course) REFERENCES academy_courses(id) ON DELETE RESTRICT)""")
    db.execute("CREATE INDEX IF NOT EXISTS academy_course_scope ON academy_courses(specialty,level)")
    db.execute("CREATE INDEX IF NOT EXISTS academy_chapter_scope ON academy_chapters(course,position)")
    if not db.execute("SELECT 1 FROM academy_meta WHERE key='initial_specialties'").fetchone():
        for name in SPECIALTIES:
            db.execute("INSERT OR IGNORE INTO academy_specialties VALUES(?,?)",(uuid.uuid4().hex,name))
        db.execute("INSERT INTO academy_meta VALUES('initial_specialties','owner-supplied-titles')")
    db.commit()

def txt(value,limit,required=False):
    if not isinstance(value,str) or len(value)>limit or "\x00" in value:
        raise Problem(400,"النص غير صالح أو يتجاوز الحد المسموح.")
    result=value.strip()
    if required and not result:raise Problem(400,"أكمل الحقول المطلوبة.")
    return result

def ident(value):
    if not isinstance(value,str) or not re.fullmatch(r"[0-9a-f]{32}",value):raise Problem(400,"معرّف غير صالح.")
    return value

def integer(value,lo,hi):
    if type(value) is not int or not lo<=value<=hi:raise Problem(400,"رقم غير صالح.")
    return value

def questions(raw):
    if not isinstance(raw,list) or len(raw)>100:raise Problem(400,"الحد الأقصى ١٠٠ سؤال لكل فصل.")
    out=[]
    for q in raw:
        if not isinstance(q,dict):raise Problem(400,"صيغة السؤال غير صحيحة.")
        options=q.get("options")
        if not isinstance(options,list) or not 2<=len(options)<=5:raise Problem(400,"كل سؤال يحتاج من خيارين إلى خمسة.")
        options=[txt(x,250,True) for x in options]
        if len(set(options))!=len(options):raise Problem(400,"لا تكرر خيارات السؤال.")
        out.append({"question":txt(q.get("question"),500,True),"options":options,"correct":integer(q.get("correct"),0,len(options)-1),
            "explanation":txt(q.get("explanation",""),1200)})
    return out

def row(db,table,key):
    res=db.execute(f"SELECT * FROM {table} WHERE id=?",(ident(key),)).fetchone()
    if res is None:raise Problem(404,"العنصر غير موجود.")
    return res

def require_revision(r,body):
    if integer(body.get("rev"),1,2**31-1)!=r["rev"]:raise Problem(409,"تم تعديل العنصر من جلسة أخرى؛ أعد تحميله أولًا.")

def catalog(db):
    return {"specialties":[dict(r) for r in db.execute("""SELECT s.id,s.name,COUNT(c.id) courses FROM academy_specialties s LEFT JOIN academy_courses c ON c.specialty=s.id GROUP BY s.id ORDER BY s.name""")],
        "levels":LEVELS,"totals":{"courses":db.execute("SELECT COUNT(*) FROM academy_courses").fetchone()[0],
        "chapters":db.execute("SELECT COUNT(*) FROM academy_chapters").fetchone()[0]},"status":"draft_only"}

def courses(db,b):
    sp=ident(b.get("specialty"))
    lv=b.get("level")
    if lv is not None and (not isinstance(lv,str) or lv not in LEVELS):raise Problem(400,"المستوى غير صالح.")
    row(db,"academy_specialties",sp)
    args=(sp,lv) if lv else (sp,)
    where="c.specialty=?"+(" AND c.level=?" if lv else "")
    return [dict(r) for r in db.execute(f"""SELECT c.id,c.specialty,c.level,c.title,c.description,c.rev,COUNT(ch.id) chapters
        FROM academy_courses c LEFT JOIN academy_chapters ch ON ch.course=c.id
        WHERE {where} GROUP BY c.id ORDER BY c.title LIMIT 500""",args)]

def chapter_list(db,b):
    course=ident(b.get("course"));row(db,"academy_courses",course)
    return [dict(r) for r in db.execute("""SELECT id,course,position,title,rev,updated_at FROM academy_chapters
        WHERE course=? ORDER BY position""",(course,))]

def chapter(db,key):
    r=dict(row(db,"academy_chapters",key));r["questions"]=json.loads(r["questions"]);return r

def operation(db,b):
    action=b.get("action")
    if action=="catalog":return catalog(db)
    if action=="courses":return {"courses":courses(db,b)}
    if action=="chapters":return {"chapters":chapter_list(db,b)}
    if action=="chapter":return {"chapter":chapter(db,b.get("id"))}
    if action=="create_specialty":
        if db.execute("SELECT COUNT(*) FROM academy_specialties").fetchone()[0]>=100:raise Problem(400,"الحد الأقصى للتخصصات ١٠٠.")
        key=uuid.uuid4().hex
        db.execute("INSERT INTO academy_specialties VALUES(?,?)",(key,txt(b.get("name"),100,True)));return {"id":key}
    if action=="rename_specialty":
        r=row(db,"academy_specialties",b.get("id"))
        db.execute("UPDATE academy_specialties SET name=? WHERE id=?",(txt(b.get("name"),100,True),r["id"]));return {"id":r["id"]}
    if action=="delete_specialty":
        r=row(db,"academy_specialties",b.get("id"))
        if db.execute("SELECT 1 FROM academy_courses WHERE specialty=?",(r["id"],)).fetchone():raise Problem(409,"لا يمكن حذف تخصص يحتوي مواد؛ احذف المواد أولًا.")
        db.execute("DELETE FROM academy_specialties WHERE id=?",(r["id"],));return {}
    if action in ("create_course","update_course"):
        sp=ident(b.get("specialty"));row(db,"academy_specialties",sp);lv=b.get("level")
        if not isinstance(lv,str) or lv not in LEVELS:raise Problem(400,"المستوى غير صالح.")
        title=txt(b.get("title"),140,True);description=txt(b.get("description",""),2500)
        if action=="create_course":
            if db.execute("SELECT COUNT(*) FROM academy_courses WHERE specialty=? AND level=?",(sp,lv)).fetchone()[0]>=100:raise Problem(400,"بلغ هذا القسم الحد الأقصى للمواد.")
            key=uuid.uuid4().hex;db.execute("INSERT INTO academy_courses(id,specialty,level,title,description) VALUES(?,?,?,?,?)",(key,sp,lv,title,description))
        else:
            r=row(db,"academy_courses",b.get("id"));require_revision(r,b);key=r["id"]
            # Prevent accidental moving of a populated course to another specialty/level.
            if (sp,lv)!=(r["specialty"],r["level"]):raise Problem(400,"لا يمكن تغيير مسار مادة موجودة.")
            db.execute("UPDATE academy_courses SET title=?,description=?,rev=rev+1 WHERE id=?",(title,description,key))
        return {"id":key}
    if action=="delete_course":
        r=row(db,"academy_courses",b.get("id"));require_revision(r,b)
        if db.execute("SELECT 1 FROM academy_chapters WHERE course=?",(r["id"],)).fetchone():raise Problem(409,"احذف فصول المادة أولًا.")
        db.execute("DELETE FROM academy_courses WHERE id=?",(r["id"],));return {}
    if action in ("create_chapter","update_chapter"):
        course=ident(b.get("course"));row(db,"academy_courses",course)
        pos=integer(b.get("position"),1,60);title=txt(b.get("title"),140,True)
        fields=(pos,title,txt(b.get("explanation",""),24000),txt(b.get("exercise",""),16000),
          txt(b.get("notes",""),12000),txt(b.get("source",""),3000),
          json.dumps(questions(b.get("questions",[])),ensure_ascii=False,separators=(",",":")),integer(b.get("seconds",30),10,180),int(time.time()))
        if action=="create_chapter":
            key=uuid.uuid4().hex
            db.execute("""INSERT INTO academy_chapters(id,course,position,title,explanation,exercise,notes,source,questions,seconds,updated_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?)""",(key,course,*fields))
        else:
            r=row(db,"academy_chapters",b.get("id"));require_revision(r,b);key=r["id"]
            if r["course"]!=course:raise Problem(400,"لا يمكن نقل فصل إلى مادة أخرى.")
            db.execute("""UPDATE academy_chapters SET position=?,title=?,explanation=?,exercise=?,notes=?,source=?,questions=?,seconds=?,updated_at=?,rev=rev+1 WHERE id=?""",(*fields,key))
        return {"chapter":chapter(db,key)}
    if action=="delete_chapter":
        r=row(db,"academy_chapters",b.get("id"));require_revision(r,b)
        db.execute("DELETE FROM academy_chapters WHERE id=?",(r["id"],));return {}
    raise Problem(400,"عملية غير معروفة.")

def handle_post(h,path,db_path,owner,token,base_url,verify,respond):
    if path!="/api/academy-owner":return False
    def reply(code,data):respond(h,code,data)
    # No anonymous/catalog data at all. No public release endpoint.
    if h.headers.get("Origin","")!=base_url or h.headers.get_content_type()!="application/json":
        h.close_connection=True;reply(403,{"error":"الطلب غير مصرح."});return True
    uid=verify(h.headers.get("X-Telegram-Init-Data",""),token)
    if not uid:
        h.close_connection=True;reply(401,{"error":"افتح الأكاديمية من خاص البوت لتسجيل الدخول."});return True
    if not owner or uid!=owner:
        h.close_connection=True;reply(403,{"error":"أكاديمية درع قيد الإعداد؛ الوصول للمالك الأساسي فقط."});return True
    try:
        length=int(h.headers.get("Content-Length","0"))
        if not 1<=length<=750000:raise Problem(413,"حجم الطلب غير مناسب.")
        body=json.loads(h.rfile.read(length))
        if not isinstance(body,dict):raise Problem(400,"طلب غير صالح.")
    except (ValueError,TypeError,UnicodeError,Problem) as exc:
        h.close_connection=True;reply(exc.code if isinstance(exc,Problem) else 400,{"error":str(exc) if isinstance(exc,Problem) else "طلب غير صالح."});return True
    if not SLOTS.acquire(blocking=False):
        reply(429,{"error":"هناك حفظ جارٍ؛ أعد المحاولة."});return True
    try:
        with closing(sqlite3.connect(db_path,timeout=2)) as db:
            db.row_factory=sqlite3.Row;db.execute("PRAGMA foreign_keys=ON")
            if (body.get("action") if isinstance(body.get("action"),str) else "") not in ("catalog","courses","chapters","chapter"):
                db.execute("BEGIN IMMEDIATE")
            result=operation(db,body);db.commit()
        reply(200,{"ok":True,**result})
    except Problem as exc:reply(exc.code,{"error":str(exc)})
    except sqlite3.IntegrityError:reply(409,{"error":"الاسم أو رقم الفصل موجود بالفعل، أو العنصر مرتبط ببيانات."})
    except (sqlite3.Error,ValueError,TypeError):
        LOG.warning("Academy draft request could not complete")
        reply(503,{"error":"تعذر إكمال العملية مؤقتًا."})
    finally:SLOTS.release()
    return True
