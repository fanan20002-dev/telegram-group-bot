import asyncio
import sqlite3
from datetime import timedelta
from types import SimpleNamespace as N
from unittest.mock import patch,AsyncMock
import staff_hierarchy_notice as h

class Proxy:
    def __init__(self,conn):self.conn=conn
    def __getattr__(self,name):return getattr(self.conn,name)
def db():
    c=sqlite3.connect(":memory:")
    c.executescript("""CREATE TABLE external_group_control(chat_id INTEGER,is_external INTEGER,is_member INTEGER,enabled INTEGER);
    CREATE TABLE watched_groups(chat_id INTEGER PRIMARY KEY);
    INSERT INTO external_group_control VALUES(-1,0,1,1),(-2,0,1,1),(-3,1,1,1),(-4,0,0,1),(-5,0,1,0),(-6,0,1,1),(-7,0,1,1);
    INSERT INTO watched_groups VALUES(-1),(-2),(-3),(-4),(-5),(-6);""")
    return Proxy(c)

class Bot:
    def __init__(self):self.sent=[]
    async def get_me(self):return N(username="khaled211_bot",id=101)
    async def get_chat_member(self,chat_id,user_id):return N(status="member" if chat_id==-6 else "administrator")
    async def send_message(self,**kw):
        self.sent.append(kw)
        if kw["chat_id"]==-2:raise TimeoutError
        return N(message_id=5)

def test_internal_only_and_never_retry_uncertain():
    async def run():
        conn=db();b=Bot()
        await h._publish(b,conn)
        await h._publish(b,conn)
        assert {x["chat_id"] for x in b.sent}=={-1,-2}
        assert len(b.sent)==2 and all(x["text"]=="<b>Test private body</b>" for x in b.sent)
        assert dict(conn.execute("SELECT chat_id,status FROM staff_hierarchy_receipts"))=={-6:"skipped",-2:"unknown",-1:"sent"}
    with patch.object(h,"now",return_value=h.START+timedelta(minutes=1)),patch.dict(h.os.environ,{"DURR_INTERNAL_STAFF_HIERARCHY_BODY":"<b>Test private body</b>"}),patch.object(h.asyncio,"sleep",AsyncMock()):
        asyncio.run(run())


def test_correct_heading_edits_existing_only():
    async def run():
        conn=db();b=Bot();b.edit_message_text=AsyncMock(return_value=N(message_id=5))
        await h._publish(b,conn)
        assert len(b.sent)==2
        await h.edit_heading(b,conn);await h.edit_heading(b,conn)
        assert len(b.sent)==2
        b.edit_message_text.assert_awaited_once()
        assert b.edit_message_text.await_args.kwargs["chat_id"]==-1
        assert b.edit_message_text.await_args.kwargs["message_id"]==5
        assert "<b>المشرف العام</b>" in b.edit_message_text.await_args.kwargs["text"]
    with patch.object(h,"now",return_value=h.START+timedelta(minutes=1)),patch.dict(h.os.environ,{"DURR_INTERNAL_STAFF_HIERARCHY_BODY":"<b>المشرف العام</b>"}),patch.object(h.asyncio,"sleep",AsyncMock()):
        asyncio.run(run())

    
def test_new_roster_revision_edits_previously_corrected_post():
    async def run():
        conn=db();b=Bot();b.edit_message_text=AsyncMock(return_value=N(message_id=5))
        await h._publish(b,conn)
        conn.execute("CREATE TABLE staff_hierarchy_edit_receipts(run TEXT,chat_id INTEGER,status TEXT,PRIMARY KEY(run,chat_id))")
        conn.execute("INSERT INTO staff_hierarchy_edit_receipts VALUES('staff-hierarchy-heading-20270102T111729Z',-1,'edited')")
        conn.commit()
        await h.edit_heading(b,conn);await h.edit_heading(b,conn)
        assert len(b.sent)==2
        b.edit_message_text.assert_awaited_once()
        assert b.edit_message_text.await_args.kwargs["message_id"]==5
        assert dict(conn.execute("SELECT run,status FROM staff_hierarchy_edit_receipts WHERE chat_id=-1"))=={
            "staff-hierarchy-heading-20270102T111729Z":"edited",h.EDIT_RUN:"edited"}
    with patch.object(h,"now",return_value=h.START+timedelta(minutes=1)),patch.dict(h.os.environ,{"DURR_INTERNAL_STAFF_HIERARCHY_BODY":"<b>المشرف العام</b>\nTest roster revision"}),patch.object(h.asyncio,"sleep",AsyncMock()):
        asyncio.run(run())
