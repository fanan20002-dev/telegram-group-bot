"""Offline HTTP security, persistence and calculation tests for the student Mini App."""
import hashlib
import hmac
import io
import json
import sqlite3
import tempfile
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlencode, urlsplit
from unittest.mock import patch
import httpx
from PIL import Image
import student_web as w

TOKEN="123456:OFFLINE_TEST_TOKEN"
A=10001;B=10002
def init_data(uid,stamp=None,extra=None):
    data={"auth_date":str(int(time.time()) if stamp is None else stamp),"query_id":"test",
          "user":json.dumps({"id":uid,"first_name":"Test"},separators=(",",":"))}
    if extra:data.update(extra)
    check="\n".join(f"{k}={v}" for k,v in sorted(data.items()))
    secret=hmac.new(b"WebAppData",TOKEN.encode(),hashlib.sha256).digest()
    data["hash"]=hmac.new(secret,check.encode(),hashlib.sha256).hexdigest()
    return urlencode(data)
def init_db(path):
    db=sqlite3.connect(path)
    # Existing bot schema from student_services.py: migration must preserve its pages.
    db.execute("""CREATE TABLE tg_student_pages(id TEXT PRIMARY KEY,uid INTEGER NOT NULL,created REAL NOT NULL,modified REAL NOT NULL,title TEXT NOT NULL,data TEXT NOT NULL)""")
    p=w.empty_page();p["name"]="محمد";p["subjects"][0]["name"]="المحاسبة";p["subjects"][0]["follow"]=1<<27
    db.execute("INSERT INTO tg_student_pages VALUES(?,?,?,?,?,?)",("0"*12,A,1.0,1.0,"جدول محفوظ",w.encode(p)))
    w.install(db);db.close()
@contextmanager
def server():
    with tempfile.TemporaryDirectory() as d:
        db_path=d+"/bot.db";init_db(db_path)
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if not w.handle_get(self,urlsplit(self.path).path):self.send_error(404)
            def do_POST(self):
                if not w.handle_post(self,urlsplit(self.path).path,TOKEN,db_path):self.send_error(404)
            def log_message(self,*_):pass
        srv=ThreadingHTTPServer(("127.0.0.1",0),Handler);t=threading.Thread(target=srv.serve_forever,daemon=True);t.start()
        try:yield "http://127.0.0.1:"+str(srv.server_port),db_path
        finally:srv.shutdown();srv.server_close();t.join()
