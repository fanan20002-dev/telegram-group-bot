from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from types import SimpleNamespace as S
from urllib.parse import urlencode
import asyncio
import hashlib
import hmac
import json
import time

import httpx
import pytest
import group_memory as gm

GID=-1001234567890
OTHER=-1005678901234
GROUP=str(GID)
OWNER=3
MEMBER=4
LEFT=5
TOKEN="123456:test-group-memory"


def test_suggestions_and_protected_source():
    assert gm.suggest("مراجعة الإحصاء للفصل الثاني","foo.pdf","document")[:2]==("مراجعة الإحصاء للفصل الثاني","مراجعات")
    msg=S(has_protected_content=True,chat=S())
    assert gm.saved_content(msg) is None
    msg=S(has_protected_content=False,chat=S(has_protected_content=True))
    assert gm.saved_content(msg) is None
    assert gm.role({"status":"restricted","is_member":True})=="member"
    assert not gm.role({"status":"left"}) and not gm.role({"status":"kicked"})


def init_data(uid):
    pairs={"user":json.dumps({"id":uid}),"auth_date":str(int(time.time()))}
    message="\n".join(f"{k}={v}" for k,v in sorted(pairs.items()))
    key=hmac.new(b"WebAppData",TOKEN.encode(),hashlib.sha256).digest()
    pairs["hash"]=hmac.new(key,message.encode(),hashlib.sha256).hexdigest()
    return urlencode(pairs)


@pytest.fixture
def miniapp(tmp_path,monkeypatch):
    path=tmp_path/"bot.db"
    roles={(GID,OWNER):"administrator",(GID,MEMBER):"member",(GID,LEFT):"left",(OTHER,OWNER):"administrator"}
    sent=[]
    with closing(gm.connection(path)) as conn:
        gm.install(conn)
        conn.execute("SELECT 1")
        with conn:
            gm.bind_group(conn,GID,"الملتقى",OWNER)
            gm.bind_group(conn,GID,"الملتقى",MEMBER)
            gm.bind_group(conn,GID,"الملتقى",LEFT)
            gm.bind_group(conn,OTHER,"قروب آخر",OWNER)
        with conn:
            main,_,_=gm.add_item(conn,GID,12,MEMBER,("document","telegram-ref","unique-doc","الإحصاء.pdf","مراجعة الإحصاء"),False)
        with conn:
            duplicate=gm.add_item(conn,GID,13,MEMBER,("document","new-ref","unique-doc","same.pdf","مراجعة"),False)
        assert duplicate==(main,"pending",True)
        with conn:
            second,_,_=gm.add_item(conn,GID,14,OWNER,("text","","pin","", "منشور آخر"),True)
    def fake_api(client,token,method,**fields):
        assert token==TOKEN
        if method=="getChatMember":
            return {"status":roles.get((fields["chat_id"],fields["user_id"]),"left")}
        sent.append((method,fields))
        return {}
    monkeypatch.setattr(gm,"api",fake_api)
    monkeypatch.setattr(gm.web,"reserve_export",lambda uid:None)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):assert gm.handle_get(self,self.path)
        def do_POST(self):assert gm.handle_post(self,self.path,TOKEN,path)
    with ThreadingHTTPServer(("127.0.0.1",0),Handler) as server:
        thread=Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            yield (f"http://127.0.0.1:{server.server_port}",roles,sent,main,second)
        finally:
            server.shutdown()
            thread.join(3)


def test_signed_flow_and_group_isolation(miniapp):
    base,roles,sent,main,second=miniapp
    with httpx.Client(base_url=base,trust_env=False) as client:
        def req(action,authenticated_uid,**fields):
            payload={} if action=="groups" else {"group":GROUP}
            payload.update(fields)
            return client.post("/api/memory/"+action,json=payload,headers={"X-Telegram-Init-Data":init_data(authenticated_uid)})
        assert client.get("/memory/").status_code==200
        assert "Content-Security-Policy" in client.get("/memory/").headers
        assert client.get("/memory/app.js").status_code==200
        assert client.post("/api/memory/list",json={"group":GROUP}).status_code==401
        assert req("groups",LEFT).json()=={"groups":[]}
        assert req("list",LEFT).status_code==403
        assert req("list",MEMBER,pending=True).json()["items"]==[]
        assert req("open",MEMBER,id=main).status_code==404
        assert req("file",MEMBER,id=main).status_code==404
        assert req("approve",MEMBER,id=main).status_code==403
        assert req("open",OWNER,id=main,group=str(OTHER)).status_code==404
        assert req("list",OWNER,pending=True).json()["pending"]==2
        for ident,title,category in ((main,"مراجعة الإحصاء","مراجعات"),(second,"مثبّت مهم","عام")):
            assert req("approve",OWNER,id=ident,title=title,category=category,tags="مهم").status_code==200
        assert req("pin",OWNER,id=main).status_code==200
        assert [i["id"] for i in req("list",MEMBER).json()["items"]]==[main,second]
        view=req("list",MEMBER,query="احصاء",category="مراجعات").json()
        assert view["total"]==1 and "fid" not in view["items"][0]
        detail=req("open",MEMBER,id=main).json()["item"]
        assert detail["original"].endswith("/12") and "fid" not in detail
        assert req("file",MEMBER,id=main).status_code==200
        assert sent==[("sendDocument",{"chat_id":MEMBER,"document":"telegram-ref","caption":"📚 مراجعة الإحصاء","protect_content":True})]
        roles[(GID,MEMBER)]="left"
        assert req("open",MEMBER,id=main,uid=OWNER).status_code==403
        assert req("file",MEMBER,id=main).status_code==403
        assert req("delete",OWNER,id=main).status_code==200
        assert req("open",OWNER,id=main).status_code==404


def test_telegram_reply_to_capture(tmp_path):
    dbpath=tmp_path/"memory.db"
    with closing(gm.connection(dbpath)) as conn:gm.install(conn)
    replies=[]
    class Msg:
        sender_chat=None
        reply_to_message=S(chat=S(id=GID),message_id=42,text="نموذج التدريب",caption=None,
            photo=None,document=None,has_protected_content=False)
        async def reply_text(self,text,**kwargs):replies.append((text,kwargs))
    class Bot:
        id=99
        username="example_bot"
        async def get_chat_member(self,gid,uid):
            return S(to_dict=lambda:{"status":"administrator"})
        async def get_chat(self,gid):return S(has_protected_content=False)
    update=S(effective_message=Msg(),effective_chat=S(id=GID,title="الملتقى",type="supergroup"),effective_user=S(id=OWNER,is_bot=False))
    asyncio.run(gm.group_command(update,S(bot=Bot()),dbpath,True))
    assert "اعتماد" in replies[-1][0]
    assert replies[-1][1]["reply_markup"].inline_keyboard[0][0].url=="https://t.me/example_bot?start=memory_1001234567890_1"
    with closing(gm.connection(dbpath)) as db:
        row=db.execute("SELECT * FROM memory_items").fetchone()
        assert row["state"]=="pending" and row["category"]=="نماذج"
