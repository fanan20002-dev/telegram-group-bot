import asyncio
from datetime import datetime, timezone
import logging
import sqlite3
from types import SimpleNamespace

from telegram.error import BadRequest
import academic_news_announcement as module


def test_group_announcement_respects_scope_and_is_one_off(monkeypatch, caplog):
    now=datetime(2026,12,30,12,25,tzinfo=timezone.utc)
    monkeypatch.setattr(module, "_utc", lambda: now)
    db=sqlite3.connect(":memory:")
    db.executescript("""
    CREATE TABLE watched_groups(chat_id INTEGER PRIMARY KEY);
    INSERT INTO watched_groups VALUES (-1),(-5),(-6);
    CREATE TABLE external_group_control(chat_id INTEGER PRIMARY KEY,is_external INTEGER,is_member INTEGER,enabled INTEGER);
    INSERT INTO external_group_control VALUES
      (-1,0,1,1),(-2,1,1,1),(-3,1,1,1),(-4,1,1,1),(-5,0,1,0),(-6,0,0,1),(-7,0,1,1),(3,1,1,1);
    CREATE TABLE bot_ad_manual_runs(ad_date TEXT PRIMARY KEY,claimed_at TEXT NOT NULL);
    INSERT INTO bot_ad_manual_runs VALUES('2026-12-27','untouched');
    """)
    sent=[]
    class Bot:
        async def get_me(self):return SimpleNamespace(id=222,username="khaled211_bot")
        async def get_chat_member(self,chat_id,user_id):
            assert user_id==222 and chat_id in (-1,-2,-3,-4)
            return SimpleNamespace(status="member" if chat_id==-3 else "administrator")
        async def send_message(self,chat_id,text,parse_mode,disable_web_page_preview,reply_markup):
            sent.append(chat_id)
            assert text==module.ANNOUNCEMENT and parse_mode=="HTML" and disable_web_page_preview
            assert [row[0].url for row in reply_markup.inline_keyboard]==[
                "https://www.kfu.edu.sa/ar/Deans/E-Learning/Documents/Interactive_Calender/calander_1448_term.html", "https://t.me/khaled211_bot?start=apps"]
            if chat_id==-4: raise BadRequest("not authorized to post")
            return SimpleNamespace(message_id=123)

    caplog.set_level(logging.INFO,logger=module.LOG.name)
    class ProductionLikeProxy:
        def __getattr__(self, name):
            return getattr(db, name)
    proxied = ProductionLikeProxy()
    asyncio.run(module.publish(Bot(), proxied))
    asyncio.run(module.publish(Bot(), proxied))
    assert sent==[-4,-2,-1]
    assert "intended=4 inside=1 outside=1 failed=1 unknown=0 skipped=1" in caplog.text
    assert db.execute("SELECT chat_id,status,message_id FROM academic_news_receipts ORDER BY chat_id").fetchall()==[
        (-4,"failed",None),(-2,"sent",123),(-1,"sent",123)]
    assert db.execute("SELECT claimed_at FROM bot_ad_manual_runs WHERE ad_date='2026-12-27'").fetchone()==("untouched",)
    assert 1000<len(module.ANNOUNCEMENT)<4096


def test_expired_job_does_not_send(monkeypatch):
    async def fail():raise AssertionError("Expired job must not contact Telegram")
    monkeypatch.setattr(module,"_utc",lambda:module.EXPIRES)
    asyncio.run(module.publish(SimpleNamespace(get_me=fail),None))