def run():
    with server() as (base,path),httpx.Client(base_url=base,timeout=15,trust_env=False) as c:
        def req(action,body={},uid=A,raw=None):
            return c.post("/api/student/"+action,json=body,headers={"X-Telegram-Init-Data":init_data(uid) if raw is None else raw})
        r=c.get("/student/?tab=study");assert r.status_code==200 and "جدول متابعة الأعمال" in r.text and "محمد" not in r.text
        assert r.headers["cache-control"].startswith("no-store") and "https://telegram.org" in r.headers["content-security-policy"]
        quiz=c.get("/bank/?room=test")
        assert quiz.status_code==200
        assert "media-src 'self' blob: data:;" in quiz.headers["content-security-policy"]
        assert "media-src" not in r.headers["content-security-policy"]
        assert c.get("/arena/quiz-score-v2.mp3").headers["content-type"]=="audio/mpeg"
        assert c.get("/student/app.js").status_code==200 and c.get("/student/app.css").status_code==200
        assert c.get("/student/../../bot.py").status_code==404
        assert req("load",raw="").status_code==401
        assert req("load",raw=init_data(A).replace("10001","10002")).status_code==401
        assert req("load",raw=init_data(A,int(time.time())-w.AUTH_AGE-2)).status_code==401
        assert req("load",raw=init_data(A)+"&auth_date=0").status_code==401
        assert req("load",raw=init_data(A,extra={"signature":"sign"})).status_code==200
        load=req("load").json();assert len(load["pages"])==1 and not req("load",uid=B).json()["pages"]
        assert req("load",{"uid":A},uid=B).json()["pages"]==[]
        pid="0"*12;page=req("page",{"id":pid}).json()["page"]
        assert page["data"]["name"]=="محمد" and page["data"]["subjects"][0]["follow"]==1<<27
        for action,body in [
            ("page",{"id":pid}),("save",page),("copy",page),("delete",page),
            ("preview",{"id":pid,"kind":"study"}),("export",{"id":pid,"kind":"study"})]:
            assert req(action,body,uid=B).status_code==404,(action,req(action,body,uid=B).text)
        page["data"]["subjects"][0]["discussion"]="الاثنين"
        page["data"]["subjects"][0]["follow"]|=1
        saved=req("save",page).json()["page"];assert saved["data"]["subjects"][0]["follow"]==(1<<27)|1
        assert req("save",page).status_code==409
        duplicate=req("copy",{"id":pid,"revision":saved["revision"]}).json()["page"]
        assert duplicate["data"]==saved["data"] and duplicate["id"]!=pid
        duplicate["data"]["name"]="نسخة مستحدثة";assert req("save",duplicate).status_code==200
        assert req("page",{"id":pid}).json()["page"]["data"]["name"]=="محمد"
        r=req("preview",{"kind":"study","id":pid});assert r.status_code==200
        with Image.open(io.BytesIO(r.content)) as im:assert im.size==(1800,1180) and im.format=="PNG"
        with patch.object(w,"send_private_png") as send:
            assert req("export",{"kind":"study","id":pid,"uid":B}).status_code==200
            assert send.call_args.args[1]==A
        terms=[{"gpa":g,"hours":h} for g,h in [("4.50","15"),("4.80","18"),("4.90","16"),("5.00","15")]]
        gpa=req("save-gpa",{"terms":terms,"revision":"0"}).json()["gpa"]
        assert {k:gpa["result"][k] for k in ("cumulative","total_hours","final")}=={"cumulative":["4.50","4.66","4.74","4.80"],"total_hours":64,"final":"4.80"}
        assert req("load",uid=B).json()["gpa"]["result"]["final"] is None
        assert req("save-gpa",{"terms":terms,"revision":"0"}).status_code==409
        terms[0]["gpa"]="3.50";terms[0]["hours"]="15";terms[2]["gpa"]="";terms[3]["hours"]=""
        gpa=req("save-gpa",{"terms":terms,"revision":gpa["revision"]}).json()["gpa"]
        assert gpa["result"]["final"]=="4.21" and gpa["result"]["total_hours"]==33
        assert gpa["terms"][3]["gpa"]=="5.00"
        terms[0]["gpa"]="5.1";assert req("save-gpa",{"terms":terms,"revision":gpa["revision"]}).status_code==400
        assert req("load").json()["gpa"]==gpa
        r=req("preview",{"kind":"gpa"});assert r.status_code==200
        with Image.open(io.BytesIO(r.content)) as im:assert im.size==(1200,980) and im.format=="PNG"
        # Load a literal old-version SQLite row, not just a new API request.
        with sqlite3.connect(path) as db:
            legacy=[{"gpa":"4.25","hours":"12"}]+[{"gpa":"","hours":""} for _ in range(3)]
            db.execute("INSERT INTO tg_student_gpa VALUES(?,?,?)",(B,w.encode(legacy),123.0))
        old=req("load",uid=B).json()["gpa"]
        assert old["terms"][0]["mode"]=="summary" and old["result"]["final"]=="4.25"
        assert all(len(t["courses"])==6 for t in old["terms"])
        assert old["revision"]=="123.0"
        with sqlite3.connect(path) as db:
            assert json.loads(db.execute("SELECT data FROM tg_student_gpa WHERE uid=?",(B,)).fetchone()[0])==legacy
            db.execute("DELETE FROM tg_student_gpa WHERE uid=?",(B,))
        # New course fields + backward-compatible summary GPA. Legacy grades retained.
        assert all(t["mode"]=="summary" and len(t["courses"])==6 for t in gpa["terms"])
        terms=w.empty_terms()
        for i,t in enumerate(terms):assert len(t["courses"])==6
        terms[0]["courses"][:4]=[{"name":"محاسبة","hours":"٣","score":"٩٥"},{"name":"إدارة","hours":"2","score":"80"},{"name":"حاسب","hours":"1","score":"59"},{"name":"لغة","hours":"","score":"100"}]
        terms[1]["courses"][:2]=[{"name":"رياضيات","hours":"3","score":"90"},{"name":"إحصاء","hours":"1","score":"85"}]
        terms[2].update(mode="summary",gpa="4.50",hours="3")
        gpa=req("save-gpa",{"terms":terms,"revision":gpa["revision"]}).json()["gpa"]
        result=gpa["result"]
        assert result["semester"]==["4.00","4.69","4.50",None],result
        assert result["semester_hours"]==[6,4,3,0]
        assert result["cumulative"]==["4.00","4.28","4.33",None]
        assert result["final"]=="4.33" and result["total_hours"]==13
        assert result["grades"][0]==["A+","B","F","A+",None,None]
        assert req("load").json()["gpa"]==gpa
        assert req("load",uid=B).json()["gpa"]["terms"]==w.empty_terms()
        terms=gpa["terms"]
        for invalid in ("100.01","-1","NaN"):
            terms[0]["courses"][0]["score"]=invalid
            assert req("save-gpa",{"terms":terms,"revision":gpa["revision"]}).status_code==400
        terms[0]["courses"][0]["score"]="95"
        terms[0]["courses"].pop()
        assert req("save-gpa",{"terms":terms,"revision":gpa["revision"]}).status_code==400
        r=req("preview",{"kind":"gpa"});assert r.status_code==200
        with Image.open(io.BytesIO(r.content)) as im:assert im.size==(1200,1890) and im.format=="PNG"
        assert req("load").json()["gpa"]["result"]["final"]=="4.33"
        with sqlite3.connect(path) as db:
            assert db.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
            assert db.execute("SELECT count(*) FROM tg_student_gpa WHERE uid=?",(A,)).fetchone()[0]==1  # gitleaks:allow
        print("PASS signed authentication, stale/tampered/duplicate requests, cross-account isolation, old data, optimistic concurrency, autosave persistence, exact weighted GPA, PNG preview and authenticated private export")
if __name__=="__main__":run()
