import asyncio, logging, sqlite3
from types import SimpleNamespace as NS
from datetime import datetime,timezone
from telegram.error import BadRequest
import staff_thanks_notice as m

def test_internal_only_no_pin_no_duplicate(monkeypatch,caplog):
    monkeypatch.setattr(m,'_utc',lambda:datetime(2026,12,31,20,40,tzinfo=timezone.utc))
    monkeypatch.setenv('OWNER_ID','123')
    db=sqlite3.connect(':memory:')
    db.executescript("""
      CREATE TABLE external_group_control(chat_id INTEGER PRIMARY KEY,is_external INTEGER,is_member INTEGER,enabled INTEGER);
      CREATE TABLE watched_groups(chat_id INTEGER PRIMARY KEY);
      INSERT INTO external_group_control VALUES (-1,0,1,1),(-2,1,1,1),(-3,0,1,1),
      (-4,0,1,1),(-5,0,1,0),(-6,0,0,1),(-7,0,1,1),(-8,0,1,1),(-9,0,1,1),(-10,0,1,1),
      (-11,0,1,1),(3,0,1,1);
      INSERT INTO watched_groups VALUES (-1),(-2),(-3),(-4),(-5),(-6),(-8),(-9),(-10),(-11),(3);
    """)
    sent=[];queried=[]
    class Bot:
        async def get_me(self): return NS(id=222,username='khaled211_bot')
        async def get_chat(self,chat_id):
            queried.append(chat_id)
            assert chat_id in (-1,-3,-4,-8,-9,-10,-11)
            return NS(type='channel' if chat_id==-9 else 'supergroup')
        async def get_chat_member(self,chat_id,user_id):
            if user_id==123:
                if chat_id==-10:
                    db.execute('UPDATE external_group_control SET is_external=1 WHERE chat_id=-10')
                    db.commit()
                return NS(status='member' if chat_id==-11 else 'creator')
            assert user_id==222
            return NS(status='member' if chat_id==-3 else 'administrator')
        async def send_photo(self,chat_id,photo):
            sent.append(chat_id)
            assert photo.input_file_content==m.ASSET.read_bytes()
            if chat_id==-4: raise BadRequest('cannot send')
            if chat_id==-8: raise TimeoutError('ambiguous')
            return NS(message_id=123)
        async def pin_chat_message(self,**kw): raise AssertionError('must never pin')
    caplog.set_level(logging.INFO,logger=m.LOG.name)
    asyncio.run(m.publish(Bot(),db))
    asyncio.run(m.publish(Bot(),db))
    assert sent==[-8,-4,-1]
    assert not set(queried)&{-2,-5,-6,-7,3}
    assert 'intended=7 internal_sent=1 external_sent=0 pinned=0 failed=1 unknown=1 skipped=4 pending=0' in caplog.text
    assert db.execute("SELECT COUNT(*) FROM staff_thanks_notice_receipts WHERE chat_id IN (-2,-5,-6,-7,3)").fetchone()==(0,)

def test_expired_never_contacts_telegram(monkeypatch):
    monkeypatch.setattr(m,'_utc',lambda:m.EXPIRES)
    async def fail(): raise AssertionError('must not contact Telegram')
    asyncio.run(m.publish(NS(get_me=fail),None))
