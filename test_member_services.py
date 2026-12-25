"""Deterministic integration checks for public time, calendar, and adhkar.
Run with or without Telegram's library; transport is simulated, SQLite is real.
"""
import asyncio
import sqlite3
import sys
import types
from datetime import date,datetime,timedelta
from types import SimpleNamespace as NS
try:
    import telegram
except ModuleNotFoundError:
    telegram=types.ModuleType("telegram")
    sys.modules["telegram"]=telegram
    class Button:
        def __init__(self,text,callback_data=None):self.text=text;self.callback_data=callback_data
    class Markup:
        def __init__(self,rows):self.inline_keyboard=rows
    telegram.InlineKeyboardButton=Button;telegram.InlineKeyboardMarkup=Markup
    c=types.ModuleType("telegram.constants");c.ChatType=NS(GROUP="group",SUPERGROUP="supergroup",PRIVATE="private");sys.modules[c.__name__]=c
    e=types.ModuleType("telegram.error")
    for name in ("BadRequest","Forbidden","RetryAfter"):setattr(e,name,type(name,(Exception,),{}))
    sys.modules[e.__name__]=e
import member_services as s
from telegram.constants import ChatType
db=sqlite3.connect(":memory:")
I,E=-100101,-100202
enabled={I,E};locked=set()
s.install({"db":db,"game_group_row":lambda cid:cid in enabled,"chat_text_lock_enabled":lambda cid:cid in locked,"register_group":lambda *args:None})
at=datetime(2026,12,25,21,35,tzinfo=s.RIYADH)
s.now_riyadh=lambda:at
class Bot:
    def __init__(self):self.seq=0;self.messages={};self.edits=[]
    async def send_message(self,chat_id,text,reply_markup=None):
        assert len(text)<=4096
        if reply_markup:
            assert all(len(b.callback_data.encode("utf-8"))<=64 for row in reply_markup.inline_keyboard for b in row)
        self.seq+=1;self.messages[(chat_id,self.seq)]=(text,reply_markup);return NS(message_id=self.seq)
    async def edit_message_text(self,chat_id,message_id,text,reply_markup=None):
        assert (chat_id,message_id) in self.messages
        self.messages[(chat_id,message_id)]=(text,reply_markup);self.edits.append((chat_id,message_id,text))
class Query:
    def __init__(self,data,mid):self.data=data;self.message=NS(message_id=mid);self.answers=[]
    async def answer(self,*a,**kw):self.answers.append((a,kw))
bot=Bot();ctx=NS(bot=bot,args=[])
def up(cid,uid,text="",data=None,mid=0):
    return NS(effective_chat=NS(id=cid,type=ChatType.SUPERGROUP),effective_user=NS(id=uid,is_bot=False),
        effective_message=NS(text=text,reply_to_message=None),callback_query=Query(data,mid) if data else None)
def last_view(cid):
    return s.rowdict(db.execute(s.SELECT+" WHERE chat_id=? ORDER BY rowid DESC LIMIT 1",(cid,)).fetchone())
async def click(cid,uid,v,act):
    u=up(cid,uid,data=s.cb(v,act),mid=v["message_id"])
    await s.callback(u,ctx);return u
def date_checks():
    assert s.hijri(date(2026,12,25))==(1448,7,16)
    assert s.gregorian(1448,7,16)==date(2026,12,25)
    assert s.time_text(at)=="09:35 مساءً"
    assert s.time_text(at.replace(hour=0,minute=0))=="12:00 صباحًا"
    assert s.time_text(at.replace(hour=12,minute=0))=="12:00 مساءً"
    assert s.time_text(at.replace(hour=9))=="09:35 صباحًا"
    for i in range((s.MAX_DATE-s.MIN_DATE).days+1):
        d=s.MIN_DATE+timedelta(days=i);assert s.gregorian(*s.hijri(d))==d
    assert s.period(date(2028,2,10),"g")[1]==date(2028,2,29)
    assert s.month_anchor(date(2026,12,10),"g",1)==date(2027,1,1)
    assert s.month_anchor(date(2027,1,10),"g",-1)==date(2026,12,31)
    print("PASS Umm al-Qura range, all day round trips, leap year, year boundaries and 12h Riyadh time")
