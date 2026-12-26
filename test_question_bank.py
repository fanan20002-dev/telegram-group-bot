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
        bank.install(self.db)
        self.bot=Bot();self.cid=-101;self.token="test-token";self.key=lobby.link_key(self.cid,self.token)
        async def valid(bot,chat,user):return (await bot.get_chat_member(chat.id,user.id)).status=="member"
        self.app=NS(enabled=lambda cid:cid==self.cid and not getattr(self,"disabled",False),
                    uidname=lambda u:u.full_name, valid=valid, live=live, lounge=lobby, db=lambda:self.db)
        self.patchers=[
            patch.object(live,"A",self.app),patch.object(live,"BOT",self.bot),
            patch.object(live,"muted",return_value=False),
            patch.object(bank.million_result_voice,"warm"),
            patch.object(bank.million_result_voice,"audio",return_value=base64.b64encode(b"voice").decode()),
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

    async def test_quiz_two_guest_invites_many_members_synchronized_scoring_and_avatar(self):
        room=await self.begin()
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
        await self.play(2,"bank_chat_toggle")
        self.assertTrue((await self.play(2,"bank_chat",text="هلا"))["chatOpen"])
        await self.play(1,"bank_chat_toggle")
        with self.assertRaises(live.Denied):await self.play(2,"bank_chat",text="مغلق")
        await self.play(1,"bank_chat_toggle")
        self.assertFalse((await self.play(2,"bank_stop"))["host"])
        start=await self.play(1,"bank_start")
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
        for turn in range(2,11):
            await self.next_phase()
            self.assertEqual(self.s["round"],turn)
            await self.next_phase()
            self.s["deadline"]=time.monotonic()-.1
            result=await self.play(1,"bank_answer",stamp=self.s["stamp"],choice=self.s["correct"])
            self.assertEqual(result["points"],0)
        await self.next_phase()
        result=await self.play(1)
        self.assertEqual(result["phase"],"finished")
        self.assertEqual(result["winner"],answered["winner"])
        self.assertTrue((await self.play(1,"bank_photo",stamp=result["stamp"]))["photo"].startswith("data:image/jpeg;base64,"))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM tg_quiz_bank_used").fetchone()[0],10)
        self.assertNotEqual(room,await self.begin())
        self.assertEqual(len(self.s["used"]),10)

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
