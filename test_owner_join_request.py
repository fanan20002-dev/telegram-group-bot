import asyncio
import json
import sqlite3
from datetime import datetime,timedelta,timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock
import owner_join_request as m

def fixture():
    d=sqlite3.connect(":memory:")
    d.executescript("""CREATE TABLE global_bans(user_id INTEGER PRIMARY KEY,scope TEXT,active INTEGER);
    CREATE TABLE global_ban_groups(user_id INTEGER,chat_id INTEGER);
    CREATE TABLE global_ban_attempts(user_id INTEGER,chat_id INTEGER);
    CREATE TABLE reentry_restrictions(chat_id INTEGER,user_id INTEGER,status TEXT);
    CREATE TABLE join_request_events(chat_id INTEGER,user_id INTEGER,status TEXT,decided_at TEXT,decided_by INTEGER);""")
    m.initialize(d);return d

def req(uid=1234,operation="request-test-123",expires=None):
    return json.dumps(dict(user_id=uid,operation=operation,expires=(expires or datetime.now(timezone.utc)+timedelta(minutes=15)).isoformat()))

def test_register_internal_only():
    d=fixture()
    d.execute("INSERT INTO global_bans VALUES(1234,'internal',1)")
    d.executemany("INSERT INTO reentry_restrictions VALUES(?,1234,'blocked')",[(-1,),(-2,)])
    d.executemany("INSERT INTO join_request_events VALUES(?,1234,'approved','old',102)",[(-1,),(-2,)])
    assert m.register(d,101,999,req(),[-1])=="request-test-123"
    assert m.applies(d,1234) and not m.applies(d,333)
    assert d.execute("SELECT active FROM global_bans").fetchone()==(0,)
    assert d.execute("SELECT status FROM reentry_restrictions ORDER BY chat_id DESC").fetchall()==[("request_only",),("blocked",)]
    assert d.execute("SELECT status,decided_by FROM join_request_events ORDER BY chat_id DESC").fetchall()==[("request_only",0),("approved",102)]
    # Replayed env operation cannot lift any newer disciplinary ban.
    d.execute("UPDATE global_bans SET active=1")
    assert m.register(d,101,999,req(),[-1])=="request-test-123"
    assert d.execute("SELECT active FROM global_bans").fetchone()==(1,)

def test_selected_and_broader_scope():
    d=fixture()
    d.execute("INSERT INTO global_bans VALUES(1234,'selected',1)")
    d.executemany("INSERT INTO global_ban_groups VALUES(1234,?)",[(-1,),(-2,)])
    assert m.register(d,101,999,req(),[-1])=="request-test-123"
    assert d.execute("SELECT chat_id FROM global_ban_groups").fetchall()==[(-2,)]
    assert d.execute("SELECT active FROM global_bans").fetchone()==(1,)
    d=fixture()
    d.execute("INSERT INTO global_bans VALUES(1234,'all',1)")
    assert m.register(d,101,999,req(),[-1]) is None
    assert d.execute("SELECT scope,active FROM global_bans").fetchone()==("all",1)
    assert not m.applies(d,1234)

def test_no_expired_or_owner_or_bot():
    d=fixture()
    for raw in [req(uid=101),req(uid=999),req(uid=1),req(expires=datetime.now(timezone.utc)-timedelta(seconds=1))]:
        assert m.register(d,101,999,raw,[-1]) is None
    assert not d.execute("SELECT 1 FROM owner_only_join_members").fetchall()

def test_reconcile_unbans_only_if_banned_no_approval():
    d=fixture();op=m.register(d,101,999,req(),[-1,-3])
    state={-1:"kicked",-3:"member"}
    async def get(chat_id,user_id): return SimpleNamespace(status=state[chat_id])
    async def unban(chat_id,user_id,only_if_banned):
        assert only_if_banned and user_id==1234
        state[chat_id]="left";return True
    bot=SimpleNamespace(get_chat_member=AsyncMock(side_effect=get),unban_chat_member=AsyncMock(side_effect=unban),approve_chat_join_request=AsyncMock(),ban_chat_member=AsyncMock())
    asyncio.run(m.reconcile(bot,d,op,[-1,-3],lambda u,c:False))
    bot.unban_chat_member.assert_awaited_once_with(chat_id=-1,user_id=1234,only_if_banned=True)
    bot.approve_chat_join_request.assert_not_awaited();bot.ban_chat_member.assert_not_awaited()
    assert d.execute("SELECT status FROM owner_only_join_operations").fetchone()==("completed",)
    assert m.register(d,101,999,req(),[-1,-3]) is None
