"""Private, persistent notebook. All data operations authenticate Telegram initData."""
from pathlib import Path
from contextlib import closing
import io
import json
import logging
import re
import sqlite3
import threading
import time
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo
import httpx
import usage_stats
import student_web as web
import student_art as art

BASE=Path(__file__).resolve().parent
MAX_PAGES=100
MAX_CHARS=1000
MAX_TITLE=70
COLORS={"navy":"#142F4C","black":"#252525","green":"#167653","blue":"#2858A5","red":"#A13D3D"}
SIZES={"small":23,"normal":27,"large":32}
ASSETS={"/notes":("notes_ui.html","text/html; charset=utf-8"),"/notes/":("notes_ui.html","text/html; charset=utf-8"),
        "/notes/app.css":("notes_ui.css","text/css; charset=utf-8"),"/notes/app.js":("notes_ui.js","application/javascript; charset=utf-8")}
RENDER=threading.BoundedSemaphore(1)
log=logging.getLogger("groupbot.notes")
Problem=web.Problem

def install(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS tg_private_notes(
      id TEXT PRIMARY KEY,uid INTEGER NOT NULL,title TEXT NOT NULL,body TEXT NOT NULL,
      color TEXT NOT NULL,size TEXT NOT NULL,created REAL NOT NULL,modified REAL NOT NULL,
      revision TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_private_notes_uid ON tg_private_notes(uid,created,id);
    CREATE TABLE IF NOT EXISTS tg_private_notes_last(uid INTEGER PRIMARY KEY,pid TEXT NOT NULL);
    """)
    db.commit()
def title_value(t):
    return web.text_field(t,MAX_TITLE).strip() or "ملاحظة"
def body_value(s):
    if not isinstance(s,str) or len(s)>MAX_CHARS or any(0xD800<=ord(c)<=0xDFFF for c in s):
        raise Problem(400,"الحد الأقصى ١٠٠٠ حرف لكل صفحة.")
    # Preserve all normal whitespace, emoji, punctuation and Arabic/English text.
    return s.replace("\r\n","\n").replace("\r","\n").replace("\x00","")
def item(db,uid,pid):
    if not isinstance(pid,str) or not re.fullmatch(r"[a-f0-9]{12}",pid):
        raise Problem(404,"الصفحة غير متاحة.")
    row=db.execute("SELECT id,title,body,color,size,created,modified,revision FROM tg_private_notes WHERE uid=? AND id=?",(uid,pid)).fetchone()
    if not row:raise Problem(404,"الصفحة غير متاحة.")
    return dict(zip(("id","title","body","color","size","created","modified","revision"),row))
def listing(db,uid):
    return [{"id":i,"title":t,"created":c,"modified":m} for i,t,c,m in db.execute(
        "SELECT id,title,created,modified FROM tg_private_notes WHERE uid=? ORDER BY created,id",(uid,))]
def last(db,uid,pid):
    db.execute("INSERT INTO tg_private_notes_last(uid,pid) VALUES(?,?) ON CONFLICT(uid) DO UPDATE SET pid=excluded.pid",(uid,pid))
def new(db,uid,source=None):
    rows=listing(db,uid)
    if len(rows)>=MAX_PAGES:raise Problem(400,"الحد الأقصى ١٠٠ صفحة. احذف صفحة قبل إنشاء أخرى.")
    names={r["title"] for r in rows};n=1
    while "ملاحظة "+str(n) in names:n+=1
    title=(source["title"]+" - نسخة")[:MAX_TITLE] if source else "ملاحظة "+str(n)
    pid=uuid.uuid4().hex[:12]
    now=time.time();revision=uuid.uuid4().hex
    db.execute("INSERT INTO tg_private_notes VALUES(?,?,?,?,?,?,?,?,?)",(pid,uid,title,source["body"] if source else "",source["color"] if source else "navy",source["size"] if source else "normal",now,now,revision))
    last(db,uid,pid)
    return item(db,uid,pid)
def operation(db,uid,action,payload):
    if not isinstance(payload,dict):raise Problem(400,"طلب غير صالح.")
    if action=="load":
        rows=listing(db,uid)
        saved=db.execute("SELECT pid FROM tg_private_notes_last WHERE uid=?",(uid,)).fetchone()
        pid=saved[0] if saved and any(r["id"]==saved[0] for r in rows) else (rows[0]["id"] if rows else None)
        return {"pages":rows,"page":item(db,uid,pid) if pid else None}
    if action=="search":
        query=payload.get("query","")
        if not isinstance(query,str) or len(query)>MAX_CHARS:raise Problem(400,"عبارة البحث غير صالحة.")
        q=query.strip().casefold()
        return {"matches":[pid for pid,title,body in db.execute("SELECT id,title,body FROM tg_private_notes WHERE uid=? ORDER BY created,id",(uid,)) if q in title.casefold() or q in body.casefold()]}
    if action not in ("open","create","save","copy","delete"):raise Problem(404,"الخدمة غير متاحة.")
    db.execute("BEGIN IMMEDIATE")
    try:
        if action=="create":page=new(db,uid)
        else:
            old=item(db,uid,payload.get("id"))
            if action=="open":
                last(db,uid,old["id"]);page=old
            else:
                web.check_revision(old["revision"],payload.get("revision"))
                if action=="copy":page=new(db,uid,old)
                elif action=="delete":
                    before=listing(db,uid);index=next(i for i,r in enumerate(before) if r["id"]==old["id"])
                    db.execute("DELETE FROM tg_private_notes WHERE uid=? AND id=?",(uid,old["id"]))
                    rows=listing(db,uid);page=item(db,uid,rows[min(index,len(rows)-1)]["id"]) if rows else None
                    if page:last(db,uid,page["id"])
                    else:db.execute("DELETE FROM tg_private_notes_last WHERE uid=?",(uid,))
                else:
                    title=title_value(payload.get("title",""));body=body_value(payload.get("body",""))
                    color=payload.get("color");size=payload.get("size")
                    if not isinstance(color,str) or color not in COLORS or not isinstance(size,str) or size not in SIZES:
                        raise Problem(400,"تنسيق الصفحة غير صالح.")
                    db.execute("UPDATE tg_private_notes SET title=?,body=?,color=?,size=?,modified=?,revision=? WHERE uid=? AND id=?",(title,body,color,size,time.time(),uuid.uuid4().hex,uid,old["id"]))
                    page=item(db,uid,old["id"]);last(db,uid,page["id"])
        result={"pages":listing(db,uid),"page":page};db.commit();return result
    except Exception:db.rollback();raise
def stamp(value):
    return datetime.fromtimestamp(value,ZoneInfo("Asia/Riyadh")).strftime("%Y-%m-%d  %H:%M")
def wrap_lines(text,font,width):
    # Wrap by measured shaped glyph widths, retaining line breaks and all nonblank text.
    from PIL import Image,ImageDraw
    d=ImageDraw.Draw(Image.new("RGB",(1,1)))
    lines=[]
    for raw in text.expandtabs(4).split("\n"):
        if not raw.strip():
            # Multiple blank lines remain in saved text; compact repeated blank lines on export.
            if not lines or lines[-1]!="":lines.append("")
            continue
        line=""
        for word in raw.split(" "):
            candidate=(line+" "+word if line else word)
            if d.textlength(candidate,font=font)<=width:line=candidate;continue
            if line:lines.append(line);line=""
            for ch in word:
                if line and d.textlength(line+ch,font=font)>width:lines.append(line);line=""
                line+=ch
        lines.append(line)
    return lines or [""]
def document(page,fmt):
    from PIL import Image,ImageDraw
    w=900;size=SIZES[page["size"]];f=art.font(size);gap=size+15
    lines=wrap_lines(page["body"],f,w-145)
    def draw_page(chunk,n,total,height):
        im,d=art.frame(w,height)
        d.rounded_rectangle((48,46,w-48,147),radius=18,fill=art.NAVY)
        art.fit(d,"دفتر ملاحظاتي",(60,49,w-60,91),28,"#F3D995")
        art.fit(d,page["title"],(60,93,w-60,143),40,"#FFFFFF")
        art.fit(d,"آخر تعديل: "+stamp(page["modified"]),(55,154,w-55,195),22,art.MUTED)
        for i,line in enumerate(chunk):
            y=215+i*gap
            d.line((65,y+gap-4,w-65,y+gap-4),fill="#DFE5EB",width=1)
            if line:d.text((w-70,y+2),line,font=f,fill=COLORS[page["color"]],anchor="rt")
        art.fit(d,f"{n} / {total}",(55,height-65,w-55,height-32),22,art.MUTED)
        return im
    out=io.BytesIO()
    if fmt=="png":
        h=max(1100,290+len(lines)*gap)
        im=draw_page(lines,1,1,h);im.save(out,"PNG",optimize=True);im.close()
        out.name="ملاحظتي.png";mime="image/png"
    else:
        per=max(1,(1230-290)//gap)
        chunks=[lines[i:i+per] for i in range(0,len(lines),per)];images=[]
        try:
            for i,chunk in enumerate(chunks):images.append(draw_page(chunk,i+1,len(chunks),1230))
            images[0].save(out,"PDF",save_all=True,append_images=images[1:],resolution=110)
        finally:
            for im in images:im.close()
        out.name="ملاحظتي.pdf";mime="application/pdf"
    out.seek(0);return out,mime
def send_private(token,uid,doc,mime):
    try:
        doc.seek(0)
        r=httpx.post(f"https://api.telegram.org/bot{token}/sendDocument",data={"chat_id":str(uid),"caption":"📒 نسخة محفوظة من ملاحظاتك الخاصة."},
            files={"document":(doc.name,doc,mime)},timeout=httpx.Timeout(35,connect=5))
        if r.status_code!=200 or not r.json().get("ok"):raise Problem(502,"تعذر إرسال الملف إلى الخاص. حاول مجددًا.")
    except (httpx.HTTPError,ValueError):raise Problem(502,"تعذر إرسال الملف إلى الخاص. حاول مجددًا.")
def handle_get(handler,path):
    spec=ASSETS.get(path)
    if not spec:return False
    name,ctype=spec
    try:body=(BASE/name).read_bytes()
    except OSError:web.response(handler,503,{"error":"دفتر الملاحظات غير متاح حاليًا."});return True
    web.send(handler,200,body,ctype);return True
def handle_post(handler,path,token,db_path):
    if not path.startswith("/api/notes/"):return False
    uid=web.verify_init_data(handler.headers.get("X-Telegram-Init-Data",""),token)
    if not uid:web.response(handler,401,{"error":"افتح دفتر الملاحظات من محادثتك الخاصة مع البوت."});return True
    try:
        length=int(handler.headers.get("Content-Length","0"))
        if not 2<=length<=web.LIMIT:raise Problem(413,"حجم الطلب غير صالح.")
        if handler.headers.get("Content-Type","").split(";")[0].strip().lower()!="application/json":raise Problem(415,"صيغة الطلب غير صالحة.")
        payload=json.loads(handler.rfile.read(length).decode("utf-8"))
        if not isinstance(payload,dict):raise Problem(400,"طلب غير صالح.")
        action=path[len("/api/notes/"):]
        if action=="load":
            usage_stats.visit(db_path,uid)
        with closing(sqlite3.connect(db_path,timeout=8)) as db:
            if action in ("preview","export"):
                page=item(db,uid,payload.get("id"));web.check_revision(page["revision"],payload.get("revision"))
            else:result=operation(db,uid,action,payload)
        if action in ("preview","export"):
            fmt=payload.get("format","png")
            if fmt not in ("png","pdf") or (action=="preview" and fmt!="png"):raise Problem(400,"صيغة الملف غير متاحة.")
            web.reserve_export(uid)
            if not RENDER.acquire(blocking=False):raise Problem(503,"يتم إعداد ملف آخر. حاول بعد قليل.")
            try:doc,mime=document(page,fmt)
            finally:RENDER.release()
            if action=="preview":web.send(handler,200,doc.getvalue(),mime)
            else:send_private(token,uid,doc,mime);web.response(handler,200,{"ok":True})
        else:web.response(handler,200,result)
    except Problem as exc:web.response(handler,exc.status,{"error":exc.message})
    except (ValueError,UnicodeError):web.response(handler,400,{"error":"بيانات الطلب غير صالحة."})
    except sqlite3.OperationalError:web.response(handler,503,{"error":"قاعدة البيانات مشغولة، حاول مجددًا."})
    except Exception as exc:
        log.error("Notebook request failed: %s",type(exc).__name__)
        web.response(handler,500,{"error":"تعذر تنفيذ الطلب، حاول مجددًا."})
    return True
