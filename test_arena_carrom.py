"""Carrom room boundaries, transitions and room-visible scoring."""
import math
import time
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch

import arcade_live as live
import arena_carrom as carrom
import arena_carrom_physics as phys


class CarromRooms(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.users={n:NS(id=n,full_name=f"Player {n}",is_bot=False) for n in range(1,7)}
        self.bot=NS(username="examplebot",send_message=AsyncMock(return_value=NS(message_id=42)),
                    edit_message_text=AsyncMock())
        self.record=Mock()
        self.a=NS(enabled=lambda cid:cid==-1001,uidname=lambda u:u.full_name,
                  CORE={"game_record":self.record},carrom=carrom)
        for ctx in (patch.object(live,"A",self.a),patch.object(live,"ROOMS",{}),patch.object(carrom,"SESSIONS",{})):
            ctx.start()
            self.addCleanup(ctx.stop)
        self.s=carrom.build(self.a,self.bot,-1001,self.users[1])
        self.addAsyncCleanup(self.cancel_all)

    async def cancel_all(self):
        for s in tuple(carrom.SESSIONS.values()):
            carrom.cancel_timer(s)

    async def play(self,uid,action,**extra):
        return await carrom.play(self.a,self.s,self.users[uid],action,{"rev":self.s["rev"],**extra})

    async def singles(self):
        await self.play(1,"human")
        return await self.play(2,"join")

    async def test_doubles_full_table_opposite_partners_closed_to_others(self):
        with self.assertRaises(live.Denied):
            await self.play(2,"doubles")
        lobby=await self.play(1,"doubles")
        self.assertEqual(lobby["capacity"],4)
        self.assertEqual(live.invite_seats(self.s),3)
        for uid in (2,3,4):
            await self.play(uid,"join")
        self.assertEqual([p["side"] for p in carrom.room_view(self.s,1)["roster"]],[0,1,2,3])
        self.assertEqual([p["team"] for p in carrom.room_view(self.s,1)["roster"]],[0,1,0,1])
        self.assertFalse(live.allowed_seat(self.s,5))
        for turn in (2,3,4,1):
            await carrom.timeout(self.a,self.s)
            self.assertEqual(self.s["turn"],turn)

    async def test_shot_validation_shared_motion_and_private_chat(self):
        view=await self.singles()
        self.assertEqual(view["left"],60)
        self.assertEqual(view["side"],2)
        draft=await self.play(1,"chat",text="أهلًا")
        self.assertEqual(draft["chat"],[{"mine":True,"name":"Player 1","text":"أهلًا","spectator":False}])
        self.assertEqual(carrom.room_view(self.s,2)["chat"][0]["mine"],False)
        self.assertNotIn("chat",carrom.room_view(self.s,3))
        with self.assertRaises(live.Denied):
            await self.play(2,"shoot",offset=0,angle=-math.pi/2,power=.9)
        roll=await self.play(1,"shoot",offset=0,angle=-math.pi/2,power=.94)
        self.assertEqual(roll["phase"],"rolling")
        self.assertIn("motion",roll)
        self.assertEqual(carrom.room_view(self.s,2)["shotAudio"]["seq"],roll["shotSeq"])
        self.assertNotIn("motion",carrom.room_view(self.s,1,roll["shotSeq"]))
        await carrom.settle(self.a,self.s)
        self.assertIn(self.s["phase"],("ready","between","finished"))

    async def test_queen_return_timeout_pause_resign_and_replay(self):
        await self.singles()
        self.s["balls"].pop(19)
        self.s["pending"]=0
        await carrom.timeout(self.a,self.s)
        self.assertIn(19,self.s["balls"])
        self.assertIsNone(self.s["pending"])
        self.s["deadline"]=time.monotonic()+14
        paused=await self.play(1,"pause")
        self.assertEqual(paused["phase"],"paused")
        self.assertAlmostEqual(paused["left"],14,delta=1)
        self.assertEqual((await self.play(2,"resume"))["phase"],"ready")
        out=await self.play(1,"resign")
        self.assertFalse(out["result"]["won"])
        self.assertTrue(carrom.room_view(self.s,2)["result"]["won"])
        self.assertEqual({c.args[2]:c.args[5] for c in self.record.call_args_list},{1:-1,2:3})
        new=await self.play(2,"replay")
        self.assertNotEqual(new["go"],self.s["id"])
        self.assertEqual(new["state"]["capacity"],2)
        self.assertNotIn("chat",new["state"])

    async def test_computer_practice_has_no_chat_or_ranking_points(self):
        view=await self.play(1,"computer")
        self.assertIn("الكمبيوتر",[x["name"] for x in view["roster"]])
        with self.assertRaises(live.Denied):
            await self.play(1,"chat",text="مرحبا")
        await carrom.finish(self.a,self.s,0,"اختبار")
        self.record.assert_not_called()

    async def test_team_scoring_counts_each_player_and_rotates_colours(self):
        await self.play(1,"doubles")
        for uid in (2,3,4):
            await self.play(uid,"join")
        result=dict(balls=phys.rack(1),queen_pending=None,queen_owner=0,debts=(0,0),
                    note="جولة",winner=0,points=7,keep=False)
        self.s["resolved"]=result
        await carrom.settle(self.a,self.s)
        self.assertEqual(self.s["totals"],[7,0])
        self.assertEqual(self.s["phase"],"between")
        await carrom.next_board(self.a,self.s)
        self.assertEqual(carrom.room_view(self.s,1)["team"],1)
        self.assertEqual(carrom.room_view(self.s,2)["team"],0)
        await carrom.finish(self.a,self.s,0,"اختبار")
        self.assertEqual({c.args[2]:c.args[5] for c in self.record.call_args_list},{1:3,2:-1,3:3,4:-1})


    async def test_viewer_shared_link_after_match_starts_chat_but_not_control(self):
        await self.singles()
        watcher=self.users[5]
        self.assertIs(carrom.watch_room(self.s["watchKey"]),self.s)
        self.assertTrue(carrom.admit_watch(self.s,watcher,True))
        self.assertTrue(live.allowed_seat(self.s,5))
        view=await self.play(5,"state")
        self.assertTrue(view["spectator"])
        self.assertFalse(view["member"])
        self.assertNotIn("shareUrl",view)
        self.assertIn("start=arena_v",carrom.room_view(self.s,1)["shareUrl"])
        with self.assertRaises(live.Denied):
            await self.play(5,"shoot",offset=0,angle=-math.pi/2,power=.8)
        self.assertTrue((await self.play(5,"join"))["spectator"])
        msg=await self.play(5,"chat",text="لعب حلو")
        self.assertTrue(msg["chat"][0]["spectator"])
        self.assertEqual(carrom.room_view(self.s,2)["chat"][0]["name"],"Player 5")
        await carrom.finish(self.a,self.s,0,"اختبار")
        self.assertIsNone(carrom.watch_room(self.s["watchKey"]))

    async def test_shared_player_page_automatically_gets_first_free_seat(self):
        await self.play(1,"human")
        self.assertTrue(carrom.admit_watch(self.s,self.users[5],True))
        with patch.object(live,"muted",return_value=False):
            view=await live.dispatch(5,{"room":self.s["id"],"action":"state","page":"guest-fixture-page"})
        self.assertTrue(view["member"])
        self.assertFalse(view["spectator"])
        self.assertEqual(view["phase"],"ready")
        with self.assertRaises(live.Denied):
            await self.play(5,"replay")


    async def test_backward_shot_accepted_on_same_baseline(self):
        await self.singles()
        self.s["balls"][1]=[320,603]
        s=await self.play(1,"shoot",offset=0,angle=math.pi/2,power=.5)
        self.assertEqual(s["phase"],"rolling")
        self.assertNotEqual(s["motion"]["frames"][0],s["motion"]["frames"][-1])

    async def test_host_entry_lock_retains_turn_timer_and_existing_viewers(self):
        await self.singles()
        self.assertTrue(carrom.admit_watch(self.s,self.users[5],True))
        rev, deadline=self.s["rev"],self.s["deadline"]
        with self.assertRaises(live.Denied):
            await self.play(2,"set_entry",open=False)
        locked=await self.play(1,"set_entry",open=False)
        self.assertFalse(locked["entryOpen"])
        self.assertEqual((self.s["rev"],self.s["deadline"]),(rev,deadline))
        self.assertNotIn("shareUrl",locked)
        self.assertIsNone(carrom.watch_room(self.s["watchKey"]))
        self.assertFalse(carrom.admit_watch(self.s,self.users[6],True))
        self.assertTrue((await self.play(5,"state"))["spectator"])
        opened=await self.play(1,"set_entry",open=True)
        self.assertTrue(opened["entryOpen"])
        self.assertIn("shareUrl",opened)
        self.assertIs(carrom.watch_room(self.s["watchKey"]),self.s)

    async def test_lobby_entry_lock_prevents_new_seats(self):
        await self.play(1,"human")
        await self.play(1,"set_entry",open=False)
        self.assertFalse(carrom.allowed(self.s,2))
        self.assertFalse(live.invite_open(self.s))
        with self.assertRaises(live.Denied):
            await self.play(2,"join")
        await self.play(1,"set_entry",open=True)
        self.assertTrue((await self.play(2,"join"))["member"])
