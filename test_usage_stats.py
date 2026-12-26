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
