import json
import asyncio
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch
import uuid
import quiz_scheduler as q

class FakeBot:
    def __init__(self): self.events=[];self.status="creator";self.fail=None;self.id=321
    async def get_chat_member(self,chat,owner):return NS(status=self.status)
    async def send_message(self,**kwargs):
        self.events.append(("message",kwargs))
        return NS(message_id=len(self.events))
    async def pin_chat_message(self,**kwargs):
        self.events.append(("pin",kwargs));return True
    async def send_photo(self,**kwargs):
        self.events.append(("photo",dict(kwargs,photo=kwargs["photo"].read())))
        return NS(message_id=len(self.events))
    async def send_poll(self,correct_option_ids=None,allows_revoting=None,**kwargs):
        if self.fail:raise self.fail
        self.events.append(("poll",dict(kwargs,correct_option_ids=correct_option_ids,allows_revoting=allows_revoting)))
        return NS(message_id=len(self.events),poll=NS(id=f"p{len(self.events)}"))

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.path=str(Path(self.tmp.name)/"bot.db")
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript("""CREATE TABLE watched_groups(chat_id INTEGER PRIMARY KEY,title TEXT);
                CREATE TABLE external_group_control(chat_id INTEGER PRIMARY KEY,is_external INTEGER,enabled INTEGER,is_member INTEGER);
                INSERT INTO watched_groups VALUES(-1,'تجربه'),(-2,'خارجي'),(-3,'موقوف');
                INSERT INTO external_group_control VALUES(-1,0,1,1),(-2,1,1,1),(-3,0,0,1);""")
            q.install(db);db.commit()
        self.owner=111
        self.now=int(datetime(2027,1,1,8,15,tzinfo=timezone.utc).timestamp())
    def tearDown(self):self.tmp.cleanup()
    def body(self,chat="-1",questions=None,**extra):
        return dict(request_id=str(uuid.uuid4()),chat=chat,title="اختبار",questions=questions or q.preset()[:2],interval=30,days=1,start_at=None,announcement=True,**extra)
    def send(self,bot,t):
        with patch.object(q.time,"time",return_value=t):
            return asyncio.run(q.send_one(self.path,bot,self.owner,t))
    def test_full_30_question_test_and_top_5(self):
        self.assertEqual(q.register_test_once(self.path,self.owner,self.now),"scheduled")
        self.assertEqual(q.register_test_once(self.path,self.owner,self.now),"already_registered")
        jobs=q.catalog(self.path,self.owner)["jobs"];self.assertEqual(len(jobs),1);ident=jobs[0]["id"]
        bot=FakeBot();initial=self.now+5
        self.assertTrue(self.send(bot,initial));self.assertEqual(bot.events[0][0],"message")
        self.assertIn("30 سؤالًا",bot.events[0][1]["text"])
        self.assertIn("الأصوات غير مجهولة",bot.events[0][1]["text"])
        self.assertFalse(self.send(bot,initial+29))
        for i,question in enumerate(q.preset()):
            t=initial+30*(i+1)
            self.assertTrue(self.send(bot,t))
            event=bot.events[-1]
            self.assertEqual(event[0],"poll")
            params=event[1];self.assertEqual(params["chat_id"],-1)
            self.assertEqual(params["open_period"],30);self.assertFalse(params["is_anonymous"]);self.assertFalse(params["allows_revoting"])
            self.assertEqual(params["correct_option_ids"],[question["correct"]]);self.assertEqual(params["type"],"quiz")
            self.assertEqual(params["options"],question["options"])
            for n in range(1,8):
                user=NS(id=n,full_name=f"مشارك {n}",is_bot=False)
                correct=i<(31-n)
                choice=question["correct"] if correct else (question["correct"]+1)%4
                ans=NS(user=user,poll_id=f"p{len(bot.events)}",option_ids=(choice,))
                q.store_vote(self.path,ans,received_ms=t*1000+n*100)
                q.store_vote(self.path,ans,received_ms=t*1000+n*100+10)
            q.store_poll(self.path,NS(id=f"p{len(bot.events)}",options=[NS(voter_count=1)]*4,total_voter_count=7,is_closed=True))
        result_due=initial+31*30+5
        self.assertFalse(self.send(bot,result_due-1))
        self.assertTrue(self.send(bot,result_due));self.assertEqual(len(bot.events),32)
        self.assertIn("مشارك 1 — 30/30",bot.events[-1][1]["text"])
        self.assertIn("مشارك 5 — 26/30",bot.events[-1][1]["text"])
        self.assertIn("مشارك 6",bot.events[-1][1]["text"])
        self.assertIn("المركز الأول",bot.events[-1][1]["text"])
        self.assertIn("قروبات الابتكار",bot.events[-1][1]["text"])
        self.assertEqual(q.detail(self.path,self.owner,ident)["status"],"complete")
        self.assertEqual(len(q.detail(self.path,self.owner,ident)["leaders"][0]["top"]),7)
        self.assertFalse(self.send(bot,result_due+3600))
    def test_scope_idempotency_and_cancellation(self):
        for cid in ("-2","-3","-4"):
            with self.assertRaises(PermissionError):q.create(self.path,self.owner,self.body(cid),self.now)
        body=self.body();a=q.create(self.path,self.owner,body,self.now)
        b=q.create(self.path,self.owner,body,self.now);self.assertEqual(a["id"],b["id"])
        with self.assertRaises(ValueError):q.create(self.path,self.owner,self.body(),self.now)
        with self.assertRaises(PermissionError):q.cancel(self.path,333,a["id"])
        q.cancel(self.path,self.owner,a["id"])
        self.assertFalse(self.send(FakeBot(),self.now+10))
    def test_unknown_delivery_and_restart_do_not_retry(self):
        body=self.body();body["announcement"]=False
        a=q.create(self.path,self.owner,body,self.now)
        bot=FakeBot();bot.fail=TimeoutError("uncertain")
        self.send(bot,self.now+5)
        self.assertEqual(q.detail(self.path,self.owner,a["id"])["status"],"attention")
        self.assertFalse(self.send(FakeBot(),self.now+100))
        q.cancel(self.path,self.owner,a["id"])
        b=q.create(self.path,self.owner,self.body(),self.now)
        self.assertIsNotNone(q.claim(self.path,self.owner,self.now+5))
        q.recover(self.path)
        self.assertEqual(q.detail(self.path,self.owner,b["id"])["items"][0]["status"],"uncertain")
        self.assertFalse(self.send(FakeBot(),self.now+6))
    def test_owner_creator_checked_and_ambiguous_group(self):
        a=q.create(self.path,self.owner,self.body(),self.now);bot=FakeBot();bot.status="administrator"
        self.send(bot,self.now+5);self.assertFalse(bot.events)
        self.assertEqual(q.detail(self.path,self.owner,a["id"])["status"],"attention")
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("UPDATE external_group_control SET is_external=0 WHERE chat_id=-2");db.execute("UPDATE watched_groups SET title='تجربة' WHERE chat_id=-2");db.commit()
        self.assertEqual(q.register_test_once(self.path,self.owner,self.now),"no_unique_group")
        self.assertEqual(q.register_test_once(self.path,self.owner,self.now),"already_registered")
    def test_invite_hash_matches_only_target_and_blocks_external(self):
        import hashlib
        token="+synthetic-invite"
        digest=hashlib.sha256(token.encode()).hexdigest()
        with q.connection(self.path,True) as db:
            db.execute("CREATE TABLE group_link_directory(chat_id INTEGER,invite_link TEXT)")
            db.execute("INSERT INTO group_link_directory VALUES(-2,?)",("https://t.me/"+token,))
            self.assertIsNone(q.resolve_test_group(db,digest))
            db.execute("UPDATE group_link_directory SET chat_id=-1")
            db.execute("UPDATE watched_groups SET title='اسم مختلف' WHERE chat_id=-1")
            self.assertEqual(q.resolve_test_group(db,digest),-1)
            db.execute("INSERT INTO group_link_directory VALUES(-2,?)",("https://t.me/joinchat/"+token[1:],))
            self.assertIsNone(q.resolve_test_group(db,digest))
    def test_explicit_end_only_stops_target_and_posts_partial_leaders(self):
        body=self.body();a=q.create(self.path,self.owner,body,self.now)
        target="4c299f22-bbe6-4e78-9e63-1ed238983fe7"
        with q.connection(self.path,True) as db:
            db.execute("UPDATE scheduled_quiz_items SET job_id=? WHERE job_id=?",(target,a["id"]))
            db.execute("UPDATE scheduled_quiz_jobs SET id=? WHERE id=?",(target,a["id"]))
        bot=FakeBot()
        self.send(bot,self.now+5);self.send(bot,self.now+35)
        user=NS(id=1,full_name="مشارك أول",is_bot=False)
        q.store_vote(self.path,NS(user=user,poll_id="p2",option_ids=(q.preset()[0]["correct"],)),received_ms=(self.now+36)*1000)
        async def stop_poll(**kwargs):
            return NS(id="p2",options=[NS(voter_count=1)]*4,total_voter_count=1,is_closed=True)
        bot.stop_poll=stop_poll
        status=asyncio.run(q.end_test_once(self.path,bot,self.owner,self.now+40))
        self.assertEqual(status,"stopped_results_confirmed")
        self.assertIn("انتهت تجربة المسابقة",bot.events[-1][1]["text"])
        self.assertIn("مشارك أول — 1 إجابة صحيحة",bot.events[-1][1]["text"])
        self.assertEqual(q.detail(self.path,self.owner,target)["status"],"cancelled")
        self.assertFalse(self.send(bot,self.now+100))
        self.assertEqual(asyncio.run(q.end_test_once(self.path,bot,self.owner,self.now+41)),"already_stopped_results_confirmed")
        self.assertEqual(len(bot.events),3)
    def test_forum_scope_and_exact_midnight_only_with_approval(self):
        with q.connection(self.path,True) as db:
            db.execute("UPDATE watched_groups SET title='ملتقى الابتكار الطلابي👥' WHERE chat_id=-1")
            db.execute("INSERT INTO watched_groups VALUES(-4,'قروب آخر')")
            db.execute("INSERT INTO external_group_control VALUES(-4,0,1,1)")
        with closing(sqlite3.connect(self.path)) as db:q.enable_forum_scope(db)
        self.assertEqual(q.catalog(self.path,self.owner)["groups"],[])
        bot=FakeBot()
        with patch.object(q,"FORUM_ANNOUNCEMENT_APPROVED",False):
            self.assertEqual(asyncio.run(q.bind_forum_and_register(self.path,bot,self.owner,self.now)),"forum_bound_waiting_approval")
        self.assertEqual(q.catalog(self.path,self.owner)["groups"],[{"id":"-1","title":"ملتقى الابتكار الطلابي👥"}])
        self.assertEqual(q.catalog(self.path,self.owner)["jobs"],[])
        with self.assertRaises(PermissionError):q.create(self.path,self.owner,self.body("-4"),self.now)
        preset_path=Path(self.tmp.name)/"quiz_general_30.json";preset_path.write_text(q.PRESET.read_text())
        asset=q.announcement_asset_path(self.path,"forum_midnight_announcement.jpg");asset.parent.mkdir();asset.write_bytes(b"fixture")
        with patch.object(q,"FORUM_ANNOUNCEMENT_APPROVED",True),patch.object(q,"PRESET",preset_path),patch.object(q,"materialize_forum_announcement",return_value=("منتصف الليل","forum_midnight_announcement.jpg")):
            self.assertEqual(asyncio.run(q.bind_forum_and_register(self.path,bot,self.owner,self.now)),"forum_midnight_scheduled")
            self.assertEqual(asyncio.run(q.bind_forum_and_register(self.path,bot,self.owner,self.now)),"forum_midnight_already_active")
            jobs=q.catalog(self.path,self.owner)["jobs"];self.assertEqual(len(jobs),1)
            self.assertEqual(jobs[0]["start_at"],q.FORUM_START)
            self.assertFalse(self.send(bot,q.FORUM_AFTERNOON_AT-1))
            with patch.dict("os.environ",{"DURR_FORUM_AFTERNOON_WELCOME_NAME":"🎊 『 عضوة & اختبار 』 🎊"}):
                self.assertTrue(self.send(bot,q.FORUM_AFTERNOON_AT))
            self.assertEqual(bot.events[-1][0],"message")
            self.assertEqual(bot.events[-1][1]["chat_id"],-1)
            self.assertIn("12:00 ص",bot.events[-1][1]["text"])
            self.assertIn("٩ مساءً",bot.events[-1][1]["text"])
            self.assertIn("🎊 『 عضوة &amp; اختبار 』 🎊",bot.events[-1][1]["text"])
            self.assertIn("مساعدةً لمالك ملتقى الابتكار الطلابي",bot.events[-1][1]["text"])
            self.assertEqual(len(bot.events),1)
            self.assertFalse(self.send(bot,q.FORUM_AFTERNOON_AT+1))
            self.assertFalse(self.send(bot,q.FORUM_ANNOUNCE_AT-1));self.assertTrue(self.send(bot,q.FORUM_ANNOUNCE_AT))
            self.assertEqual(bot.events[-2][0],"photo")
            self.assertIn("منتصف الليل",bot.events[-2][1]["caption"])
            self.assertEqual(bot.events[-2][1]["chat_id"],-1)
            self.assertEqual(bot.events[-1][0],"pin");self.assertEqual(bot.events[-1][1]["chat_id"],-1)
            self.assertFalse(self.send(bot,q.FORUM_ANNOUNCE_AT+30))
            with q.connection(self.path,True) as db:
                db.execute("CREATE TABLE member_activity(chat_id INTEGER,user_id INTEGER,display_name TEXT)")
                db.executemany("INSERT INTO member_activity VALUES(?,?,?)",[(-1,1,"مشارك"),(-4,2,"خارجي لا يذكر"),(-1,777000,"خدمة")])
            self.assertFalse(self.send(bot,q.FORUM_TAG_AT-1));self.assertTrue(self.send(bot,q.FORUM_TAG_AT))
            self.assertEqual(bot.events[-1][0],"message")
            self.assertIn("ستبدأ مسابقة",bot.events[-1][1]["text"])
            self.assertIn("مشارك",bot.events[-1][1]["text"])
            self.assertNotIn("خارجي لا يذكر",bot.events[-1][1]["text"])
            self.assertNotIn("خدمة",bot.events[-1][1]["text"])
            self.assertEqual(bot.events[-1][1]["chat_id"],-1)
            self.assertFalse(self.send(bot,q.FORUM_START-1));self.assertTrue(self.send(bot,q.FORUM_START))
            self.assertEqual(bot.events[-1][0],"poll")
    def test_afternoon_adds_to_existing_batch_once_and_recovery_preserves_evening(self):
        with q.connection(self.path,True) as db:
            db.execute("UPDATE watched_groups SET title='ملتقى الابتكار الطلابي👥' WHERE chat_id=-1")
        bot=FakeBot()
        with patch.object(q,"materialize_forum_announcement",return_value=("منتصف الليل","forum_midnight_announcement.jpg")):
            asset=q.announcement_asset_path(self.path,"forum_midnight_announcement.jpg");asset.parent.mkdir();asset.write_bytes(b"fixture")
            self.assertEqual(asyncio.run(q.bind_forum_and_register(self.path,bot,self.owner,self.now)),"forum_midnight_scheduled")
            jobs=q.catalog(self.path,self.owner)["jobs"];ident=jobs[0]["id"]
            # Simulate the earlier deployed 2 PM reminder before the owner advanced it.
            with q.connection(self.path,True) as db:db.execute("UPDATE scheduled_quiz_items SET due_at=? WHERE job_id=? AND position=-3",(q.FORUM_AFTERNOON_OLD_AT,ident))
            self.assertEqual(asyncio.run(q.bind_forum_and_register(self.path,bot,self.owner,self.now)),"forum_midnight_already_active")
            self.assertEqual(asyncio.run(q.bind_forum_and_register(self.path,bot,self.owner,self.now)),"forum_midnight_already_active")
            self.assertEqual(len(q.catalog(self.path,self.owner)["jobs"]),1)
            with q.connection(self.path) as db:
                self.assertEqual(db.execute("SELECT due_at FROM scheduled_quiz_items WHERE job_id=? AND position=-3",(ident,)).fetchone()[0],q.FORUM_AFTERNOON_AT)
            self.assertEqual(q.claim(self.path,self.owner,q.FORUM_AFTERNOON_AT)["position"],-3)
            q.recover(self.path)
            self.assertFalse(self.send(bot,q.FORUM_AFTERNOON_AT+1))
            self.assertTrue(self.send(bot,q.FORUM_ANNOUNCE_AT))
            self.assertEqual([e[0] for e in bot.events],["photo","pin"])
            with q.connection(self.path) as db:
                self.assertEqual(db.execute("SELECT status FROM scheduled_quiz_items WHERE job_id=? AND position=-3",(ident,)).fetchone()[0],"partial")
    def test_chained_photo_quiz_starts_only_ten_minutes_after_confirmed_result(self):
        from telegram.error import RetryAfter
        parent_key=str(uuid.uuid5(uuid.NAMESPACE_URL,"durr-forum-quiz-2027-01-02-midnight"))
        body=self.body();body["request_id"]=parent_key;body["announcement"]=False
        parent=q.create(self.path,self.owner,body,self.now)
        questions=q.preset()
        for i in range(13):
            questions[i]["image"]=f"q{i+1:02}.jpg"
            questions[i]["credit"]="Fixture / CC0"
            photo=q.pair_image_path(self.path,questions[i]["image"]);photo.parent.mkdir(parents=True,exist_ok=True);photo.write_bytes(b"fixture")
        child=q.register_second_chain(self.path,self.owner,questions,"Fixture credit",self.now)
        self.assertEqual(child["status"],"waiting")
        self.assertEqual(q.register_second_chain(self.path,self.owner,questions,"Fixture credit",self.now)["status"],"already_waiting")
        with q.connection(self.path) as db:
            self.assertEqual(db.execute("SELECT start_at FROM scheduled_quiz_jobs WHERE id=?",(child["id"],)).fetchone()[0],0)
        bot=FakeBot();self.send(bot,self.now+5);self.send(bot,self.now+35)
        self.assertFalse(self.send(bot,self.now+69))
        self.assertTrue(self.send(bot,self.now+70))
        self.assertIn("تحدٍّ جديد بعد ١٠ دقائق",bot.events[-1][1]["text"])
        self.assertTrue(self.send(bot,self.now+70))
        self.assertIn("بعد ١٠ دقائق",bot.events[-1][1]["text"])
        self.assertIn("الجمعة",bot.events[-1][1]["text"])
        self.assertFalse(self.send(bot,self.now+669))
        bot.fail=RetryAfter(2)
        self.assertTrue(self.send(bot,self.now+670))
        self.assertEqual(bot.events[-1][0],"photo")
        bot.fail=None
        self.assertFalse(self.send(bot,self.now+672))
        self.assertTrue(self.send(bot,self.now+673))
        self.assertEqual(bot.events[-1][0],"poll")
        self.assertEqual(len([e for e in bot.events if e[0]=="photo"]),1)
        self.assertEqual(bot.events[-1][1]["open_period"],30)
        self.assertEqual(bot.events[-1][1]["reply_to_message_id"],5)
        self.assertEqual(bot.events[-1][1]["chat_id"],-1)
    def test_revise_waiting_chain_without_recreating_or_rescheduling(self):
        body=self.body();body["request_id"]=str(uuid.uuid5(uuid.NAMESPACE_URL,"durr-forum-quiz-2027-01-02-midnight"))
        parent=q.create(self.path,self.owner,body,self.now)
        questions=q.preset()
        for i in range(13):questions[i]["image"]=f"q{i+1:02}.jpg"
        child=q.register_second_chain(self.path,self.owner,questions,"Fixture credit",self.now)
        old=[dict(v) for v in questions]
        for v in old[8:]:v.pop("image",None)
        with q.connection(self.path,True) as db:
            db.execute("UPDATE scheduled_quiz_jobs SET questions=? WHERE id=?",(json.dumps(old),child["id"]))
            db.execute("UPDATE scheduled_quiz_announcements SET caption='٨ صور' WHERE job_id=?",(child["id"],))
        result=q.register_second_chain(self.path,self.owner,questions,"New credits",self.now)
        self.assertEqual(result,{"status":"waiting_updated_13_photos","id":child["id"]})
        self.assertEqual(q.register_second_chain(self.path,self.owner,questions,"New credits",self.now)["status"],"already_waiting")
        with q.connection(self.path) as db:
            row=db.execute("SELECT * FROM scheduled_quiz_jobs WHERE id=?",(child["id"],)).fetchone()
            self.assertEqual(row["start_at"],0)
            self.assertEqual(sum("image" in v for v in json.loads(row["questions"])),13)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM scheduled_quiz_jobs").fetchone()[0],2)
            self.assertEqual(db.execute("SELECT gap_sec FROM scheduled_quiz_chains WHERE child_id=?",(child["id"],)).fetchone()[0],600)
            self.assertIn("١٣",db.execute("SELECT caption FROM scheduled_quiz_announcements WHERE job_id=?",(child["id"],)).fetchone()[0])
            self.assertEqual(db.execute("SELECT body FROM scheduled_quiz_credits WHERE job_id=?",(child["id"],)).fetchone()[0],"New credits")
        with self.assertRaises(ValueError):q.validate_photo_questions(old)
    def test_chain_cancel_and_ten_leader_style(self):
        body=self.body();body["request_id"]=str(uuid.uuid5(uuid.NAMESPACE_URL,"durr-forum-quiz-2027-01-02-midnight"))
        a=q.create(self.path,self.owner,body,self.now)
        questions=q.preset()
        for i in range(13):questions[i]["image"]=f"q{i+1:02}.jpg"
        child=q.register_second_chain(self.path,self.owner,questions,"Fixture credit",self.now)
        q.cancel(self.path,self.owner,a["id"])
        self.assertEqual(q.detail(self.path,self.owner,child["id"])["status"],"cancelled")
        text=q.results_html("تحدي",[{"name":f"مشارك {i}","score":30-i} for i in range(1,11)],30,continuation=True,now=q.FORUM_START)
        for word in ("🏆 <b>المركز الأول","🥈 <b>المركز الثاني","🥉 <b>المركز الثالث","١٠. مشارك 10","السبت 02/01/2027م | الساعة 12:00 ص","برعاية بوت درع القروبات","نلتقي بكم في تحدٍّ جديد بعد ١٠ دقائق"):
            self.assertIn(word,text)
    def test_daily_repeat_and_delayed_next(self):
        body=self.body();body["days"]=2;body["announcement"]=False
        a=q.create(self.path,self.owner,body,self.now);bot=FakeBot()
        self.send(bot,self.now+20)
        self.assertFalse(self.send(bot,self.now+49))
        self.assertTrue(self.send(bot,self.now+50))
        self.assertFalse(self.send(bot,self.now+84));self.assertTrue(self.send(bot,self.now+85))
        self.assertEqual(len(bot.events),3)
        self.assertFalse(self.send(bot,self.now+86404));self.assertTrue(self.send(bot,self.now+86405))
    def test_retry_after_preserves_question_order_and_interval(self):
        from telegram.error import RetryAfter
        body=self.body(questions=q.preset()[:3]);body["announcement"]=False
        a=q.create(self.path,self.owner,body,self.now)
        bot=FakeBot();bot.fail=RetryAfter(45)
        self.assertTrue(self.send(bot,self.now+5))
        bot.fail=None
        self.assertFalse(self.send(bot,self.now+35))
        self.assertTrue(self.send(bot,self.now+51))
        self.assertIn("1/3",bot.events[-1][1]["question"])
        self.assertFalse(self.send(bot,self.now+80))
        self.assertTrue(self.send(bot,self.now+81))
        self.assertIn("2/3",bot.events[-1][1]["question"])
        self.assertFalse(self.send(bot,self.now+110))
        self.assertTrue(self.send(bot,self.now+111))
        self.assertIn("3/3",bot.events[-1][1]["question"])
        self.assertFalse(self.send(bot,self.now+145))
        self.assertTrue(self.send(bot,self.now+146))
        self.assertEqual(q.detail(self.path,self.owner,a["id"])["status"],"complete")
    def test_invalid_question_and_late_queue(self):
        bad=self.body(questions=[{"question":"a","options":["x","x"],"correct":0}])
        with self.assertRaises(ValueError):q.create(self.path,self.owner,bad,self.now)
        a=q.create(self.path,self.owner,self.body(),self.now)
        self.assertFalse(self.send(FakeBot(),self.now+306))
        self.assertEqual(q.detail(self.path,self.owner,a["id"])["status"],"attention")
if __name__=="__main__":unittest.main()