async def run():
    global at
    date_checks()
    assert await s.handle_text(up(I,1,"الوقت"),ctx)
    clock=last_view(I)
    assert clock["kind"]=="clock" and clock["live"]==1 and "09:35 مساءً" in bot.messages[(I,clock["message_id"])][0]
    assert await s.handle_text(up(E,2,"التاريخ"),ctx)
    assert "١٦ رجب ١٤٤٨" in bot.messages[(E,last_view(E)["message_id"])][0]
    # Exact phrase only; no interception of everyday conversation.
    assert not await s.handle_text(up(I,1,"هل الوقت مناسب؟"),ctx)
    at+=timedelta(minutes=1);await s.refresh_due(bot,at)
    assert "09:36 مساءً" in bot.messages[(I,clock["message_id"])][0]
    assert (I,clock["message_id"]) in [x[:2] for x in bot.edits]
    # Calendar is an independent panel even when opened from another member's clock.
    await click(I,2,clock,"calendar");v=last_view(I)
    assert v["owner_id"]==2 and v["kind"]=="calendar" and s.get_view(clock["id"],I)["kind"]=="clock"
    text,markup=bot.messages[(I,v["message_id"])]
    assert "ديسمبر 2026" in text and "رجب ١٤٤٨" in text
    day_buttons=[b for row in markup.inline_keyboard for b in row if b.callback_data.rsplit(":",1)[-1].startswith("d") and b.callback_data.rsplit(":",1)[-1][1:].isdigit()]
    assert len(day_buttons)==31 and any(b.text=="★25·١٦" for b in day_buttons)
    u=await click(I,9,v,"d20261225")
    assert "٢٥" not in u.callback_query.answers[-1][0][0] and "25 ديسمبر" in u.callback_query.answers[-1][0][0]
    # Another member clicking next creates their own January page.
    await click(I,3,v,"next");other=last_view(I)
    assert other["owner_id"]==3 and other["id"]!=v["id"] and other["anchor"]=="2027-01-01"
    assert s.get_view(v["id"],I)["follow_today"]==1
    await click(I,3,other,"switch");other=s.get_view(other["id"],I)
    assert other["basis"]=="h" and "التصفح بالشهر الهجري" in bot.messages[(I,other["message_id"])][0]
    await click(I,3,other,"prev");other=s.get_view(other["id"],I)
    assert other["anchor"]!="2027-01-01"
    await click(I,3,other,"today");other=s.get_view(other["id"],I)
    assert other["follow_today"]==1
    # Revisit Gregorian view at midnight; self-tracking views follow month change.
    await click(I,3,other,"switch")
    at=datetime(2026,12,31,23,59,tzinfo=s.RIYADH);await s.refresh_due(bot,at)
    at+=timedelta(minutes=1);await s.refresh_due(bot,at)
    text,markup=bot.messages[(I,v["message_id"])]
    assert "يناير 2027" in text and "12:00 صباحًا" in bot.messages[(I,clock["message_id"])][0]
    assert any(b.text.startswith("★1·") for row in markup.inline_keyboard for b in row)
    # Reload module database binding: live views remain persisted.
    s.install(s.CORE);assert s.get_view(v["id"],I)["live"]
    # Prevent cross-group edits and respect disabled/locked groups.
    count=len(bot.messages);await click(E,5,v,"next");assert len(bot.messages)==count
    locked.add(E);await s.handle_text(up(E,5,"الوقت"),ctx);assert len(bot.messages)==count
    at+=timedelta(minutes=1);await s.refresh_due(bot,at)
    assert not s.get_view(last_view(E)["id"],E)["live"]
    locked.clear()
    # Dhikr cards are requested, not timers; references and surahs included.
    await s.handle_text(up(I,4,"أذكار الصباح"),ctx);morning=last_view(I)
    await s.handle_text(up(I,5,"اذكار المساء"),ctx);evening=last_view(I)
    for v2 in (morning,evening):
        assert v2["live"]==0
        text=bot.messages[(I,v2["message_id"])][0]
        assert "سورة الإخلاص" in text and "مسلم 2692" in text and "البخاري 6306" in text
    # Clocks are capped per group, with no accidental cutoff of other groups.
    for uid in (10,11,12,13):await s.handle_text(up(I,uid,"التاريخ"),ctx)
    assert db.execute("SELECT COUNT(*) FROM tg_member_services_views WHERE chat_id=? AND kind='clock' AND live=1",(I,)).fetchone()[0]==s.MAX_CLOCKS_PER_GROUP
    recent=last_view(I);await click(I,99,recent,"close");assert s.get_view(recent["id"],I)["live"]
    await click(I,13,recent,"close");assert not s.get_view(recent["id"],I)["live"]
    assert db.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
    print("PASS internal/external commands, minute and midnight updates, month switching, independent views, cross-chat rejection, group locks, persistence, morning/evening, limits")
if __name__=="__main__":asyncio.run(run())
