"""Real authenticated offline HTTP tests for notebooks, including 100-page cap."""
import io
import json
import sqlite3
import subprocess
import tempfile
import threading
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit
from unittest.mock import patch
import httpx
from PIL import Image
from test_student_web import TOKEN,init_data,A,B
import notes_web as n
import student_web as w

def run():
    with tempfile.TemporaryDirectory() as tmp:
        path=tmp+"/db.sqlite"
        with sqlite3.connect(path) as db:n.install(db)
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if not n.handle_get(self,urlsplit(self.path).path):self.send_error(404)
            def do_POST(self):
                if not n.handle_post(self,urlsplit(self.path).path,TOKEN,path):self.send_error(404)
            def log_message(self,*args):pass
        srv=ThreadingHTTPServer(("127.0.0.1",0),Handler);thread=threading.Thread(target=srv.serve_forever,daemon=True);thread.start()
        try:
            with httpx.Client(base_url=f"http://127.0.0.1:{srv.server_port}",timeout=30,trust_env=False) as c:
                def req(action,payload=None,uid=A,raw=None):
                    return c.post("/api/notes/"+action,json=payload or {},headers={"X-Telegram-Init-Data":init_data(uid) if raw is None else raw})
                for p in ("/notes/","/notes/app.js","/notes/app.css"):assert c.get(p).status_code==200
                assert c.get("/quran/").status_code==404
                assert req("load",raw="").status_code==401
                assert req("load",raw=init_data(A).replace(str(A),str(B))).status_code==401
                assert req("load").json()=={"pages":[],"page":None}
                p=req("create").json()["page"];old=p.copy()
                p.update(title="ملاحظتي الدراسية",body="العربية والإنجليزية\nHello 🌟\n"+"س"*973,color="green",size="large")
                p["body"]=p["body"][:1000].ljust(1000,"س")
                saved=req("save",p).json()["page"]
                assert len(saved["body"])==1000 and saved["body"]==p["body"] and saved["color"]=="green"
                assert req("save",old).status_code==409
                too_long=dict(saved,body="🙂"*1001)
                assert req("save",too_long).status_code==400
                assert req("save",dict(saved,color="invalid")).status_code==400
                assert req("load",uid=B).json()=={"pages":[],"page":None}
                for action in ("open","save","copy","delete","preview","export"):
                    assert req(action,saved,uid=B).status_code==404,action
                assert req("search",{"query":"Hello"}).json()["matches"]==[saved["id"]]
                assert req("search",{"query":"Hello"},uid=B).json()["matches"]==[]
                dup=req("copy",saved).json()["page"]
                assert dup["id"]!=saved["id"] and dup["body"]==saved["body"] and dup["color"]==saved["color"]
                updated=req("save",dict(dup,body="نسخة مختلفة")).json()["page"]
                assert req("open",{"id":saved["id"]}).json()["page"]["body"]==saved["body"]
                assert req("load").json()["page"]["id"]==saved["id"]
                with patch.object(w,"reserve_export"):
                    r=req("preview",dict(saved,format="png"))
                    assert r.status_code==200,r.text[:200] if r.status_code!=200 else ""
                    with Image.open(io.BytesIO(r.content)) as im:assert im.format=="PNG" and im.width==900;im.verify()
                    with patch.object(n,"send_private") as send:
                        for fmt in ("pdf","png"):
                            r=req("export",dict(saved,format=fmt,uid=B))
                            assert r.status_code==200,r.text
                            args=send.call_args.args
                            assert args[1]==A and args[2].getvalue().startswith(b"%PDF" if fmt=="pdf" else b"\x89PNG")
                assert req("delete",updated).status_code==200
                for i in range(99):assert req("create").status_code==200,i
                assert len(req("load").json()["pages"])==100
                assert req("create").status_code==400 and req("copy",saved).status_code==400
                assert req("create",uid=B).status_code==200
                with sqlite3.connect(path) as db:
                    assert db.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
                    n.install(db)
                    assert len(n.listing(db,A))==100
                if __import__("shutil").which("node"):
                    subprocess.run(["node","test_notes_client.js",json.dumps({"base":str(c.base_url).rstrip("/"),"auth":init_data(10003)})],check=True)
                print("PASS authenticated private notebook, 100 pages and 1000 Unicode chars, copy/edit, last page, title/content search, PNG/PDF export, validation, revision and cross-account isolation")
        finally:srv.shutdown();srv.server_close();thread.join()
if __name__=="__main__":run()
