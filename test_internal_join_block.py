import asyncio
import ast
import json
import sqlite3
from datetime import datetime, timezone, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
import internal_join_block as b

NOW=datetime(2026,12,30,16,0,tzinfo=timezone.utc)
INTERNAL=-1001
EXTERNAL=-1002
USER=3456
OWNER=101
BOT=999
def db_fixture():
    db=sqlite3.connect(":memory:")
    db.executescript("""CREATE TABLE global_bans(user_id INTEGER PRIMARY KEY,display_name TEXT,username TEXT,reason TEXT,scope TEXT,active INTEGER,created_by INTEGER,created_at TEXT,source_chat_id INTEGER);
    CREATE TABLE global_ban_groups(user_id INTEGER,chat_id INTEGER);
    CREATE TABLE global_ban_attempts(user_id INTEGER,chat_id INTEGER,status TEXT,error TEXT,attempted_at TEXT,PRIMARY KEY(user_id,chat_id));
    CREATE TABLE join_request_events(chat_id INTEGER,user_id INTEGER,display_name TEXT,username TEXT,status TEXT,decided_at TEXT,decided_by INTEGER);
    CREATE TABLE member_activity(chat_id INTEGER,user_id INTEGER,display_name TEXT,username TEXT);
    CREATE TABLE watched_groups(chat_id INTEGER);
    CREATE TABLE external_group_control(chat_id INTEGER,is_external INTEGER,is_member INTEGER);
    """)
    db.executemany("INSERT INTO watched_groups VALUES(?)",[(INTERNAL,),(EXTERNAL,)])
    db.executemany("INSERT INTO external_group_control VALUES(?,?,1)",[(INTERNAL,0),(EXTERNAL,1)])
    db.executemany("INSERT INTO join_request_events VALUES(?,?,?,?,'pending','',0)",[(INTERNAL,USER,"عضو","user"),(EXTERNAL,USER,"عضو","user")])
    db.commit()
    return db

def request(uid=USER, token="test-request-a", expires=NOW+timedelta(hours=1)):
    return json.dumps({"operation":token,"user_id":uid,"expires":expires.isoformat()})

def test_one_shot_and_scope():
    db=db_fixture()
    assert b.register_request(db,OWNER,BOT,request(),[INTERNAL],now=NOW)=="test-request-a"
    assert db.execute("SELECT scope,active,created_by FROM global_bans WHERE user_id=?",(USER,)).fetchone()==("internal",1,OWNER)
    db.execute("UPDATE global_bans SET active=0")
    db.commit()
    assert b.register_request(db,OWNER,BOT,request(),[INTERNAL],now=NOW)=="test-request-a"
    assert db.execute("SELECT active FROM global_bans").fetchone()==(0,)

def test_wrong_identity_expired_and_existing_scope():
    db=db_fixture()
    for raw in (request(1001),request(OWNER),request(BOT),request(1234),request(expires=NOW)):
        assert b.register_request(db,OWNER,BOT,raw,[INTERNAL],now=NOW) is None
    assert db.execute("SELECT COUNT(*) FROM global_bans").fetchone()==(0,)
    db.execute("INSERT INTO global_bans VALUES(?,?,?,?,?,1,?,?,0)",(USER,"x","","existing","selected",OWNER,NOW.isoformat()))
    db.execute("INSERT INTO global_ban_groups VALUES(?,?)",(USER,EXTERNAL))
    assert b.register_request(db,OWNER,BOT,request(),[INTERNAL],now=NOW) is None
    assert db.execute("SELECT scope FROM global_bans").fetchone()==("selected",)

def test_actual_worker_never_bans_external():
    import logging
    db=db_fixture()
    token=b.register_request(db,OWNER,BOT,request(),[INTERNAL],now=NOW)
    # Compile the real worker and scope functions in isolation; use real SQLite and fake Telegram.
    source=ast.parse(Path(__file__).with_name("bot.py").read_text())
    names={"is_internal_managed_group","internal_group_ids","global_ban_applies","global_ban_enforcement_worker"}
    funcs=ast.Module(body=[n for n in source.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name in names],type_ignores=[])
    class Stop:
        CancelledError=asyncio.CancelledError
        async def sleep(self,secs):
            if secs>=300:
                raise asyncio.CancelledError()
    env={"db":db,"datetime":datetime,"timezone":timezone,"timedelta":timedelta,"asyncio":Stop(),"log":logging.getLogger("test"),"log_action":lambda *a:None,"now":lambda:NOW.isoformat(),"OWNER_ID":OWNER}
    exec(compile(funcs,"bot.py","exec"),env)
    assert env["global_ban_applies"](USER,INTERNAL)
    assert not env["global_ban_applies"](USER,EXTERNAL)
    bot=SimpleNamespace(get_me=AsyncMock(return_value=SimpleNamespace(id=BOT)),
      get_chat_member=AsyncMock(side_effect=lambda chat_id,user_id:SimpleNamespace(status="administrator" if user_id==BOT else "left",can_restrict_members=True)),
      ban_chat_member=AsyncMock(return_value=True))
    app=SimpleNamespace(bot=bot,bot_data={"_internal_join_block_operation":token})
    async def run():
        try:
            await env["global_ban_enforcement_worker"](app)
        except asyncio.CancelledError:
            pass
    asyncio.run(run())
    bot.ban_chat_member.assert_awaited_once_with(chat_id=INTERNAL,user_id=USER)
    assert db.execute("SELECT chat_id,status FROM global_ban_attempts").fetchall()==[(INTERNAL,"success")]
    assert db.execute("SELECT chat_id,status FROM join_request_events ORDER BY chat_id DESC").fetchall()==[(INTERNAL,"blocked_global_ban"),(EXTERNAL,"pending")]
