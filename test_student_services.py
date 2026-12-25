"""Offline integration test: fake Telegram transport, real SQLite and real images."""
import asyncio
import io
import json
from datetime import date,datetime,timedelta
from decimal import Decimal
from types import SimpleNamespace as NS
from PIL import Image
import test_member_services as common
import member_services as s
import student_services as st
import saudi_prayer as pr
import student_art as art
from telegram.constants import ChatType

class Bot(common.Bot):
    username="example_bot"
    def __init__(self):
        super().__init__();self.documents={}
    async def send_document(self,chat_id,document,caption):
        raw=document.getvalue()
        with Image.open(io.BytesIO(raw)) as im:
            assert im.format=="PNG" and im.size==(1800,1180);im.verify()
        self.documents[chat_id]=raw

bot=Bot();ctx=NS(bot=bot,args=[])
def pp(uid,text="",data=None,mid=0,reply=None,chat=None):
    return NS(effective_chat=NS(id=uid if chat is None else chat,type=ChatType.PRIVATE if chat is None else ChatType.SUPERGROUP),
        effective_user=NS(id=uid,is_bot=False),
        effective_message=NS(text=text,reply_to_message=NS(message_id=reply) if reply else None),
        callback_query=common.Query(data,mid) if data else None)
def last_mid(cid):
    return max(mid for c,mid in bot.messages if c==cid)
async def click(uid,data,chat=None,mid=None):
    cid=uid if chat is None else chat
    u=pp(uid,data=data,mid=mid or last_mid(cid),chat=chat)
    await s.callback(u,ctx);return u
async def reply(uid,text):
    prompt=st.pending(uid);assert prompt
    assert await st.handle_private_text(pp(uid,text,reply=prompt[0]),ctx)
