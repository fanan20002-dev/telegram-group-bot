import asyncio
import sqlite3
from datetime import timedelta
from types import SimpleNamespace as N
from unittest.mock import patch
import kfu_password_guide_notice as g

class Proxy:
    """Like the deployed _ThreadLocalSQLite: forwards methods, not __enter__."""
    def __init__(self,conn):self.conn=conn
    def __getattr__(self,name):return getattr(self.conn,name)

def fixture(external=False):
    conn=sqlite3.connect(":memory:");db=Proxy(conn)
    db.executescript("""
    CREATE TABLE scheduled_quiz_jobs(id TEXT,owner_id INTEGER,chat_id INTEGER);
    CREATE TABLE external_group_control(chat_id INTEGER,is_external INTEGER,enabled INTEGER,is_member INTEGER,title TEXT);
    CREATE TABLE watched_groups(chat_id INTEGER,title TEXT);
    CREATE TABLE auto_replies(chat_id INTEGER,trigger_text TEXT,enabled INTEGER,exact_match INTEGER,reply_text TEXT,payload_json TEXT);
    INSERT INTO auto_replies VALUES(-9,'تقويم جامعي',1,1,'نص','');
    INSERT INTO external_group_control VALUES(-9,0,1,1,'تجربه'),(-8,0,1,1,'تجربه'),(-7,1,1,1,'تجربه');
    INSERT INTO watched_groups VALUES(-9,'تجربه'),(-8,'تجربه'),(-7,'تجربه');
    """)
    db.execute("INSERT INTO scheduled_quiz_jobs VALUES(?,1,-9)",(g.TEST_BATCH,))
    if external:db.execute("UPDATE external_group_control SET is_external=1 WHERE chat_id=-9")
    db.commit();return db

class Bot:
    def __init__(self,fail=False,wrong=False):
        self.calls=[];self.fail=fail;self.wrong=wrong
    async def get_me(self):return N(username="khaled211_bot",id=100)
    async def get_chat(self,chat_id):return N(type="supergroup",title="آخر" if self.wrong else "تجربه")
    async def get_chat_member(self,chat_id,user_id):return N(status="administrator" if user_id==100 else "member")
    async def send_media_group(self,**kwargs):
        self.calls.append(("album",kwargs))
        if self.fail:raise TimeoutError
        return [N(message_id=x) for x in (5,6,7)]
    async def send_message(self,**kwargs):
        self.calls.append(("text",kwargs));return N(message_id=8)


def test_album_only_verified_test_group_and_once():
    async def run():
        db=fixture();bot=Bot()
        await g._publish(bot,db,1);await g._publish(bot,db,1)
        assert [x[0] for x in bot.calls]==["album","text"]
        assert {x[1]["chat_id"] for x in bot.calls}=={-9}
        media=bot.calls[0][1]["media"]
        assert len(media)==3
        from telegram.request._requestparameter import RequestParameter
        import json
        param=RequestParameter.from_input("media",media)
        assert len(param.multipart_data)==3
        assert all(item["media"].startswith("attach://") for item in json.loads(param.json_value))
        assert "درع القروبات" in bot.calls[1][1]["text"]
        assert bot.calls[1][1]["reply_markup"].inline_keyboard[0][0].url.endswith("?start=apps")
        assert db.execute("SELECT album_status,album_count,text_status FROM kfu_guide_test_receipts").fetchone()==("sent",3,"sent")
    with patch.object(g,"now",return_value=g.START+timedelta(minutes=2)),patch.object(g,"load_images",return_value=[b"a",b"b",b"c"]):
        asyncio.run(run())


def test_refuse_external_wrong_title_and_uncertain_never_retry():
    async def run():
        for db,bot in [(fixture(True),Bot()),(fixture(),Bot(wrong=True))]:
            await g._publish(bot,db,1);assert not bot.calls
        db=fixture();bot=Bot(fail=True)
        await g._publish(bot,db,1);await g._publish(bot,db,1)
        assert [x[0] for x in bot.calls]==["album"]
        assert db.execute("SELECT album_status,text_status FROM kfu_guide_test_receipts").fetchone()==("unknown","pending")
    with patch.object(g,"now",return_value=g.START+timedelta(minutes=2)),patch.object(g,"load_images",return_value=[b"a",b"b",b"c"]):
        asyncio.run(run())


def test_retry_only_prior_definitively_rejected_album():
    async def run():
        db=fixture();bot=Bot()
        db.execute("""CREATE TABLE kfu_guide_test_receipts(
            run TEXT PRIMARY KEY,chat_id INTEGER NOT NULL,album_status TEXT NOT NULL,text_status TEXT NOT NULL,
            album_count INTEGER DEFAULT 0,text_message_id INTEGER)""")
        db.execute("INSERT INTO kfu_guide_test_receipts(run,chat_id,album_status,text_status) VALUES(?,?,'failed','pending')",(g.RUN,-9));db.commit()
        await g._publish(bot,db,1);await g._publish(bot,db,1)
        assert [x[0] for x in bot.calls]==["album","text"]
        assert db.execute("SELECT album_status,album_count,text_status,album_retry_used FROM kfu_guide_test_receipts").fetchone()==("sent",3,"sent",1)
    with patch.object(g,"now",return_value=g.START+timedelta(minutes=2)),patch.object(g,"load_images",return_value=[b"a",b"b",b"c"]):
        asyncio.run(run())
