"""Public audio player and authenticated last-surah bookmarks for Telegram.
All audio streams from the official MP3Quran CDN, not the bot host.
"""
from pathlib import Path
import json
import sqlite3
import time
from contextlib import closing
from quran_catalog import BASE,SOURCE,RECITER,SURAH_DATA
from student_web import verify_init_data,send as send_response

ROOT=Path(__file__).resolve().parent
ASSETS={"/quran":("quran_ui.html","text/html; charset=utf-8"),"/quran/":("quran_ui.html","text/html; charset=utf-8"),
        "/quran/app.css":("quran_ui.css","text/css; charset=utf-8"),"/quran/app.js":("quran_ui.js","application/javascript; charset=utf-8")}
def audio_url(n):return BASE+f"{n:03}.mp3"
def valid(n):return type(n) is int and 1<=n<=114
def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS tg_quran_last(uid INTEGER PRIMARY KEY,surah INTEGER NOT NULL,updated REAL NOT NULL)""")
    db.commit()
def read_last(db,uid):
    row=db.execute("SELECT surah FROM tg_quran_last WHERE uid=?",(uid,)).fetchone()
    return row[0] if row and valid(row[0]) else None
def save_last(db,uid,n):
    if valid(n):
        db.execute("INSERT INTO tg_quran_last(uid,surah,updated) VALUES(?,?,?) ON CONFLICT(uid) DO UPDATE SET surah=excluded.surah,updated=excluded.updated",(uid,n,time.time()))
        db.commit()
def raw_json(handler,status,data):
    send_response(handler,status,json.dumps(data,ensure_ascii=False).encode("utf-8"),"application/json; charset=utf-8")
def handle_get(handler,path):
    if path=="/quran/catalog.json":
        raw_json(handler,200,{"reciter":RECITER,"source":SOURCE,"base":BASE,"surahs":[{"id":n,"name":name} for n,name,_ in SURAH_DATA]});return True
    spec=ASSETS.get(path)
    if not spec:return False
    filename,ctype=spec
    try:content=(ROOT/filename).read_bytes()
    except OSError:raw_json(handler,503,{"error":"مشغل القرآن غير متاح حاليًا."});return True
    if ctype.startswith("text/html"):
        # Use a policy with direct media access to the verified source.
        handler.send_response(200);handler.send_header("Content-Type",ctype);handler.send_header("Content-Length",str(len(content)))
        handler.send_header("Cache-Control","no-store");handler.send_header("X-Content-Type-Options","nosniff");handler.send_header("Referrer-Policy","no-referrer")
        handler.send_header("Content-Security-Policy","default-src 'none'; script-src 'self' https://telegram.org; style-src 'self'; media-src https://cdn.mp3quran.net; connect-src 'self'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'self' https://web.telegram.org https://*.telegram.org; object-src 'none'; form-action 'none'")
        handler.end_headers()
        try:handler.wfile.write(content)
        except (BrokenPipeError,ConnectionResetError):pass
    else:send_response(handler,200,content,ctype)
    return True
def handle_post(handler,path,token,db_path):
    if not path.startswith("/api/quran/"):return False
    uid=verify_init_data(handler.headers.get("X-Telegram-Init-Data",""),token)
    if not uid:raw_json(handler,401,{"error":"افتح المشغل من زر البوت لحفظ آخر سورة."});return True
    if path not in ("/api/quran/last","/api/quran/save"):raw_json(handler,404,{"error":"غير متاح."});return True
    try:
        length=int(handler.headers.get("Content-Length","0"))
        if length<2 or length>2048:raw_json(handler,413,{"error":"طلب غير صالح."});return True
        if handler.headers.get("Content-Type","").split(";")[0].strip().lower()!="application/json":raw_json(handler,415,{"error":"صيغة غير صالحة."});return True
        body=json.loads(handler.rfile.read(length).decode("utf-8"))
        if not isinstance(body,dict):raw_json(handler,400,{"error":"طلب غير صالح."});return True
        with closing(sqlite3.connect(db_path,timeout=5)) as db:
            if path.endswith("/save"):
                n=body.get("surah")
                if not valid(n):raw_json(handler,400,{"error":"رقم السورة غير صالح."});return True
                save_last(db,uid,n)
            last=read_last(db,uid)
        raw_json(handler,200,{"surah":last})
    except (ValueError,UnicodeError):raw_json(handler,400,{"error":"طلب غير صالح."})
    except Exception:raw_json(handler,503,{"error":"تعذر حفظ آخر سورة حاليًا."})
    return True
