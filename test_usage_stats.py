import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest

from telegram import Update
from telegram.ext import TypeHandler
import usage_stats as stats


class UsageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = str(Path(tmp.name) / "test.sqlite")
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        self.db.executescript("""
            CREATE TABLE external_group_control(chat_id INTEGER PRIMARY KEY, is_member INTEGER, enabled INTEGER);
            CREATE TABLE tg_private_notes(uid INTEGER);
            CREATE TABLE tg_student_pages(uid INTEGER);
            CREATE TABLE member_activity(user_id INTEGER);
            CREATE TABLE logs(user_id INTEGER, action TEXT);
            INSERT INTO logs VALUES(2,'bot_added_to_group'),(50,'automatic_warning');
            INSERT INTO member_activity VALUES(911);
            INSERT INTO tg_private_notes VALUES (1),(1),(0),(-5),(NULL),(1087968824);
            INSERT INTO tg_student_pages VALUES (1),(2);
        """)
        class ConnectionProxy:
            def __getattr__(_, name):
                return getattr(self.db, name)
        stats.install(ConnectionProxy())

    def test_restart_and_simultaneous_visits(self):
        self.assertEqual(stats.totals(self.path), {"users":2,"groups":0})
        with ThreadPoolExecutor(max_workers=6) as pool:
            self.assertTrue(all(pool.map(lambda uid:stats.visit(self.path,uid), [1,2,3,3,4,5]*12)))
        self.db.execute("DELETE FROM tg_student_pages")
        stats.install(self.db)
        self.assertEqual(stats.totals(self.path), {"users":5,"groups":0})

    def test_active_groups(self):
        def execute(sql, expected):
            with self.db:
                self.db.execute(sql)
            self.assertEqual(stats.totals(self.path)["groups"],expected)
        execute("INSERT INTO external_group_control VALUES(-1,1,1),(-2,0,1),(-3,1,0),(90,1,1)",1)
        execute("UPDATE external_group_control SET enabled=0 WHERE chat_id=-1",0)
        execute("UPDATE external_group_control SET enabled=1 WHERE chat_id=-1",1)
        execute("UPDATE external_group_control SET is_member=0 WHERE chat_id=-1",0)
        execute("UPDATE external_group_control SET is_member=1 WHERE chat_id=-1",1)
        stats.retire_group(self.path,-1)
        execute("INSERT INTO external_group_control VALUES(-1001,1,1)",1)

    def test_interactions(self):
        ctx=SimpleNamespace(bot=SimpleNamespace(id=999,username='test_bot'))
        observe=TypeHandler(Update,stats.observer(self.path,{'apps'},lambda text,name:'@'+name in text))
        def event(uid,expected,text='',kind='group',bot=False,callback=False,reply=False):
            sender={"id":uid,"first_name":"User","is_bot":bot}
            msg={"message_id":1,"date":100,"chat":{"id":uid if kind=='private' else -1,"type":kind},"from":sender,"text":text}
            if reply:
                msg['reply_to_message']={**msg,'from':{'id':999,'is_bot':True,'first_name':'Test'}}
            data={"callback_query":{"id":"123","from":sender,"chat_instance":"test","data":"open"}} if callback else {"message":msg}
            update=Update.de_json({"update_id":1,**data},None)
            self.assertTrue(observe.check_update(update))
            asyncio.run(observe.callback(update,ctx))
            self.assertEqual(stats.totals(self.path)['users'],expected)
        event(3,2,'hello')
        event(3,2,'/apps@other_bot')
        event(3,2,'/apps',bot=True)
        event(3,3,'/apps@test_bot')
        event(3,3,'/apps')
        event(4,4,'hello','private')
        event(5,5,callback=True)
        event(5,5,callback=True)
        event(6,6,'hello @test_bot')
        event(7,7,'reply',reply=True)
        event(8,7,'/unknown')
        event(9,7,callback=True,bot=True)
        self.assertFalse(stats.present(SimpleNamespace(status="restricted",is_member=False)))
        self.assertTrue(stats.present(SimpleNamespace(status="restricted",is_member=True)))


if __name__=="__main__":
    unittest.main()


