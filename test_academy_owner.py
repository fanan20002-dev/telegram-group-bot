"""Real isolated HTTP tests, signed synthetic Telegram accounts."""
import ast
import asyncio
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import sqlite3
import tempfile
import threading
from types import SimpleNamespace
from urllib.parse import urlsplit

import httpx
import academy_owner as a
import student_web as w
from test_student_web import TOKEN,A,B,init_data

@contextmanager
def academy_server():
    with tempfile.TemporaryDirectory() as d:
        path=d+"/academy.db"
        with sqlite3.connect(path) as db:a.install(db);a.install(db)
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if not w.handle_get(self,urlsplit(self.path).path):self.send_error(404)
            def do_POST(self):
                if not a.handle_post(self,urlsplit(self.path).path,path,A,TOKEN,base,w.verify_init_data,w.response):self.send_error(404)
            def log_message(self,*args):pass
        srv=ThreadingHTTPServer(("127.0.0.1",0),Handler);base="http://127.0.0.1:"+str(srv.server_port)
        t=threading.Thread(target=srv.serve_forever,daemon=True);t.start()
        try:yield base,path
        finally:srv.shutdown();srv.server_close();t.join()

def test_owner_authoring_http():
    with academy_server() as (base,path),httpx.Client(base_url=base,trust_env=False) as c:
        def req(action,uid=A,origin=base,raw=None,**data):
            return c.post("/api/academy-owner",headers={"Origin":origin,"X-Telegram-Init-Data":init_data(uid) if raw is None else raw},json={"action":action,**data})
        assert c.get("/academy-owner/").status_code==200
        assert "academy-owner" not in c.get("/apps/main.js").text
        assert req("catalog",raw="").status_code==401
        assert req("catalog",uid=B).status_code==403
        assert req("catalog",origin="https://attacker.example").status_code==403
        assert req("catalog",raw=init_data(A).replace(str(A),str(B))).status_code==401
        assert req("create_specialty",uid=B,name="غير مسموح").status_code==403
        cat=req("catalog").json()
        assert cat["status"]=="draft_only" and len(cat["specialties"])==21 and len(cat["levels"])==5
        assert cat["totals"]=={"courses":0,"chapters":0}
        sp=req("create_specialty",name="تخصص اختبار").json()["id"]
        assert req("create_specialty",name="تخصص اختبار").status_code==409
        course=req("create_course",specialty=sp,level="1",title="مادة اختبار",description="نبذة").json()["id"]
        assert req("courses",specialty=sp,level="2").json()["courses"]==[]
        row=req("courses",specialty=sp,level="1").json()["courses"][0];assert row["id"]==course
        assert req("create_course",specialty=sp,level="unknown",title="مادة").status_code==400
        assert req("delete_specialty",id=sp).status_code==409
        q=[{"question":"ما الإجابة؟","options":["أ","ب","ج"],"correct":1,"explanation":"شرح"}]
        body={"course":course,"title":"الفصل الأول","position":1,"seconds":30,"explanation":"شرح الفصل","exercise":"تمرين تدريبي","notes":"ملاحظة","source":"مصدر المالك","questions":q}
        out=req("create_chapter",**body).json()["chapter"]
        assert out["questions"]==q and out["rev"]==1
        assert req("chapter",uid=B,id=out["id"]).status_code==403
        assert req("delete_course",id=course,rev=1).status_code==409
        assert req("create_chapter",**body).status_code==409
        assert req("create_chapter",**dict(body,position=2,questions=[dict(q[0],correct=9)])).status_code==400
        assert req("create_chapter",**dict(body,position=2,questions=[dict(q[0],options=["أ","أ"])])).status_code==400
        assert req("update_chapter",**dict(body,id=out["id"],rev=2)).status_code==409
        saved=req("update_chapter",**dict(body,id=out["id"],rev=1,explanation="المحتوى المحدّث")).json()["chapter"]
        assert saved["rev"]==2
        assert req("chapter",id=out["id"]).json()["chapter"]["explanation"]=="المحتوى المحدّث"
        assert req("publish",id=out["id"]).status_code==400
        assert req("delete_chapter",id=out["id"],rev=1).status_code==409
        assert req("delete_chapter",id=out["id"],rev=2).status_code==200
        assert req("delete_course",id=course,rev=1).status_code==200
        assert req("delete_specialty",id=sp).status_code==200
        with sqlite3.connect(path) as db:
            a.install(db)
            assert db.execute("SELECT COUNT(*) FROM academy_specialties").fetchone()[0]==21
            assert db.execute("SELECT COUNT(*) FROM academy_chapters").fetchone()[0]==0

def test_owner_private_callback():
    tree=ast.parse(Path("bot.py").read_text());fn=next(x for x in tree.body if isinstance(x,ast.AsyncFunctionDef) and x.name=="_callback_impl")
    branch=next(x for x in fn.body if isinstance(x,ast.If) and ast.unparse(x.test)=="data == 'owner_academy_draft'")
    stub=ast.parse("async def invoke(update,q,uid,data):\n    pass\n").body[0];stub.body=[branch];ast.fix_missing_locations(stub)
    seen=[]
    async def answer(*args,**kw):seen.append("blocked")
    async def edit(*args,**kw):seen.append("owner")
    ns={"ChatType":SimpleNamespace(PRIVATE="private"),"is_owner":lambda u:u==A,"safe_callback_answer":answer,
        "InlineKeyboardMarkup":lambda x:x,"InlineKeyboardButton":lambda *a,**kw:(a,kw),
        "WebAppInfo":lambda **kw:kw,"admin_site":SimpleNamespace(base_url=lambda:"https://example.com")}
    exec(compile(ast.Module(body=[stub],type_ignores=[]),"fixture","exec"),ns)
    for uid,kind,cid,want in [(A,"group",-1,"blocked"),(B,"private",B,"blocked"),(A,"private",B,"blocked"),(A,"private",A,"owner")]:
        asyncio.run(ns["invoke"](SimpleNamespace(effective_chat=SimpleNamespace(type=kind,id=cid)),SimpleNamespace(edit_message_text=edit),uid,"owner_academy_draft"))
        assert seen[-1]==want
