"""Color Control: invitation authorization, scores, chat, and unanimous audio."""
import base64
from itertools import combinations
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

import arcade_live as live
import arena_colors as colors
import arena_voice as voice
import student_web


def person(uid):
    return NS(id=uid, full_name=f"لاعب {uid}", is_bot=False)


def key(uid):
    return base64.b64encode(b"\4"+bytes([uid])*64).decode()


class ColorTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.cid=-10020020
        self.chat=NS(id=self.cid,type="supergroup")
        self.enabled=True
        self.bot=NS(username="test_bot",send_message=AsyncMock(),get_chat_member=AsyncMock(side_effect=self.member))
        self.record=Mock()
        self.ctx=NS(bot=self.bot)
        self.core=NS(live=live,enabled=lambda cid:self.enabled and cid==self.cid,uidname=lambda u:u.full_name,
                     valid=AsyncMock(return_value=True),groupchat=lambda c:c.type=="supergroup",CORE={"game_record":self.record})
        for p in (patch.object(live,"A",self.core),patch.object(live,"ROOMS",{}),
                  patch.object(live,"muted",return_value=False),patch.object(colors,"ACTIVE",{})):
            p.start();self.addCleanup(p.stop)
        self.addCleanup(self.clean)

    async def member(self,chat_id,user_id):
        return NS(status="member",user=person(user_id))

    def clean(self):
        for room in tuple(live.ROOMS.values()):
            voice.end(room)
            if room.get("timer"):room["timer"].cancel()
            if room.get("bot_timer"):room["bot_timer"].cancel()
        self.assertFalse(voice.TICKETS)

    async def create(self,size):
        self.room_id=await colors.create(self.core,self.bot,self.cid,person(1),size,live.Denied)
        self.room=live.ROOMS[self.room_id]

    async def enter(self,uid,chat=None):
        q=NS(answer=AsyncMock())
        await colors.enter_from_group(self.core,NS(effective_user=person(uid),callback_query=q,
                                                  effective_chat=chat or self.chat),self.ctx,self.room_id)
        return q.answer.await_args.kwargs

    async def act(self,uid,action="state",**data):
        return await live.dispatch(uid,dict(room=self.room_id,action=action,**{"device":f"{uid:032x}","page":f"{uid:032x}",**data}))

    async def test_group_click_required_invite_and_private_handoff(self):
        await self.create(3)
        row=self.bot.send_message.await_args.kwargs["reply_markup"].inline_keyboard[0][0]
        self.assertIsNone(row.callback_data)
        self.assertEqual(row.url,live.code_url(self.room))
        self.assertIn("بانتظار اللاعبين",self.bot.send_message.await_args.kwargs["text"])
        with self.assertRaises(live.Denied):await self.act(2,"join")
        outsider=await self.enter(2,NS(id=-100333,type="supergroup"))
        self.assertTrue(outsider["show_alert"])
        self.assertFalse(colors.opened(self.room,2))
        self.assertTrue((await self.enter(2))["url"].endswith(self.room_id))
        handoff=AsyncMock()
        await live.launch(NS(effective_user=person(2),effective_message=NS(reply_text=handoff)),self.ctx,self.room_id)
        self.assertIn("/colors/?room=",handoff.await_args.kwargs["reply_markup"].inline_keyboard[0][0].web_app.url)
        self.assertNotIn("chat",await self.act(2))
        await self.act(2,"join")
        self.room["shared_at"]-=13
        self.assertTrue((await self.act(2,"share"))["shared"])
        self.assertEqual(self.bot.send_message.await_args.kwargs["chat_id"],self.cid)
        self.assertFalse(self.room["messages"])
        with self.assertRaises(live.Denied):await self.act(2,"share")

    async def test_two_players_countdown_moves_and_finish(self):
        await self.create(2)
        await self.enter(2);joined=await self.act(2,"join")
        self.assertEqual(joined["phase"],"playing")
        self.assertTrue((await self.enter(3))["show_alert"])
        with self.assertRaises(live.Denied):await self.act(2,"start")
        start=await self.act(1,"start")
        self.assertAlmostEqual(start["left"],30,delta=.3)
        self.assertEqual(start["board"][0],1)
        self.assertEqual(start["board"][63],2)
        with self.assertRaises(live.Denied):await self.act(1,"claim",cell=40)
        with self.assertRaises(live.Denied):await self.act(1,"claim",cell=63)
        self.assertEqual((await self.act(1,"claim",cell=1))["board"][1],1)
        with self.assertRaises(live.Denied):await self.act(1,"claim",cell=2)
        await self.act(2,"chat",text="أهلًا")
        self.assertEqual((await self.act(1))["chat"][0]["text"],"أهلًا")
        self.room["board"][2:35]=[1]*33
        self.assertEqual((await self.act(1))["near"],1)
        self.room["deadline"]-=31
        with self.assertRaises(live.Denied):await self.act(3)
        s=await self.act(1,"claim",cell=36)
        self.assertEqual(s["phase"],"finished")
        self.assertEqual(s["winners"],[1])
        self.assertNotIn("chat",s)
        self.assertFalse(self.room["messages"])
        await self.act(2)
        self.assertEqual({c.args[2]:c.args[5] for c in self.record.call_args_list},{1:3,2:-1})

    async def test_three_party_voice_decline_and_unanimous_consent(self):
        await self.create(3)
        for uid in (2,3):await self.enter(uid);await self.act(uid,"join")
        invite=(await self.act(1,"voice_invite",key=key(1)))["voice"]
        self.assertEqual(invite["phase"],"ring")
        self.assertEqual(invite["approved"],1)
        self.assertFalse(voice.TICKETS)
        call=invite["id"]
        s=await self.act(2,"voice_accept",key=key(2),callId=call)
        self.assertEqual(s["voice"]["approved"],2)
        self.assertFalse(voice.TICKETS)
        self.assertEqual((await self.act(3,"voice_decline",callId=call))["voice"]["reason"],"declined")
        self.assertFalse(voice.TICKETS)
        self.room["lastCall"]=("declined",call,colors.time.monotonic()-5)
        call=(await self.act(1,"voice_invite",key=key(1)))["voice"]["id"]
        await self.act(2,"voice_accept",key=key(2),callId=call)
        await self.act(3,"voice_accept",key=key(3),callId=call)
        self.assertEqual(len(voice.TICKETS),6)
        data={uid:(await self.act(uid))["voice"] for uid in (1,2,3)}
        self.assertTrue(all(row["phase"]=="talk" for row in data.values()))
        self.assertTrue(all(len(row["peers"])==2 for row in data.values()))
        for a,b in combinations((1,2,3),2):
            x=next(peer for peer in data[a]["peers"] if peer["peer"]==b)
            y=next(peer for peer in data[b]["peers"] if peer["peer"]==a)
            self.assertEqual((x["key"],y["key"]),(key(b),key(a)))
            self.assertIs(voice.TICKETS[x["ticket"]][0],voice.TICKETS[y["ticket"]][0])
        self.assertEqual((await self.act(1,device="f"*32))["voice"]["phase"],"elsewhere")
        await self.act(1,"start")
        colors.drop(self.core,self.cid)
        self.assertFalse(voice.TICKETS)
        self.assertIsNone(self.room.get("call"))
        self.assertFalse(self.room["messages"])

    async def test_solo_group_only_isolated_bot_opponent(self):
        self.enabled=False
        with self.assertRaises(live.Denied):await self.create(1)
        self.enabled=True
        await self.create(1)
        solo=await self.act(1)
        self.assertTrue(solo["solo"])
        self.assertEqual(solo["phase"],"playing")
        self.assertEqual(solo["players"][1]["name"],"البوت")
        self.bot.send_message.assert_not_awaited()
        with self.assertRaises(live.Denied):await self.act(2)
        with self.assertRaises(live.Denied):await self.act(1,"voice_invite",key=key(1))
        colors.bot_tick(self.core,self.room)
        self.assertEqual((await self.act(1))["players"][1]["score"],2)
        original=self.room
        await self.create(2)
        self.assertIs(colors.ACTIVE[(self.cid,1)],original)
        colors.drop(self.core,self.cid)
        self.assertEqual(original["phase"],"finished")
        self.assertTrue(original["bot_timer"].cancelled())
        self.record.assert_not_called()

    def test_colors_web_has_microphone_permission_and_same_origin_relay(self):
        handler=NS(path="/colors/?room=example",send_response=Mock(),send_header=Mock(),end_headers=Mock(),wfile=NS(write=Mock()))
        self.assertTrue(student_web.handle_get(handler,"/colors/"))
        headers=dict(c.args for c in handler.send_header.call_args_list)
        self.assertIn("microphone=(self)",headers["Permissions-Policy"])
        self.assertIn("wss://", headers["Content-Security-Policy"])


    async def test_reload_lobby_does_not_cancel_wait_or_start_without_opponent(self):
        await self.create(2)
        deadline=self.room["deadline"]
        await self.act(1)
        await self.act(1,"close_page",closeMatch=self.room_id)
        early=await self.act(1,"state",page="a"*32)
        self.assertEqual(early["phase"],"lobby")
        self.assertEqual(len(early["players"]),1)
        self.assertEqual(self.room["deadline"],deadline)
        await self.act(1,"close_page",closeMatch=self.room_id)
        with self.assertRaises(live.Expired):
            await self.act(1)
        await self.enter(2)
        joined=await self.act(2,"join")
        self.assertEqual(joined["phase"],"playing")
        self.assertEqual((await self.act(1,page="a"*32))["phase"],"playing")

    async def test_third_group_seat_is_added_to_live_round_without_reset(self):
        await self.create(3)
        self.assertAlmostEqual(self.room["deadline"]-colors.time.monotonic(),240,delta=1)
        await self.enter(2)
        two=await self.act(2,"join")
        self.assertEqual(two["phase"],"playing")
        deadline=self.room["deadline"]
        self.assertEqual(two["board"][colors.BASES[3][2]],0)
        self.assertEqual((await self.act(1,"claim",cell=1))["board"][1],1)
        with self.assertRaises(live.Denied):await self.act(3,"join")
        self.assertTrue((await self.enter(3))["url"].endswith(self.room_id))
        third=await self.act(3,"join")
        self.assertEqual(third["phase"],"playing")
        self.assertEqual(third["mine"],3)
        self.assertEqual(third["board"][1],1)
        self.assertEqual(third["board"][colors.BASES[3][2]],3)
        self.assertEqual(self.room["deadline"],deadline)
        self.assertTrue((await self.enter(4))["show_alert"])


    async def test_host_can_still_cancel_lobby_explicitly(self):
        await self.create(2)
        await self.act(1)
        await self.act(1,"close_page",closeMatch=self.room_id)
        self.assertEqual((await self.act(1))["phase"],"lobby")
        cancelled = await self.act(1,"leave")
        self.assertEqual(cancelled["phase"],"finished")
        self.assertIn("ألغى المضيف",cancelled["result"])
        self.record.assert_not_called()

    async def test_window_close_prevents_reentry_and_two_remaining_can_continue(self):
        await self.create(3)
        for uid in (2,3):
            await self.enter(uid)
            await self.act(uid,"join")
        await self.act(1,"start")
        await self.act(2,"close_page",closeMatch=self.room_id)
        with self.assertRaises(live.Expired):await self.act(2,"state",page="b"*32)
        active=await self.act(1,"state")
        self.assertEqual(active["phase"],"playing")
        self.assertTrue(active["players"][1]["left"])
        await self.act(3,"close_page",closeMatch=self.room_id)
        state=await self.act(1,"state")
        self.assertEqual(state["phase"],"finished")
        self.assertEqual(state["winners"],[1])
        self.assertEqual([(c.args[2],c.args[5]) for c in self.record.call_args_list],[(2,-1),(3,-1),(1,3)])
