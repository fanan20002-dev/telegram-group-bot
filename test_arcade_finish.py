"""Winner announcement and audio authorization for completed XO rounds."""
import time
import unittest
from collections import deque
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

import arcade_live as live
import arcade_v3 as arcade
import arcade_private as private
import bank_narrator
import arena_finish as ending


class FinishTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        a = NS(id=1, is_bot=False)
        b = NS(id=2, is_bot=False)
        self.room = dict(id="round-a", cid=-100, a=1, b=2, phase="board", kind="xo", ready={},
                         names={1:"خالد",2:"نورة"}, points={}, slots=[""]*9, turn=1, seq=0,
                         sent={}, messages=deque(), consented=True,
                         deadline=time.monotonic()+60, bot=NS(get_chat_member=AsyncMock()),
                         members={1:(time.monotonic()+60,a),2:(time.monotonic()+60,b)})
        self.core = NS(enabled=lambda _:True, MATCHES={-100:self.room})
        for p in (patch.object(live,"A",self.core), patch.object(live,"ROOMS",{"round-a":self.room}),
                  patch.object(live,"muted",return_value=False)):
            p.start()
            self.addCleanup(p.stop)

    async def act(self, uid=1, stamp="round-a"):
        return await live.dispatch(uid,{"room":"round-a","stamp":stamp,"action":"finish_audio"})

    async def test_final_result_identifies_real_winner_for_both_players(self):
        async def finish(s, reason):
            live.close(s, reason)
        with patch.multiple(arcade,MATCHES=self.core.MATCHES, cancel_timer=lambda _:None,
                            match_record=lambda *a:None, CORE={"game_record":lambda *a:None,"GAME_LABELS":{"xo":"XO"}},
                            finish=finish):
            await arcade.board_finish(self.room, "انتهت مهلة الدور.", winner=2)
        x, o = (live.xo_view(self.room,i) for i in (1,2))
        self.assertEqual(x["announcement"],o["announcement"])
        self.assertEqual(x["announcement"],{"outcome":"win","speech":"الفائز هو: نورة."})
        self.assertEqual((x["points"],o["points"]),(-1,3))

    async def test_audio_responds_only_for_current_finished_round_participants(self):
        with self.assertRaises(live.Denied):
            await self.act()
        self.room.update(ended="تعادل", announcement=ending.result(None,1), phase="finishing")
        with patch.object(ending,"xo_result_wav",return_value="test-fixture") as synth:
            self.assertEqual(await self.act(1),{"wav":"test-fixture"})
            self.assertEqual(await self.act(2),{"wav":"test-fixture"})
            for uid, stamp in [(3,"round-a"),(1,"old-round")]:
                with self.assertRaises(live.Denied):
                    await self.act(uid,stamp)
            synth.assert_called_once_with(self.room["announcement"],"اللاعب أو")
            self.core.enabled=lambda _:False
            with self.assertRaises(live.Denied):
                await self.act()

    def test_xo_uses_exact_bank_provider_and_does_not_cache_unavailable_audio(self):
        ending._bank_result_audio.cache_clear()
        self.addCleanup(ending._bank_result_audio.cache_clear)
        with patch.object(bank_narrator,"audio",side_effect=[None,None,"wav"]) as synth:
            event=ending.result(2,1,"⭐ نورة\u202e ⭐")
            self.assertEqual(event["speech"],"الفائز هو: نورة.")
            self.assertIsNone(ending.xo_result_wav(event,"اللاعب أو"))
            self.assertEqual(ending.xo_result_wav(event,"اللاعب أو"),"wav")
            self.assertEqual(ending.xo_result_wav(event,"اللاعب أو"),"wav")
        self.assertEqual([c.args[0] for c in synth.call_args_list],
                         ["الفائز هو: نورة.","الفائز هو: اللاعب أو.","الفائز هو: نورة."])

    async def test_solo_xo_only_accepts_a_fixed_outcome_and_same_provider(self):
        app=NS(live=NS(valid_page=lambda page:page=="signed-page"))
        request={"action":"xo_practice_audio","page":"signed-page","outcome":"loss","speech":"do not read"}
        ending._bank_result_audio.cache_clear()
        self.addCleanup(ending._bank_result_audio.cache_clear)
        with patch.object(bank_narrator,"audio",return_value="same-voice") as synth:
            self.assertEqual(await private.dispatch(app,None,1,request,live.Denied),{"wav":"same-voice"})
            synth.assert_called_once_with(ending.PRACTICE_PHRASES["loss"])
        for invalid in (dict(request,outcome="arbitrary"),dict(request,outcome=[]),dict(request,page="")):
            with self.assertRaises(live.Denied):
                await private.dispatch(app,None,1,invalid,live.Denied)
