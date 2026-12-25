"""Offline integration checks: fake Telegram transport, real SQLite, catalog and HTTP.
No real Telegram messages or audio downloads are made by this test.
"""
import asyncio
import io
import json
import sqlite3
import tempfile
import threading
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit
from types import SimpleNamespace as NS
import httpx
from PIL import Image
import test_member_services as common
import member_services as s
import quran_services as q
import quran_web as web
from quran_catalog import BASE,SURAH_DATA
from telegram.constants import ChatType
from telegram.error import BadRequest
from test_student_web import init_data,TOKEN,A,B

class Bot(common.Bot):
    username="test_bot"
    def __init__(self):
        super().__init__();self.audios=[];self.fail_audio=False
    @staticmethod
    def photo_bytes(raw):
        if hasattr(raw,"input_file_content"):raw=raw.input_file_content
        if not isinstance(raw,bytes):raw=raw.getvalue()
        with Image.open(io.BytesIO(raw)) as im:
            assert im.size==(1080,470);im.verify()
        return raw
    async def send_audio(self,chat_id,audio,title,performer,caption,reply_markup=None,**kw):
        if self.fail_audio:raise BadRequest("failed to get HTTP URL content")
        self.audios.append((chat_id,audio,title,performer,caption))
        msg=await self.send_message(chat_id,caption,reply_markup)
        msg.audio=NS(file_id="file-id-"+title)
        return msg
bot=Bot();ctx=NS(bot=bot,args=[])
I,E=common.I,common.E
def up(cid,uid,text="",data=None,mid=0):
    return NS(effective_chat=NS(id=cid,type=ChatType.PRIVATE if cid>0 else ChatType.SUPERGROUP),
              effective_user=NS(id=uid,is_bot=False),effective_message=NS(text=text,reply_to_message=None),
              callback_query=common.Query(data,mid) if data else None)
def view(cid,uid):
    row=q.db().execute("SELECT id FROM tg_quran_views WHERE cid=? AND uid=? ORDER BY last_used DESC LIMIT 1",(cid,uid)).fetchone()
    return q.get_view(row[0],cid)
async def click(cid,uid,v,action):
    u=up(cid,uid,data=q.cb(v,action),mid=v["mid"]);await s.callback(u,ctx);return u
async def run():
    assert len(SURAH_DATA)==114 and [n for n,_,_ in SURAH_DATA]==list(range(1,115))
    assert q.find_surah("سورة الكَهْف")==18 and q.find_surah("١١٤")==114 and q.find_surah("ياسين")==36
    assert q.find_surah("البقرة")==2 and q.find_surah("115") is None
    assert q.text_intent("قرآن الكريم")== (True,None) and q.text_intent("اليوم قرأت القرآن")== (False,None)
    assert sum(size<=q.URL_LIMIT for _,_,size in SURAH_DATA)==106
    assert any(b.callback_data=="svc:q:menu" for row in s.public_rows() for b in row)
    assert await s.handle_text(up(I,1,"القرآن الكريم"),ctx)
    a=view(I,1);assert (I,a["mid"]) in bot.photos and not bot.audios
    caption,mk=bot.messages[(I,a["mid"])]
    assert "ماهر المعيقلي" in caption
    assert len([b for row in mk.inline_keyboard for b in row if (b.callback_data or "").startswith("svc:q:v:"+a["id"]+":s") and b.callback_data.rsplit(":s",1)[-1].isdigit()])==12
    await click(I,1,a,"p9");text,markup=bot.messages[(I,a["mid"])]
    assert any("114. الناس"==b.text for row in markup.inline_keyboard for b in row)
    await click(I,1,a,"s114");assert q.read_last(1)==114 and "سورة الناس" in bot.messages[(I,a["mid"])][0]
    # Another member can select without modifying the original menu.
    await click(I,2,a,"s18");b=view(I,2)
    assert b["mid"]!=a["mid"] and "سورة الناس" in bot.messages[(I,a["mid"])][0]
    assert q.read_last(2)==18 and q.read_last(1)==114
    await click(I,2,b,"last");assert "الكهف" in bot.messages[(I,b["mid"])][0]
    await click(I,2,b,"a18");assert bot.audios[-1][1]==BASE+"018.mp3" and "ماهر المعيقلي" in bot.audios[-1][3]
    assert q.db().execute("SELECT file_id FROM tg_quran_audio WHERE surah=18").fetchone()[0].startswith("file-id")
    await q.send_audio(up(E,3),ctx,18);assert bot.audios[-1][1].startswith("file-id")
    total=len(bot.audios);await click(I,1,a,"s2");long_text,markup=bot.messages[(I,a["mid"])]
    assert "السورة طويلة" in long_text and any(b.url and "surah=2" in b.url for row in markup.inline_keyboard for b in row)
    await q.send_audio(up(I,1),ctx,2);assert len(bot.audios)==total
    # Failure to fetch native audio leaves a working official stream URL.
    bot.fail_audio=True;await q.send_audio(up(E,4),ctx,1)
    assert "استمع" in bot.messages[(E,bot.seq)][0]
    bot.fail_audio=False
    await q.command(up(5,5,"/quran"),NS(bot=bot,args=["الملك"]))
    private=view(5,5);_,markup=bot.messages[(5,private["mid"])]
    assert any(getattr(b,"web_app",None) and "surah=67" in b.web_app.url for row in markup.inline_keyboard for b in row)
    assert q.read_last(5)==67
    q1=await click(E,2,a,"s1");assert "قديمة" in q1.callback_query.answers[-1][0][0]
    common.locked.add(E);total=len(bot.messages);await s.handle_text(up(E,7,"قرآن"),ctx);assert len(bot.messages)==total
    s.install(s.CORE);assert q.read_last(1)==2 and q.read_last(5)==67
    assert q.db().execute("PRAGMA integrity_check").fetchone()[0]=="ok"
    print("PASS all 114 catalog entries, group/private menu, independent navigation, search, persistent bookmarks, audio URL/cache, large-surah fallback, permission checks, no automatic audio")
def http_checks():
    with tempfile.TemporaryDirectory() as d:
        path=d+"/q.db";db=sqlite3.connect(path);web.install(db);db.close()
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if not web.handle_get(self,urlsplit(self.path).path):self.send_error(404)
            def do_POST(self):
                if not web.handle_post(self,urlsplit(self.path).path,TOKEN,path):self.send_error(404)
            def log_message(self,*_):pass
        server=ThreadingHTTPServer(("127.0.0.1",0),Handler);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            with httpx.Client(base_url=f"http://127.0.0.1:{server.server_port}",trust_env=False,timeout=10) as c:
                r=c.get("/quran/");assert r.status_code==200 and "ماهر المعيقلي" in r.text and "media-src https://cdn.mp3quran.net" in r.headers["content-security-policy"]
                cat=c.get("/quran/catalog.json").json();assert len(cat["surahs"])==114 and cat["base"]==BASE
                assert c.get("/quran/app.js").status_code==200 and c.get("/quran/app.css").status_code==200
                def post(action,data,uid=None):
                    return c.post("/api/quran/"+action,json=data,headers={"X-Telegram-Init-Data":init_data(uid)} if uid else {})
                assert post("save",{"surah":18}).status_code==401
                assert post("save",{"surah":18,"uid":B},A).json()["surah"]==18
                assert post("last",{},B).json()["surah"] is None
                assert post("save",{"surah":115},A).status_code==400
                assert post("last",{},A).json()["surah"]==18
            print("PASS public direct streaming catalog and authenticated bookmark API")
        finally:server.shutdown();server.server_close();thread.join()
if __name__=="__main__":asyncio.run(run());http_checks()
