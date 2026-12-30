import asyncio
import base64
import io
import sqlite3
import time
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from PIL import Image
import arcade_live as live
import arcade_lobby as lobby
import arcade_usage
import arena_bank as bank
from question_bank_data import QUESTIONS


class Bot:
    username="example_bot"
    async def send_message(self,**kwargs):
        self.last_message=kwargs
        return NS(message_id=123)
    async def edit_message_text(self,**kwargs):
        self.last_edit=kwargs
    async def get_chat_member(self,chat_id,user_id):
        status={407:"kicked",310:"left",311:"left",312:"left"}.get(user_id,"member")
        return NS(status=status,user=NS(id=user_id,is_bot=False,full_name=f"متسابق {user_id}"))
    async def get_user_profile_photos(self,uid,limit):
        return NS(photos=[[NS(width=48,height=48,file_id="p",file_size=400)]])
    async def get_file(self,file_id):
        async def image():
            buf=io.BytesIO();Image.new("RGB",(48,48),"blue").save(buf,"PNG");return buf.getvalue()
        return NS(download_as_bytearray=image,file_size=400)


class BankTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db=sqlite3.connect(":memory:")
        self.db.execute("CREATE TABLE tg_arcade_game_users(chat_id, game, user_id, PRIMARY KEY(chat_id,game,user_id))")
        self.db.execute("CREATE TABLE tg_arcade_unique_players(user_id INTEGER PRIMARY KEY)")
        bank.install(self.db)
        self.bot=Bot();self.cid=-101;self.token="test-token";self.key=lobby.link_key(self.cid,self.token)
        async def valid(bot,chat,user):return (await bot.get_chat_member(chat.id,user.id)).status=="member"
        self.recorded=[]
        self.app=NS(CORE={"game_record":lambda *args:self.recorded.append(args)},enabled=lambda cid:cid==self.cid and not getattr(self,"disabled",False),
                    uidname=lambda u:u.full_name, valid=valid, live=live, lounge=lobby, db=lambda:self.db)
        self.patchers=[
            patch.object(live,"A",self.app),patch.object(live,"BOT",self.bot),
            patch.object(live,"muted",return_value=False),
            patch.object(bank.bank_narrator,"warm"),
            patch.object(bank.bank_narrator,"ready",return_value=True),
            patch.object(bank.bank_narrator,"audio",return_value=base64.b64encode(b"voice").decode()),
            patch.object(bank,"prompt_clip",return_value=("test-recorded-clip",4.25))]
        for p in self.patchers:p.start()

    async def asyncTearDown(self):
        for s in live.ROOMS.values():
            if s.get("timer"):s["timer"].cancel()
        bank.ACTIVE.clear();live.ROOMS.clear()
        for p in reversed(self.patchers):p.stop()
        self.db.close()

    async def begin(self):
        result=await lobby.dispatch(self.app,self.bot,1,{"group":self.key,"action":"question_bank"},self.token,live.Denied)
        self.room=result["arena"];self.s=live.ROOMS[self.room]
        self.assertEqual(result["game"],"bank")
        return self.room

    async def play(self,uid,action="state",**extra):
        return await live.dispatch_with_counts(uid,dict(room=self.room,action=action,page=f"test-page-number-{uid:04}",**extra),self.token,False)

    async def tap_invite(self,uid):
        up=NS(effective_user=(await self.bot.get_chat_member(self.cid,uid)).user)
        lines=[]
        async def reply(message,**kwargs):lines.append((message,kwargs))
        up.effective_message=NS(reply_text=reply)
        await live.launch(up,NS(bot=self.bot),self.room)
        return lines[-1]

    async def next_phase(self):
        self.s["deadline"]=time.monotonic()-.03
        await bank.on_timer(self.s,self.s["version"])

    async def test_reusable_link_admits_new_guests_after_first_question(self):
        await self.begin()
        code=self.s["invite_code"]
        starting=await self.play(2,"join")
        self.assertEqual(starting["round"],1)
        self.assertNotEqual(starting["phase"],"lobby")
        self.assertFalse((await self.play(1))["invite"]["waiting"])
        before=self.s["deadline"]
        for uid in (310,311,312):
            path=await live.open_invite_link(uid,code)
            self.assertIn("/bank/",path["path"])
            joined=await self.play(uid)
            self.assertTrue(joined["joined"])
            self.assertTrue(joined["waitingRound"])
            self.assertFalse(joined["canAnswer"])
            self.assertEqual((joined["round"],joined["points"]),(1,0))
        self.assertEqual(self.s["deadline"],before)
        with self.assertRaises(live.Denied):
            await live.open_invite_link(407,code)

    async def test_quiz_two_guest_invites_many_members_synchronized_scoring_and_avatar(self):
        room=await self.begin()
        # This legacy scenario exercises all pre-start controls with an intentionally held lobby.
        guard=patch.object(bank,"ready_to_autostart",return_value=False);guard.start();self.addCleanup(guard.stop)
        self.assertEqual((await self.play(1))["share"],f"https://t.me/example_bot?start=arena_{room}")
        self.assertIn("آخر", (await self.play(1,"bank_start"))["notice"])
        with self.assertRaises(live.Denied):await self.play(310,"join")
        for uid in (310,311):
            self.assertIn("/bank/",(await self.tap_invite(uid))[1]["reply_markup"].inline_keyboard[0][0].web_app.url)
            self.assertTrue((await self.play(uid,"join"))["joined"])
        self.assertEqual((await self.tap_invite(407))[1],{})
        for uid in range(2,152):
            result=await self.play(uid,"join")
            self.assertTrue(result["joined"])
        self.assertEqual(result["count"],153)
        self.assertEqual(len(result["people"]),153)
        self.assertTrue(result["people"][0]["host"])
        self.assertIsNone((await self.play(1,roster=result["rosterVersion"]))["people"])
        self.assertFalse((await self.play(1))["chatLive"])
        with self.assertRaises(live.Denied):await self.play(1,"bank_chat_toggle",open=False)
        with self.assertRaises(live.Denied):await self.play(2,"bank_chat",text="قبل البداية")
        self.assertFalse((await self.play(2,"bank_stop"))["host"])
        start=await self.play(1,"bank_start")
        self.assertTrue(start["chatLive"])
        with self.assertRaises(live.Denied):await self.play(2,"bank_chat_toggle",open=False)
        self.assertTrue((await self.play(2,"bank_chat",text="هلا"))["chatOpen"])
        await self.play(1,"bank_chat_toggle",open=False)
        self.assertFalse((await self.play(2))["chatOpen"])
        with self.assertRaises(live.Denied):await self.play(2,"bank_chat",text="مغلق")
        await self.play(1,"bank_chat_toggle",open=True)
        self.assertTrue((await self.play(2))["chatOpen"])
        self.assertEqual(start["phase"],"reading")
        self.assertEqual(start["options"],[])
        self.assertEqual(start["playerCount"],153)
        stamp=start["stamp"]
        self.assertGreater(self.s["deadline"]-self.s["read_at"],4.25)
        self.assertEqual((await self.play(311,"bank_prompt",stamp=stamp))["audio"],"test-recorded-clip")
        self.assertEqual((await self.play(1,"bank_answer",stamp=stamp,choice=self.s["correct"]))["phase"],"reading")
        self.assertEqual((await self.tap_invite(312))[1],{})
        await self.next_phase()
        one=await self.play(1);two=await self.play(311)
        self.assertEqual(one["options"],two["options"])
        self.assertEqual(one["prompt"],two["prompt"])
        self.assertGreater(one["left"],29.7)
        self.assertIsNone(one["correct"])
        idx=self.s["correct"]
        await self.play(310,"bank_answer",stamp=stamp,choice=(idx+1)%4)
        self.assertEqual((await self.play(310,"bank_answer",stamp=stamp,choice=idx))["phase"],"open")
        answered=await self.play(311,"bank_answer",stamp=stamp,choice=idx)
        again=await self.play(1,"bank_answer",stamp=stamp,choice=idx)
        self.assertEqual(answered["points"],1)
        self.assertEqual(again["points"],0)
        self.assertEqual(again["winner"],answered["winner"])
        self.assertIn(answered["winner"].split()[0],(await self.play(1,"bank_announcement",stamp=stamp))["speech"])
        for turn in range(2,bank.ROUNDS+1):
            await self.next_phase()
            self.assertEqual(self.s["round"],turn)
            await self.next_phase()
            self.s["deadline"]=time.monotonic()-.1
            result=await self.play(1,"bank_answer",stamp=self.s["stamp"],choice=self.s["correct"])
            self.assertEqual(result["points"],0)
        await self.next_phase()
        result=await self.play(1)
        self.assertEqual(result["phase"],"finished")
        self.assertFalse(result["chatLive"])
        self.assertEqual(result["chat"],[])
        with self.assertRaises(live.Denied):await self.play(2,"bank_chat",text="بعد النهاية")
        self.assertEqual(result["winner"],answered["winner"])
        self.assertTrue((await self.play(1,"bank_photo",stamp=result["stamp"]))["photo"].startswith("data:image/jpeg;base64,"))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM tg_quiz_bank_used").fetchone()[0],bank.ROUNDS)
        self.assertNotEqual(room,await self.begin())
        self.assertEqual(len(self.s["used"]),bank.ROUNDS)

    async def test_selected_narrator_is_ready_before_start(self):
        await self.begin()
        with patch.object(bank.bank_narrator,"ready",return_value=False):
            pending=await self.play(1,"bank_start_computer")
        self.assertEqual(pending["phase"],"lobby")
        self.assertIn("صوت المذيع",pending["notice"])
        self.assertNotIn(bank.COMPUTER_ID,self.s["players"])
        self.assertEqual(bank.bank_narrator.SPEAKER,1)
        self.assertEqual(bank.spoken_name("Khaled","المتسابق"),"خالد")

    async def test_host_can_start_against_computer_and_member_can_still_join_late(self):
        await self.begin()
        cannot_start=await self.play(2,"bank_start_computer")
        self.assertEqual(cannot_start["phase"],"lobby")
        self.assertNotIn(bank.COMPUTER_ID,self.s["players"])
        first=await self.play(1,"bank_start_computer")
        self.assertEqual(first["phase"],"reading")
        self.assertEqual(first["count"],2)
        self.assertEqual(first["playerCount"],1)
        self.assertTrue(any(p["computer"] and p["name"]=="الكمبيوتر" for p in first["people"]))
        self.assertIsNone(self.s.get("computer_task"))
        with patch.object(bank.random,"uniform",return_value=0),patch.object(bank.random,"random",return_value=0):
            await self.next_phase()
            computer=self.s.get("computer_task")
            self.assertIsNotNone(computer)
            await computer
        result=await self.play(1)
        self.assertTrue(result["winnerComputer"])
        self.assertEqual(result["winner"],"الكمبيوتر")
        self.assertEqual(result["points"],0)
        joined=await self.play(2,"join")
        self.assertTrue(joined["waitingRound"])
        self.assertFalse(joined["canAnswer"])
        await self.next_phase()
        self.assertTrue((await self.play(2))["canAnswer"])
        self.assertEqual((await self.play(2))["playerCount"],2)

    async def test_computer_does_not_keep_abandoned_session_running(self):
        await self.begin()
        await self.play(1,"bank_start_computer")
        await self.next_phase()
        self.assertIsNotNone(self.s.get("computer_task"))
        res=await self.play(1,"close_page",closeMatch=self.room)
        self.assertTrue(res["closed"])
        self.assertEqual(self.s["phase"],"cancelled")
        self.assertIsNone(self.s.get("computer_task"))

    async def test_members_can_join_live_without_restarting_round_or_changing_old_scores(self):
        room=await self.begin()
        # Open the raw invitation before the second real player auto-starts.
        self.assertIn("web_app",str((await self.tap_invite(310))[1]))
        start=await self.play(2,"join")
        self.assertEqual(start["phase"],"reading")
        await self.next_phase()
        initial=await self.play(1)
        deadline=self.s["deadline"]
        room_again=await lobby.dispatch(self.app,self.bot,9,{"group":self.key,"action":"question_bank"},self.token,live.Denied)
        self.assertEqual(room_again["arena"],room)
        self.assertIn("/bank/",(await self.tap_invite(9))[1]["reply_markup"].inline_keyboard[0][0].web_app.url)
        self.assertEqual((await self.tap_invite(312))[1],{})
        with self.assertRaises(live.Denied):await self.play(310,"join")
        visitor=await self.play(9)
        self.assertTrue(visitor["canJoin"])
        self.assertFalse(visitor["joined"])
        self.assertEqual(visitor["options"],[])
        self.assertIsNone(visitor["prompt"])
        self.assertEqual(initial["share"],f"https://t.me/example_bot?start=arena_{room}")
        late=await self.play(9,"join")
        self.assertEqual((late["round"],late["count"],late["points"],late["playerCount"]),(1,3,0,2))
        self.assertTrue(late["joined"])
        self.assertTrue(late["waitingRound"])
        self.assertFalse(late["canAnswer"])
        self.assertEqual(self.s["deadline"],deadline)
        idx=self.s["correct"]
        attempt=await self.play(9,"bank_answer",stamp=initial["stamp"],choice=idx)
        self.assertEqual(attempt["phase"],"open")
        self.assertEqual(attempt["points"],0)
        self.assertNotIn(9,self.s["attempted"])
        await self.play(1,"bank_answer",stamp=initial["stamp"],choice=idx)
        await self.next_phase()
        nxt=await self.play(9)
        self.assertEqual(nxt["round"],2)
        self.assertTrue(nxt["canAnswer"])
        self.assertEqual(nxt["playerCount"],3)
        self.assertEqual((await self.play(9,"bank_prompt",stamp=nxt["stamp"]))["audio"],"test-recorded-clip")
        await self.next_phase()
        result=await self.play(9,"bank_answer",stamp=nxt["stamp"],choice=self.s["correct"])
        self.assertEqual(result["points"],1)
        self.assertEqual((await self.play(1))["points"],1)

    async def test_thirtieth_question_starts_two_person_private_tiebreak(self):
        await self.begin()
        for uid in (2,3,4):await self.play(uid,"join")
        await self.play(1,"bank_start")
        self.assertEqual((await self.play(3))["total"],30)
        self.s["round"]=29
        self.s["players"][1].update(name="خالد",correct=8,speed=15)
        self.s["players"][2].update(name="سارة",correct=8,speed=17)
        self.s["players"][3].update(name="نور",correct=8,speed=22)
        self.s["players"][4].update(name="نواف",correct=5,speed=7)
        self.s["phase"]="result"
        await self.next_phase()
        self.assertEqual(self.s["round"],30)
        self.assertEqual(self.s["phase"],"reading")
        await self.next_phase()
        idx=self.s["correct"]
        # All four can try question 30 but nobody scores.
        for uid in (1,2,3,4):
            await self.play(uid,"bank_answer",stamp=self.s["stamp"],choice=(idx+1)%4)
        self.assertEqual(self.s["phase"],"result")
        with patch.object(bank,"custom_prompt",return_value=("recorded-names",3.0)) as narration:
            await self.next_phase()
            line=narration.call_args.args[0]
            self.assertIn("خالد",line);self.assertIn("سارة",line);self.assertNotIn("نور",line)
        announced=await self.play(3)
        self.assertEqual(announced["phase"],"tie_intro")
        self.assertEqual(announced["finalists"],["خالد","سارة"])
        self.assertEqual(announced["options"],[])
        self.assertEqual((await self.play(3,"bank_prompt",stamp=announced["stamp"]))["audio"],"recorded-names")
        await self.next_phase()
        stamp=self.s["stamp"]
        self.assertEqual((await self.play(2,"bank_prompt",stamp=stamp))["audio"],"test-recorded-clip")
        self.assertEqual(await self.play(3,"bank_prompt",stamp=stamp),{"audio":None})
        self.assertIsNone((await self.play(4))["prompt"])
        client=await self.play(6,"join")
        self.assertTrue(client["joined"])
        self.assertFalse(client["canAnswer"])
        self.assertIsNone(client["prompt"])
        self.assertEqual(await self.play(6,"bank_prompt",stamp=stamp),{"audio":None})
        await self.next_phase()
        shown=await self.play(1);hidden=await self.play(3)
        self.assertEqual(shown["round"],30)
        self.assertEqual(shown["tieRound"],1)
        self.assertGreater(shown["left"],29.7)
        self.assertTrue(shown["canAnswer"])
        self.assertFalse(hidden["canAnswer"])
        self.assertEqual(hidden["options"],[])
        idx=self.s["correct"]
        skipped=await self.play(3,"bank_answer",stamp=stamp,choice=idx)
        self.assertEqual(skipped["phase"],"open")
        self.assertNotIn(3,self.s["attempted"])
        await self.play(1,"bank_answer",stamp=stamp,choice=(idx+1)%4)
        won=await self.play(2,"bank_answer",stamp=stamp,choice=idx)
        self.assertEqual(won["winner"],"سارة")
        public_result=await self.play(3)
        self.assertEqual(public_result["winner"],"سارة")
        self.assertIsNone(public_result["correct"])
        self.assertIsNone(public_result["prompt"])
        await self.next_phase()
        self.assertEqual((await self.play(3))["phase"],"finished")
        self.assertEqual((await self.play(3))["winner"],"سارة")

    async def test_no_tiebreak_correct_retries_then_records_draw(self):
        await self.begin()
        await self.play(2,"join")
        await self.play(1,"bank_start")
        self.s.update(round=bank.ROUNDS,phase="result")
        with patch.object(bank,"custom_prompt",return_value=("names",1.0)):
            await self.next_phase()
        for attempt in range(1,bank.MAX_TIE_QUESTIONS+1):
            await self.next_phase()
            self.assertEqual(self.s["tie_round"],attempt)
            await self.next_phase()
            await self.next_phase()
        await self.next_phase()
        result=await self.play(1)
        self.assertEqual(result["phase"],"finished")
        self.assertIsNone(result["winner"])
        self.assertIn("التعادل",result["notice"])
        self.assertEqual({event[2]:event[5] for event in self.recorded},{1:0,2:0})

    async def test_group_withdrawal_is_only_charged_once_and_winner_awarded(self):
        await self.begin()
        await self.play(2,"join")
        await self.play(2,"close_page",closeMatch=self.room)
        bank.finish(self.s,winner=1)
        bank.finish(self.s,winner=1)
        self.assertEqual([(r[1],r[2],r[5],r[6]) for r in self.recorded],
                         [("bank:"+self.room,2,-1,False),("bank:"+self.room,1,3,True)])

    async def test_waiting_expiry_has_no_ranking_score(self):
        await self.begin()
        self.s["deadline"]=time.monotonic()-1
        await self.play(1)
        self.assertEqual(self.recorded,[])

    async def test_group_waits_four_minutes_and_auto_starts_at_two_players(self):
        await self.begin()
        self.assertAlmostEqual(self.s["deadline"]-time.monotonic(),240,delta=1)
        self.assertEqual((await self.play(1))["phase"],"lobby")
        self.assertIn("بانتظار اللاعبين",self.bot.last_message["text"])
        self.assertEqual((await self.play(2,"join"))["phase"],"reading")
        await asyncio.sleep(0)
        self.assertEqual(self.bot.last_edit["message_id"],123)
        self.assertIn("المسابقة جارية • الانضمام مفتوح",self.bot.last_edit["text"])
        self.assertEqual(self.bot.last_message["reply_markup"],self.bot.last_edit["reply_markup"])
        self.assertEqual((await self.play(1))["total"],30)

    async def test_owner_controls_and_no_outside_creation(self):
        await self.begin()
        with self.assertRaises(live.Denied):
            await lobby.dispatch(self.app,self.bot,310,{"group":self.key,"action":"question_bank"},self.token,live.Denied)
        self.assertEqual((await self.play(1,"bank_stop"))["phase"],"cancelled")
        self.assertTrue((await self.play(1))["stoppedByHost"])
        await self.begin()
        self.disabled=True
        bank.drop(self.cid)
        with self.assertRaises(live.Denied):await self.play(1)

    def test_catalog(self):
        self.assertEqual(len(QUESTIONS),1000)
        self.assertEqual(len({q.key for q in QUESTIONS}),1000)
        self.assertFalse(any(q.topic=="math" for q in QUESTIONS))
        for q in QUESTIONS:
            self.assertFalse(any(x.isnumeric() for x in q.prompt+q.answer+"".join(q.wrong)))
            self.assertEqual(len({q.answer,*q.wrong}),4)
        self.assertTrue({"flag","ocean","river","leaders","poetry","capitals"}<={q.topic for q in QUESTIONS})
