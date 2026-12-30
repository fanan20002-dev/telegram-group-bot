import asyncio
import logging
import sqlite3
from types import SimpleNamespace
from datetime import datetime, timezone
from telegram.error import BadRequest
import exam_results_notice as m

def test_approved_notice_is_sent_once_and_pinned_only_when_allowed(monkeypatch,caplog):
    monkeypatch.setattr(m,"_utc",lambda:datetime(2026,12,30,19,0,tzinfo=timezone.utc))
    db=sqlite3.connect(":memory:")
    db.executescript("""
      CREATE TABLE watched_groups(chat_id INTEGER PRIMARY KEY);
      INSERT INTO watched_groups VALUES(-1),(-5),(-6),(-8);
      CREATE TABLE external_group_control(chat_id INTEGER PRIMARY KEY,is_external INTEGER,is_member INTEGER,enabled INTEGER);
      INSERT INTO external_group_control VALUES
      (-1,0,1,1),(-2,1,1,1),(-3,1,1,1),(-4,1,1,1),(-5,0,1,0),(-6,0,0,1),(-7,0,1,1),(-8,0,1,1),(-9,1,1,1),(3,1,1,1);
    """)
    sent=[];pinned=[]
    class Bot:
        async def get_me(self):return SimpleNamespace(id=222,username="khaled211_bot")
        async def get_chat(self,chat_id):
            assert chat_id in (-1,-2,-3,-4,-8,-9)
            return SimpleNamespace(type="channel" if chat_id==-9 else "supergroup")
        async def get_chat_member(self,chat_id,user_id):
            assert user_id==222 and chat_id in (-1,-2,-3,-4,-8)
            return SimpleNamespace(status="member" if chat_id==-3 else "administrator",can_pin_messages=chat_id!=-2)
        async def send_photo(self,chat_id,photo):
            sent.append(chat_id)
            assert photo.input_file_content==m.ASSET.read_bytes()
            if chat_id==-4: raise BadRequest("cannot send")
            if chat_id==-8: raise TimeoutError("ambiguous")
            return SimpleNamespace(message_id=123)
        async def pin_chat_message(self,chat_id,message_id,disable_notification):
            pinned.append((chat_id,message_id,disable_notification))
            return True
    class Proxy:
        def __getattr__(self,name):return getattr(db,name)
    caplog.set_level(logging.INFO,logger=m.LOG.name)
    asyncio.run(m.publish(Bot(),Proxy()))
    asyncio.run(m.publish(Bot(),Proxy()))
    assert sent==[-8,-4,-2,-1]
    assert pinned==[(-1,123,True)]
    assert "intended=6 internal_sent=1 external_sent=1 internal_pinned=1 external_pinned=0 send_failed=1 send_unknown=1 skipped=2 pin_failed=0 pin_unknown=0 pin_no_permission=1 pending=0" in caplog.text
    assert db.execute("SELECT send_status,pin_status FROM exam_results_notice_receipts WHERE chat_id=-8").fetchone()==("unknown","not_sent")

def test_expired_notice_never_contacts_telegram(monkeypatch):
    monkeypatch.setattr(m,"_utc",lambda:m.EXPIRES)
    async def fail():raise AssertionError("must not contact Telegram")
    asyncio.run(m.publish(SimpleNamespace(get_me=fail),None))