async def test():
    a,b=101,102
    assert st.weighted_gpa("Math 3 A+\nEnglish 2 B",5,"s")[0]==Decimal("4.6")
    sem,cum,h,total=st.weighted_gpa("3.50 45\n3 A+\n2 B",5,"c")
    assert cum==Decimal("3.61") and h==5 and total==50
    assert st.weighted_gpa("3 أ+\n1 هـ",4,"s")[0]==3
    for text in ("3 NaN","-2 A","3 8","0 B","3 Infinity"):
        try:st.weighted_gpa(text,5,"s");raise AssertionError(text)
        except ValueError:pass
    # Group access exposes only a private deep link; no student data.
    for gid in (common.I,common.E):
        assert await s.handle_text(pp(a,"دفتر ملاحظاتي",chat=gid),ctx)
        text,mk=bot.messages[(gid,last_mid(gid))]
        assert mk.inline_keyboard[0][0].url=="https://t.me/example_bot?start=notes"
    await st.student_home(pp(a),ctx,"notes")
    text,mk=bot.messages[(a,last_mid(a))]
    assert mk.inline_keyboard[0][0].web_app.url.endswith("/notes/")
    assert "notes" in s.COMMANDS and "quran" not in s.COMMANDS
    assert not any("svc:q:" in (b.callback_data or "") for row in s.public_rows() for b in row)
    await s.handle_text(pp(a,"جدول المتابعة",chat=common.I),ctx)
    text,mk=bot.messages[(common.I,last_mid(common.I))]
    assert "https://t.me/example_bot?start=study"==mk.inline_keyboard[0][0].url
    await st.student_home(pp(a),ctx,"study")
    await click(a,"svc:s:new");pid=st.db().execute("SELECT id FROM tg_student_pages WHERE uid=?",(a,)).fetchone()[0]
    await click(a,"svc:s:"+pid+":mname")
    assert await st.handle_private_text(pp(a,"wrong reply"),ctx)
    assert st.read_page(a,pid)[1]["name"]==""
    await reply(a,"محمد")
    for key,value in (("major","إدارة الأعمال"),("level","3")):
        await click(a,"svc:s:"+pid+":m"+key);await reply(a,value)
    for key,value in (("name","English 101"),("lecture","Sunday 8:30"),("discussion","الأربعاء")):
        await click(a,"svc:s:"+pid+":e0"+key);await reply(a,value)
    for action in ("t0f0","t0f27","t0l2","t0w1"):
        await click(a,"svc:s:"+pid+":"+action)
    assert st.read_page(a,pid)[1]["subjects"][0]["follow"]==(1|(1<<27))
    await click(a,"svc:s:"+pid+":t0f0")
    assert st.read_page(a,pid)[1]["subjects"][0]["follow"]==1<<27
    before=st.read_page(a,pid)
    await st.student_home(pp(b),ctx,"study")
    await click(b,"svc:s:"+pid+":t0f0")
    await click(b,"svc:s:"+pid+":export")
    assert b not in bot.documents and st.read_page(a,pid)==before and st.read_page(b,pid) is None
    await click(a,"svc:s:"+pid+":export",chat=common.I)
    assert common.I not in bot.documents
    await click(a,"svc:s:"+pid+":preview")
    assert (a,last_mid(a)) in bot.photos
    await click(a,"svc:s:"+pid+":export")
    assert a in bot.documents
    await click(a,"svc:s:"+pid+":copy")
    copies=st.db().execute("SELECT id FROM tg_student_pages WHERE uid=? AND id<>?",(a,pid)).fetchall()
    assert len(copies)==1 and st.read_page(a,copies[0][0])[1]==before[1]
    await click(a,"svc:s:"+copies[0][0]+":t0f0")
    assert st.read_page(a,pid)==before
    await click(a,"svc:s:"+copies[0][0]+":remove")
    assert st.read_page(a,copies[0][0]) is not None
    await click(a,"svc:s:"+copies[0][0]+":confirm")
    assert st.read_page(a,copies[0][0]) is None
    # ID-scoped rows survive reinitialization and DB integrity is intact.
    s.install(s.CORE);assert st.read_page(a,pid)==before
    assert not st.pending(a)
    await st.student_home(pp(a),ctx,"gpa")
    await click(a,"svc:g:c");await click(a,"svc:g:c:5")
    await reply(a,"3.50 45\nMath 3 A+\nEnglish 2 B")
    assert "3.61 / 5" in bot.messages[(a,last_mid(a))][0]
    assert not st.pending(a)
    await click(a,"svc:g:s:4");assert st.pending(a)
    assert await st.handle_private_text(pp(a,"/cancel"),ctx)
    assert not st.pending(a)
    # Cities: dates, time order, seasonal shift, Ramadan Isha and no sunrise iqama.
    day=date(2026,12,25)
    for key in pr.CITIES:
        for d in (day,date(2026,6,21),date(2028,2,29)):
            t=pr.timings(d,key)
            assert 0<t[0]<t[1]<t[2]<t[3]<t[4]<t[5]<1440
            assert t[-1]-t[-2]==90 and pr.timings(d,key,True)[-1]-t[-2]==120
            assert pr.rows(t,pr.DEFAULT_OFFSETS)[1][2]=="—"
    assert pr.city_key("ضباء")=="duba" and pr.city_key("مكه")=="makkah"
    assert abs(pr.timings(day,"riyadh")[0]-311)<2
    assert pr.timings(day,"duba")[0]>pr.timings(day,"dammam")[0]
    assert await s.handle_text(pp(a,"مواقيت الصلاة الرياض",chat=common.I),ctx)
    row=st.db().execute("SELECT id,mid FROM tg_prayer_views WHERE cid=? AND uid=?",(common.I,a)).fetchone()
    p,mid=row;v=st.get_prayer(p,common.I,mid)
    assert v["city"]=="riyadh" and (common.I,mid) in bot.photos
    await click(b,"svc:p:v:"+p+":settings",chat=common.I,mid=mid)
    assert st.get_prayer(p,common.I)["active"]==1
    await click(a,"svc:p:v:"+p+":settings",chat=common.I,mid=mid)
    await click(a,"svc:p:v:"+p+":a0",chat=common.I,mid=mid)
    assert st.get_prayer(p,common.I)["offsets"][0]==30 and st.get_prayer(p,common.I)["active"]==0
    assert json.loads(st.db().execute("SELECT offsets FROM tg_prayer_views WHERE cid=? AND uid=?",(common.I,b)).fetchone()[0])==list(pr.DEFAULT_OFFSETS)
    await click(a,"svc:p:v:"+p+":refresh",chat=common.I,mid=mid)
    assert st.get_prayer(p,common.I)["active"]==1
    await st.refresh_prayers(bot,common.at+timedelta(minutes=1))
    assert st.get_prayer(p,common.I)["last_key"]==st.prayer_key(common.at+timedelta(minutes=1))
    before=len(bot.media_edits)
    await st.refresh_prayers(bot,common.at+timedelta(days=1))
    assert len(bot.media_edits)>before and st.get_prayer(p,common.I)["last_day"]==(common.at+timedelta(days=1)).date().isoformat()
    # External, private, and disabled-group paths.
    await st.command(pp(a,"/prayer",chat=common.E),NS(bot=bot,args=["تبوك"]),"prayer")
    assert st.db().execute("SELECT city FROM tg_prayer_views WHERE cid=? AND uid=?",(common.E,a)).fetchone()[0]=="tabuk"
    await st.command(pp(a,"/prayer"),NS(bot=bot,args=["جدة"]),"prayer")
    assert st.db().execute("SELECT city FROM tg_prayer_views WHERE cid=? AND uid=?",(a,a)).fetchone()[0]=="jeddah"
    common.locked.add(common.I);await st.refresh_prayers(bot,common.at+timedelta(days=2))
    assert st.get_prayer(p,common.I)["active"]==0
    assert st.db().execute("PRAGMA integrity_check").fetchone()[0]=="ok"
    print("PASS GPA 4/5 weighted calculations, invalid entries, private callbacks, data editing, 204 circles, duplication, PNG export, persistent isolation, cities, Ramadan, iqama settings, refresh, group isolation")
if __name__=="__main__":asyncio.run(test())