def test_numeric_update_only_prior_confirmed_messages(monkeypatch, caplog):
    monkeypatch.setattr(module, "_utc", lambda: datetime(2026,12,30,12,30,tzinfo=timezone.utc))
    db=sqlite3.connect(":memory:")
    db.executescript("""CREATE TABLE external_group_control(chat_id INTEGER PRIMARY KEY,is_external INTEGER);
    INSERT INTO external_group_control VALUES(-1,0),(-2,1),(-3,1);
    CREATE TABLE academic_news_receipts(run_key TEXT,chat_id INTEGER,status TEXT,message_id INTEGER);
    """)
    db.executemany("INSERT INTO academic_news_receipts VALUES(?,?,?,?)",[(module.CAMPAIGN_ID,-1,"sent",11),(module.CAMPAIGN_ID,-2,"sent",22),(module.CAMPAIGN_ID,-3,"unknown",33),("old",-3,"sent",44)])
    db.commit()
    hits=[]
    class Bot:
        async def edit_message_text(self, **kw):
            hits.append((kw["chat_id"],kw["message_id"]))
            assert kw["text"]==module.ANNOUNCEMENT
            assert kw["parse_mode"]=="HTML"
            if kw["chat_id"]==-2: raise BadRequest("Message is not modified")
    asyncio.run(module._edit_published_news(Bot(),db))
    asyncio.run(module._edit_published_news(Bot(),db))
    assert hits==[(-2,22),(-1,11)]
    assert db.execute("SELECT COUNT(*) FROM academic_news_edit_receipts WHERE status='updated'").fetchone()[0]==2
    for name in ["يناير","ديسمبر","فبراير","مارس","رجب","شعبان","رمضان"]:
        assert name not in module.ANNOUNCEMENT
    assert module.ANNOUNCEMENT.count("\nميلادي:")==module.ANNOUNCEMENT.count("\nهجري:")==9

    assert module.ANNOUNCEMENT.count("ميلادي: <b>")==module.ANNOUNCEMENT.count("هجري: <b>")==9

    assert "🏫 <b>اختيار مراكز الاختبارات النهائية</b>" in module.ANNOUNCEMENT
    assert "▪️ <b>" not in module.ANNOUNCEMENT


def test_month_announcement_is_new_one_off_not_prior_edit(monkeypatch,caplog):
    monkeypatch.setattr(module,"_utc",lambda:datetime(2027,1,2,8,20,tzinfo=timezone.utc))
    db=sqlite3.connect(":memory:")
    db.executescript("""
    CREATE TABLE watched_groups(chat_id INTEGER PRIMARY KEY);
    INSERT INTO watched_groups VALUES(-1),(-3);
    CREATE TABLE external_group_control(chat_id INTEGER PRIMARY KEY,is_external INTEGER,is_member INTEGER,enabled INTEGER);
    INSERT INTO external_group_control VALUES(-1,0,1,1),(-2,1,1,1),(-3,0,1,0),(-4,1,1,1);
    CREATE TABLE bot_ad_manual_runs(ad_date TEXT PRIMARY KEY,claimed_at TEXT NOT NULL);
    CREATE TABLE academic_news_receipts(run_key TEXT NOT NULL,chat_id INTEGER NOT NULL,status TEXT NOT NULL,message_id INTEGER,PRIMARY KEY(run_key,chat_id)) WITHOUT ROWID;
    """)
    db.execute("INSERT INTO bot_ad_manual_runs VALUES(?,?)",(module.CAMPAIGN_ID,"historical"))
    db.execute("INSERT INTO academic_news_receipts VALUES(?,?,?,?)",(module.CAMPAIGN_ID,-1,"sent",99))
    db.commit()
    opened=[]
    class Bot:
        async def get_me(self):return SimpleNamespace(id=222,username="khaled211_bot")
        async def get_chat_member(self,chat_id,user_id):
            return SimpleNamespace(status="member" if chat_id==-4 else "administrator")
        async def send_message(self,**kw):
            opened.append(kw["chat_id"])
            assert kw["text"]==module.MONTH_ANNOUNCEMENT
            assert kw["parse_mode"]=="HTML"
            assert "تم التدقيق" not in kw["text"]
            assert "درع القروبات" in kw["text"] and "التطبيقات التفاعلية" in kw["text"]
            assert "14/02/2027" in kw["text"] and "07/09/1448" in kw["text"]
            assert len(kw["text"])<4096
            return SimpleNamespace(message_id=11)
    caplog.set_level(logging.INFO,logger=module.LOG.name)
    asyncio.run(module.publish_month(Bot(),db))
    asyncio.run(module.publish_month(Bot(),db))
    assert opened==[-2,-1]
    assert "intended=3 inside=1 outside=1 failed=0 unknown=0 skipped=1" in caplog.text
    assert db.execute("SELECT status,message_id FROM academic_news_receipts WHERE run_key=?",(module.CAMPAIGN_ID,)).fetchall()==[("sent",99)]
    monkeypatch.setattr(module,"_utc",lambda:module.MONTH_EXPIRES)
    asyncio.run(module.publish_month(Bot(),db))
    assert opened==[-2,-1]