def test_weekly_scope_snapshot_deduplicates_and_preserves_history():
    import tempfile
    with tempfile.TemporaryDirectory() as folder:
        path=str(Path(folder)/'usage.sqlite')
        with sqlite3.connect(path) as db:
            db.executescript("CREATE TABLE external_group_control(chat_id INTEGER PRIMARY KEY,is_external INTEGER,is_member INTEGER,enabled INTEGER); INSERT INTO external_group_control VALUES(-1,0,1,1),(-2,1,1,1),(-3,1,1,0),(-4,1,1,1);")
            stats.install(db)
        for uid in (1,2,3,4):stats.visit(path,uid)
        for uid,kind,cid in [(1,'private',1),(1,'group',-1),(1,'group',-2),(1,'group',-4),(2,'group',-2),(3,'group',-3),(3,'group',-999),(4,'private',4),(4,'private',4)]:
            stats.remember_scope(path,uid,kind,cid)
        t=2000000000
        s=stats.weekly_snapshot(path,t)
        assert (s['total'],s['private'],s['internal'],s['external'],s['external_groups'])==(4,2,1,2,2)
        stats.visit(path,5);stats.remember_scope(path,5,'group',-2)
        assert stats.weekly_snapshot(path,t+1)==s
        new=stats.weekly_snapshot(path,t+stats.WEEK)
        assert (new['total'],new['external'])==(5,3)
        assert new['checked_at']==t+stats.WEEK
        report=stats.owner_report(new);assert 'القروبات الخارجية: 3' in report and '█' in report
        assert 'مخطط' not in report or 'القروبات' in report


def test_owner_usage_callback_private_gate():
    import ast
    source=Path("bot.py").read_text()
    tree=ast.parse(source)
    fn=next(x for x in tree.body if isinstance(x,ast.AsyncFunctionDef) and x.name=="_callback_impl")
    branch=next(x for x in fn.body if isinstance(x,ast.If) and ast.unparse(x.test)=='data == "owner_usage_weekly"'.replace('"',"'"))
    stub=ast.parse("async def invoke(update,q,uid,data):\n    pass\n").body[0]
    stub.body=[branch]
    ast.fix_missing_locations(stub)
    seen=[]
    async def answer(q,*a,**kw):seen.append("blocked")
    async def edit(text,**kw):seen.append(text)
    async def to_thread(fn,*a):return {"fixture":True}
    ns={"ChatType":SimpleNamespace(PRIVATE="private"),"is_owner":lambda u:u==123,"can_view_owner_usage":lambda u:u in (123,456),"safe_callback_answer":answer,
        "usage_stats":SimpleNamespace(weekly_snapshot=lambda p:{},owner_report=lambda s:"aggregate only"),
        "asyncio":SimpleNamespace(to_thread=to_thread),"DB_PATH":"unused",
        "InlineKeyboardMarkup":lambda x:x,"InlineKeyboardButton":lambda *a,**kw:(a,kw)}
    exec(compile(ast.Module(body=[stub],type_ignores=[]),"fixture","exec"),ns)
    for uid,kind,cid,expected in [(222,"private",222,"blocked"),(123,"group",-1,"blocked"),(123,"private",222,"blocked"),(123,"private",123,"aggregate only"),(456,"private",456,"aggregate only"),(456,"group",-1,"blocked")]:
        asyncio.run(ns["invoke"](SimpleNamespace(effective_chat=SimpleNamespace(type=kind,id=cid)),SimpleNamespace(edit_message_text=edit),uid,"owner_usage_weekly"))
        assert seen[-1]==expected


def test_usage_grant_requires_current_deputy_and_primary_owner():
    import ast
    tree=ast.parse(Path("bot.py").read_text())
    fn=next(x for x in tree.body if isinstance(x,ast.FunctionDef) and x.name=="can_view_owner_usage")
    db=sqlite3.connect(":memory:")
    db.executescript("CREATE TABLE staff_capabilities(user_id INTEGER, capability TEXT, chat_id INTEGER, granted_by INTEGER); INSERT INTO staff_capabilities VALUES(456,'owner_usage_weekly',0,123),(789,'owner_usage_weekly',0,999),(222,'stats',0,123),(333,'owner_usage_weekly',-1,123);")
    deputies={456,789,222,333}
    ns={"db":db,"OWNER_ID":123,"is_owner":lambda u:u==123,"is_deputy_owner":lambda u:u in deputies}
    exec(compile(ast.Module(body=[fn],type_ignores=[]),"fixture","exec"),ns)
    assert ns["can_view_owner_usage"](123)
    assert ns["can_view_owner_usage"](456)
    for u in (789,222,333,444):assert not ns["can_view_owner_usage"](u)
    deputies.remove(456)
    assert not ns["can_view_owner_usage"](456)
    db.close()
