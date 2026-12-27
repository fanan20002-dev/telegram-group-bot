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
import arcade_season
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
        arcade_season.install(self.db)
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
        million.install(self.arc,{"db":self.db,"now":lambda:"today","GAME_LABELS":{},"game_day":lambda:N(isoformat=lambda:"today"),"game_record":lambda cid,event,uid,name,game,points,won:arcade_season.record(self.db,cid,event,uid,name,game,points,"2026-12-28")})
        self.s=dict(cid=self.chat.id,chat=self.chat,bot=self.bot,id="original",stamp="old",starter=1,
                    phase="lobby",round=0,players={},mid=0,visual=False)
        million.SESSIONS[self.chat.id]=self.s
        live.invitation(self.s,"million")
        self.db.execute("INSERT INTO tg_million_games(chat_id,session,started_at,status,starter) VALUES(?,?,?,'lobby',?)",(self.chat.id,"original","today",1))
        for u in self.u[:2]:million.add_player(self.s,u)
        await million.begin(self.s)

    async def asyncTearDown(self):
        for s in tuple(million.SESSIONS.values()):
            million.cancel_timer(s);million.cancel_computer(s)

    async def open_for_players(self,s):
        await million.open_question(s)
        if s["phase"]=="preview":
            for u in self.u[:2]:
                await million.play(s,u,"quiz_ready",s["stamp"])
            await million.activate_question(s)

    async def answer(self,s,choices):
        await self.open_for_players(s)
        # Exercise the real arrival-order scoring path, not parallel correct submissions.
        for i,correct in sorted(enumerate(choices,1),key=lambda row:row[1]):
            if s["phase"]!="open":break
            p=s["players"][i]
            if p["status"]!="active":continue
            option=s["correct"] if correct else (s["correct"]+1)%4
            await million.play(s,self.u[i-1],str(option),s["stamp"])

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
        self.assertEqual(million.view(self.s,2)["prize"],25000)
        self.assertTrue(million.view(self.s,2)["canReplay"])
        self.assertEqual(self.s["phase"],"finished")
        self.assertEqual(self.db.execute("SELECT earned FROM tg_million_players WHERE session='original' ORDER BY user_id").fetchall(),[(1000000,),(25000,)])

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
        self.assertEqual(result["state"]["phase"],"lobby")
        self.assertEqual(result["state"]["prize"],50000)
        self.assertNotEqual(result["go"],"original")
        other=await million.replay(self.s,self.u[1])
        self.assertEqual(other["go"],result["go"])
        self.assertEqual(other["state"]["count"],2)
        self.assertEqual(other["state"]["phase"],"reading")
        self.bot.send_message.assert_not_awaited()


    async def test_wrong_first_leaves_second_a_chance(self):
        await self.open_for_players(self.s)
        stamp=self.s["stamp"]
        wrong=str((self.s["correct"]+1)%4)
        await million.play(self.s,self.u[0],wrong,stamp)
        self.assertEqual(self.s["phase"],"open")
        await million.play(self.s,self.u[1],str(self.s["correct"]),stamp)
        self.assertEqual(self.s["phase"],"between")
        self.assertEqual(million.view(self.s,1)["prize"],25000)
        self.assertEqual(million.view(self.s,2)["answerOutcome"],"correct")
        self.assertEqual(self.s["first"],2)

    async def test_first_correct_preserves_slower_opponents_balance(self):
        await self.open_for_players(self.s)
        stamp=self.s["stamp"]; correct=str(self.s["correct"])
        await million.play(self.s,self.u[0],correct,stamp)
        await million.play(self.s,self.u[1],correct,stamp)
        self.assertEqual(self.s["phase"],"between")
        self.assertEqual(self.s["answers"],{1:int(correct)})
        self.assertEqual(million.view(self.s,2)["prize"],50000)
        self.assertTrue(million.view(self.s,2)["duelSkipped"])

    async def test_best_balance_wins_below_million_and_ties_are_not_wins(self):
        self.s["players"][1]["provisional"]=305000
        self.s["players"][2]["provisional"]=200000
        await million.finish(self.s,"انتهت الأسئلة.")
        self.assertTrue(million.view(self.s,1)["duelWon"])
        self.assertFalse(million.view(self.s,2)["duelWon"])
        self.assertEqual(million.view(self.s,1)["status"],"duel_winner")
        self.assertEqual([p["balance"] for p in million.view(self.s,1)["results"]],[305000,200000])
        self.assertIn("الفائز:",self.s["ended"])

    async def test_equal_balance_announces_tie(self):
        await million.finish(self.s,"انتهت الأسئلة.")
        self.assertTrue(million.view(self.s,1)["duelTie"])
        self.assertFalse(million.view(self.s,1)["hasWinner"])
        self.assertIn("تعادل",self.s["ended"])

    async def test_messages_private_to_two_humans_and_deleted_at_finish(self):
        with self.assertRaises(live.Denied):million.chat(self.s,3,self.s["id"],"ممنوع")
        with self.assertRaises(live.Denied):million.chat(self.s,1,"other-room","ممنوع")
        sent=million.chat(self.s,1,self.s["id"],"  بالتوفيق  ")
        self.assertEqual(sent["chat"],[{"mine":True,"text":"بالتوفيق"}])
        self.assertEqual(million.view(self.s,2)["chat"],[{"mine":False,"text":"بالتوفيق"}])
        self.assertNotIn("chat",million.view(self.s,3))
        with self.assertRaises(live.Denied):million.chat(self.s,1,self.s["id"],"بسرعة")
        await million.finish(self.s,"انتهت الأسئلة.")
        self.assertNotIn("chat",million.view(self.s,1))
        self.assertEqual(len(self.s["messages"]),0)

    async def test_creator_can_choose_computer_and_no_fake_user_is_saved(self):
        million.cancel_timer(self.s)
        self.s.update(phase="lobby",round=0,mode=None,deadline=time.monotonic()+60)
        self.s["players"].pop(2)
        self.db.execute("DELETE FROM tg_million_players WHERE user_id=2")
        self.db.commit()
        self.assertTrue(million.view(self.s,1)["canChooseComputer"])
        other=await million.play(self.s,self.u[1],"join",self.s["stamp"])
        self.assertEqual(other["count"],1)
        response=await million.play(self.s,self.u[0],"computer",self.s["stamp"])
        self.assertEqual(response["phase"],"reading")
        self.assertEqual(response["rival"]["name"],"الكمبيوتر")
        self.assertNotIn("chat",response)
        await self.open_for_players(self.s)
        self.assertIn("computer_task",self.s)
        self.assertTrue(await million.submit_answer(self.s,million.COMPUTER_ID,self.s["correct"]))
        self.assertEqual(self.s["phase"],"between")
        self.assertEqual(self.s["players"][million.COMPUTER_ID]["solved"],1)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM tg_million_players WHERE user_id<0").fetchone()[0],0)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM tg_arcade_competition_season1 WHERE user_id<0").fetchone()[0],0)

    async def test_human_mode_starts_on_second_seat_and_refuses_third(self):
        million.cancel_timer(self.s)
        self.s.update(phase="lobby",round=0,mode=None,deadline=time.monotonic()+60)
        self.s["players"].pop(2)
        self.db.execute("DELETE FROM tg_million_players WHERE user_id=2");self.db.commit()
        await million.play(self.s,self.u[0],"human",self.s["stamp"])
        response=await million.play(self.s,self.u[1],"join",self.s["stamp"])
        self.assertEqual(response["phase"],"reading")
        await million.play(self.s,self.u[2],"join",self.s["stamp"])
        self.assertEqual(len(self.s["players"]),2)


    async def test_second_player_correct_reaches_both_and_gives_shared_clap(self):
        await self.open_for_players(self.s)
        self.s["players"][2]["solved"]=2
        stamp=self.s["stamp"]
        second=await million.play(self.s,self.u[1],str(self.s["correct"]),stamp)
        first=million.view(self.s,1)
        self.assertTrue(first["roundHasCorrect"])
        self.assertTrue(second["roundHasCorrect"])
        self.assertEqual(second["answerOutcome"],"correct")
        self.assertEqual(first["rival"]["balance"],75000)
        self.assertEqual(first["rival"]["delta"],25000)
        self.assertEqual(second["rival"]["balance"],50000)
        with patch.object(million.million_result_voice,"audio",return_value=None):
            a=await million.play(self.s,self.u[0],"quiz_result_audio",stamp)
            b=await million.play(self.s,self.u[1],"quiz_result_audio",stamp)
            self.assertEqual(a["speech"],b["speech"])
            self.assertIn("ربحت",b["speech"])
        self.assertEqual(self.db.execute("SELECT count(*) FROM tg_arcade_competition_season1").fetchone()[0],0)

    async def test_resignation_finishes_both_and_records_rank_once(self):
        self.s["players"][2]["provisional"]=900000
        result=await million.play(self.s,self.u[1],"resign",self.s["id"])
        self.assertEqual(result["phase"],"finished")
        self.assertEqual(result["rankDelta"],-1)
        other=million.view(self.s,1)
        self.assertEqual(other["phase"],"finished")
        self.assertTrue(other["duelWon"])
        self.assertEqual(other["rankDelta"],3)
        self.assertEqual(result["prize"],900000)
        await million.play(self.s,self.u[1],"resign",self.s["id"])
        self.assertEqual(self.db.execute("SELECT user_id,points,won FROM tg_arcade_competition_season1 ORDER BY user_id").fetchall(),[(1,3,1),(2,-1,0)])

    async def test_host_stop_closes_both_without_rank_changes(self):
        await million.play(self.s,self.u[1],"stop",self.s["id"])
        self.assertNotEqual(million.view(self.s,1)["phase"],"finished")
        stop=await million.play(self.s,self.u[0],"stop",self.s["id"])
        self.assertEqual(stop["phase"],"finished")
        self.assertEqual(million.view(self.s,2)["phase"],"finished")
        self.assertEqual(self.db.execute("SELECT count(*) FROM tg_arcade_competition_season1").fetchone()[0],0)

    async def test_regular_finish_credits_winner_and_deducts_loser(self):
        self.s["players"][2]["provisional"]=75000
        await million.finish(self.s,"انتهت الأسئلة")
        self.assertEqual(self.db.execute("SELECT user_id,points,won FROM tg_arcade_competition_season1").fetchall(),[(1,-1,0),(2,3,1)])
        self.assertEqual(million.view(self.s,2)["rankDelta"],3)


    async def test_window_close_uses_existing_resignation_and_new_page_expires(self):
        with patch.object(live,"A",N(million=million)):
            await live.page_access(self.s,2,"state",{"page":"a"*32})
            with self.assertRaises(live.Expired):
                await live.page_access(self.s,2,"state",{"page":"b"*32})
        self.assertEqual(million.view(self.s,2)["rankDelta"],-1)
        self.assertEqual(million.view(self.s,1)["rankDelta"],3)
        self.assertEqual(million.view(self.s,1)["phase"],"finished")
