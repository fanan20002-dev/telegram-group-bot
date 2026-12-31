import asyncio,logging,sqlite3
from types import SimpleNamespace
from datetime import datetime,timezone
from telegram.error import BadRequest
import exam_congrats_external as m

def test_external_only_no_pin_and_no_duplicate(monkeypatch,caplog):
    monkeypatch.setattr(m,'_utc',lambda:datetime(2026,12,31,15,0,tzinfo=timezone.utc))
    db=sqlite3.connect(':memory:')
    db.executescript("""
      CREATE TABLE external_group_control(chat_id INTEGER PRIMARY KEY,is_external INTEGER,is_member INTEGER,enabled INTEGER);
      INSERT INTO external_group_control VALUES
      (-1,0,1,1),(-2,1,1,1),(-3,1,1,1),(-4,1,1,1),(-5,1,1,0),(-6,1,0,1),(-7,0,1,1),(-8,1,1,1),(-9,1,1,1),(-10,1,1,1),(3,1,1,1);
    """)
    sent=[];queried=[]
    class Bot:
        async def get_me(self):return SimpleNamespace(id=222,username='khaled211_bot')
        async def get_chat(self,chat_id):
            queried.append(chat_id)
            assert chat_id in (-2,-3,-4,-8,-9,-10)
            return SimpleNamespace(type='channel' if chat_id==-9 else 'supergroup')
        async def get_chat_member(self,chat_id,user_id):
            assert user_id==222
            if chat_id==-10:
                db.execute('UPDATE external_group_control SET is_external=0 WHERE chat_id=-10')
                db.commit()
            return SimpleNamespace(status='member' if chat_id==-3 else 'administrator')
        async def send_photo(self,chat_id,photo):
            sent.append(chat_id)
            assert photo.input_file_content==m.ASSET.read_bytes()
            if chat_id==-4:raise BadRequest('cannot send')
            if chat_id==-8:raise TimeoutError('ambiguous')
            return SimpleNamespace(message_id=123)
        async def pin_chat_message(self,**kw):raise AssertionError('must never pin')
    caplog.set_level(logging.INFO,logger=m.LOG.name)
    asyncio.run(m.publish(Bot(),db))
    asyncio.run(m.publish(Bot(),db))
    assert sent==[-8,-4,-2]
    assert -1 not in queried and -7 not in queried
    assert 'intended=6 external_sent=1 internal_sent=0 pinned=0 failed=1 unknown=1 skipped=3 pending=0' in caplog.text
    assert db.execute("SELECT COUNT(*) FROM exam_congrats_external_receipts WHERE chat_id IN (-1,-7)").fetchone()==(0,)

def test_expired_never_contacts_telegram(monkeypatch):
    monkeypatch.setattr(m,'_utc',lambda:m.EXPIRES)
    async def fail():raise AssertionError('must not contact Telegram')
    asyncio.run(m.publish(SimpleNamespace(get_me=fail),None))
