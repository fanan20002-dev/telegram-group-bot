"""Virtual wallet, checkpoint, nonnumeric bank and same-screen rematch."""
import asyncio
import io
import wave
import base64
import sqlite3
import time
import unittest
from types import SimpleNamespace as N
from unittest.mock import AsyncMock, Mock, patch

import arcade_live as live
import arcade_million as million
import arena_finish
import million_balance as wallet
from arcade_million_bank import GENERAL_LOOKUP


class WalletRules(unittest.TestCase):
    def test_losses_are_retained_but_never_empty_the_game_session(self):
        p=wallet.new("عضو")
        self.assertEqual(p["provisional"],50000)
        for _ in range(2):
            wallet.apply_answer(p,False)
            self.assertEqual(p["delta"],-25000)
        self.assertEqual((p["status"],p["provisional"]),("active",0))
        for _ in range(3):wallet.apply_answer(p,True)
        self.assertEqual(p["provisional"],25000)

    def test_perfect_path_checkpoint_and_one_million(self):
        p=wallet.new("عضو")
        for _ in range(15):wallet.apply_answer(p,True)
        self.assertEqual(p["provisional"],500000)
        self.assertTrue(p["decision"])
        self.assertTrue(wallet.decide(p,False))
        for _ in range(10):wallet.apply_answer(p,True)
        self.assertEqual((p["status"],p["earned"],p["solved"]),("winner",1000000,25))
        q=wallet.new("عضو")
        for _ in range(15):wallet.apply_answer(q,True)
        self.assertTrue(wallet.decide(q,True))
        self.assertFalse(wallet.decide(q,True))
        self.assertEqual((q["status"],q["earned"]),("cashed",500000))

    def test_bank_has_five_large_digit_free_pools(self):
        self.assertGreater(sum(map(len,GENERAL_LOOKUP)),680)
        self.assertTrue(all(len(x)>65 for x in GENERAL_LOOKUP))
        for pool in GENERAL_LOOKUP:
            for item in pool.values():
                self.assertFalse(any(ch.isnumeric() for ch in " ".join((item.prompt,item.answer,*item.wrong))))

    def test_presenter_enunciates_more_slowly_than_normal_arabic_voice(self):
        text="ما المدينة التي تقع على ضفاف نهر الدانوب؟"
        normal=arena_finish.speech_wav(text)
        medium,sec=arena_finish.quiz_prompt(text)
        with wave.open(io.BytesIO(base64.b64decode(normal))) as wav:
            self.assertGreater(sec,wav.getnframes()/wav.getframerate())
        with wave.open(io.BytesIO(base64.b64decode(medium))) as wav:
            self.assertEqual(wav.getsampwidth(),1)


class WalletSession(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db=sqlite3.connect(":memory:")
        self.db.execute("""CREATE TABLE tg_arcade_v2_score_events(
          chat_id,event_id,user_id,display_name,game,points,won,play_date,UNIQUE(chat_id,event_id,user_id))""")
        self.addCleanup(self.db.close)
        self.arc=N(enabled=lambda c: True,uidname=lambda user:user.full_name,group=N(SESSIONS={}),
                   extra=N(total=lambda *a:0,score_changed=Mock()))
        self.bot=N(username="testbot",send_message=AsyncMock())
        self.chat=N(id=-100212,type="supergroup")
        self.u=[N(id=i,full_name=f"لاعب {i}") for i in (1,2,3)]
        for ctx in (patch.object(million,"SESSIONS",{}),patch.object(million,"TIMERS",{}),
                    patch.object(live,"ROOMS",{}),patch.object(million,"A",self.arc),patch.object(million,"CORE",{}),
                    patch.object(million.arena_quiz_voice,"load",return_value=("AA==",.7))):
            ctx.start();self.addCleanup(ctx.stop)
        million.install(self.arc,{"db":self.db,"now":lambda:"today","GAME_LABELS":{},"game_day":lambda:N(isoformat=lambda:"today")})
        self.s=dict(cid=self.chat.id,chat=self.chat,bot=self.bot,id="original",stamp="old",starter=1,
                    phase="lobby",round=0,players={},mid=0,visual=False)
        million.SESSIONS[self.chat.id]=self.s
        live.invitation(self.s,"million")
        self.db.execute("INSERT INTO tg_million_games(chat_id,session,started_at,status,starter) VALUES(?,?,?,'lobby',?)",(self.chat.id,"original","today",1))
        for u in self.u[:2]:million.add_player(self.s,u)
        await million.begin(self.s)

    async def asyncTearDown(self):
        for s in tuple(million.SESSIONS.values()):million.cancel_timer(s)

    async def answer(self,s,choices):
        await million.open_question(s)
        first=True
        for i,correct in enumerate(choices,1):
            p=s["players"][i]
            if p["status"]!="active":continue
            s["answers"][i]=s["correct"] if correct else (s["correct"]+1)%4
            if correct and first:s["first"]=i;first=False
        await million.resolve(s)

    async def test_wallet_deduction_and_final_earnings_are_independent(self):
        for n in range(25):
            await self.answer(self.s,(True,n!=0))
            if n==0:
                self.assertEqual(million.view(self.s,1)["prize"],50000)
                self.assertEqual(million.view(self.s,2)["prize"],25000)
            if self.s["phase"]=="decision":
                for i in (1,2):
                    if self.s["players"][i]["decision"]:
                        await million.play(self.s,self.u[i-1],"keep_playing",self.s["stamp"])
            if self.s["phase"]=="between":await million.advance(self.s)
        self.assertEqual(million.view(self.s,1)["prize"],1000000)
        self.assertEqual(million.view(self.s,2)["prize"],925000)
        self.assertTrue(million.view(self.s,2)["canReplay"])
        self.assertEqual(self.s["phase"],"finished")
        self.assertEqual(self.db.execute("SELECT earned FROM tg_million_players WHERE session='original' ORDER BY user_id").fetchall(),[(1000000,),(925000,)])

    async def test_take_checkpoint_then_replay_immediately_without_group_post(self):
        for n in range(15):
            await self.answer(self.s,(True,True))
            if self.s["phase"]=="between":await million.advance(self.s)
        self.assertEqual(self.s["phase"],"decision")
        self.assertTrue(million.view(self.s,1)["cashout"])
        for u in self.u[:2]:
            await million.play(self.s,u,"cashout",self.s["stamp"])
        self.assertEqual(million.view(self.s,1)["prize"],500000)
        self.assertEqual(self.s["phase"],"finished")
        self.assertNotIn("go",await million.replay(self.s,self.u[2]))
        result=await million.replay(self.s,self.u[0])
        self.assertEqual(result["state"]["phase"],"reading")
        self.assertEqual(result["state"]["prize"],50000)
        self.assertNotEqual(result["go"],"original")
        other=await million.replay(self.s,self.u[1])
        self.assertEqual(other["go"],result["go"])
        self.assertEqual(other["state"]["count"],2)
        self.bot.send_message.assert_not_awaited()
