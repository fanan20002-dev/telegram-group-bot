import math
import random
import unittest
import time
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch

import arcade_live as live
import arena_pool as pool
import arena_pool_physics as phys

def shot(first, potted=(), rail=True, rails=()):
    return {"first":first,"potted":potted,"rail":rail,"rails":rails}

class PoolPhysics(unittest.TestCase):
    def test_rack_has_real_sets_and_playable_break(self):
        table=phys.rack(5)
        self.assertEqual(set(table),set(range(16)))
        self.assertTrue(phys.pos_ok(table,*table[0],True))
        for i,one in enumerate(table.values()):
            for other in list(table.values())[i+1:]:
                self.assertGreaterEqual(math.dist(one,other),2*phys.R-.01)
        state=phys.simulate(table,.005,1)
        self.assertEqual(state,phys.simulate(table,.005,1))
        self.assertGreater(len(state["frames"]),12)
        self.assertEqual(state["potted"],[(5,3)])
        self.assertEqual(state["first"],3)
        self.assertEqual(set(table),set(range(16)))

    def test_legal_ball_call_assigns_groups_and_uncalled_is_safety(self):
        table=phys.rack(5)
        called=phys.turn_rules(table,shot(12,[(12,4)]),None,False,12,4)
        self.assertTrue(called["keep"])
        self.assertEqual(called["group"],"stripes")
        uncalled=phys.turn_rules(table,shot(12,[(12,4)]),None,False)
        self.assertFalse(uncalled["keep"])
        self.assertIsNone(uncalled["group"])
        safe=phys.turn_rules(table,shot(12,[],rail=True),"stripes",False)
        self.assertFalse(safe["foul"])

    def test_black_ball_only_after_group_and_in_declared_pocket(self):
        cleared={0:[120,120],8:[400,150],10:[350,280]}
        self.assertTrue(phys.turn_rules(cleared,shot(8,[(8,4)]),"solids",False,8,4)["win"])
        self.assertFalse(phys.turn_rules(cleared,shot(8,[(8,2)]),"solids",False,8,4)["win"])
        self.assertFalse(phys.turn_rules(cleared,shot(8,[(8,4),(0,3)]),"solids",False,8,4)["win"])
        self.assertFalse(phys.turn_rules(phys.rack(5),shot(3,[(8,4)]),"solids",False,8,4)["win"])

    def test_break_options_wrong_ball_and_illegal_placement(self):
        table=phys.rack(3)
        self.assertTrue(phys.turn_rules(table,shot(3,rails=[1,2]),None,True)["rerack"])
        self.assertFalse(phys.turn_rules(table,shot(3,rails=[1,2,3,4]),None,True)["rerack"])
        break_eight=phys.turn_rules(table,shot(3,[(8,1)]),None,True)
        self.assertTrue(break_eight["spot8"])
        self.assertIsNone(break_eight["win"])
        self.assertTrue(phys.turn_rules(table,shot(10),"solids",False)["foul"])
        self.assertFalse(phys.pos_ok(table,*table[3],False))
        self.assertFalse(phys.pos_ok(table,250,200,True))
        with self.assertRaises(ValueError):phys.simulate(table,0,math.nan)

    def test_computer_targets_legal_balls(self):
        table={0:[120,160],2:[340,150],11:[500,210],8:[730,310]}
        aim,power,ball,pocket=phys.computer_shot(table,"solids",False,random.Random(2))
        self.assertEqual(ball,2)
        self.assertTrue(.08<=power<=1 and 0<=pocket<6)
        self.assertEqual(phys.simulate(table,aim,power)["first"],2)

class PoolRooms(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.u=[NS(id=i,full_name=f"Player {i}") for i in range(1,4)]
        self.records=Mock()
        self.a=NS(enabled=lambda c:c==-1001,uidname=lambda u:u.full_name,CORE={"game_record":self.records})
        self.bot=NS(username="examplebot",send_message=AsyncMock(return_value=NS(message_id=44)),
                    edit_message_text=AsyncMock())
        for x in (patch.object(pool,"SESSIONS",{}),patch.object(live,"ROOMS",{})):
            x.start();self.addCleanup(x.stop)
        self.s=pool.build(self.a,self.bot,-1001,self.u[0])
        self.addAsyncCleanup(self.close_all)

    async def close_all(self):
        for room in tuple(pool.SESSIONS.values()):pool.cancel_timer(room)

    async def action(self,uid,action,**kw):
        return await pool.play(self.a,self.s,self.u[uid-1],action,{"rev":self.s["rev"],**kw})

    async def match(self):
        await self.action(1,"human")
        await self.action(2,"join")

    async def test_join_and_private_chat_do_not_leak_to_third_person(self):
        await self.match()
        self.assertEqual(self.s["phase"],"ready")
        self.assertFalse(pool.allowed(self.s,3))
        with self.assertRaises(live.Denied):await self.action(3,"chat",text="spectator")
        sent=await self.action(1,"chat",text=" مرحبًا ")
        self.assertEqual(sent["chat"],[{"mine":True,"text":"مرحبًا"}])
        self.assertEqual(pool.room_view(self.s,2)["chat"],[{"mine":False,"text":"مرحبًا"}])
        self.assertNotIn("chat",pool.room_view(self.s,3))
        with self.assertRaises(live.Denied):await self.action(1,"chat",text="لا ترسل بسرعة")
        await self.action(1,"resign")
        self.assertEqual(len(self.s["messages"]),0)
        self.assertNotIn("chat",pool.room_view(self.s,2))

    async def test_shot_authoritative_and_motion_only_once_per_client(self):
        await self.match()
        self.s["balls"]=phys.rack(5)
        with self.assertRaises(live.Denied):await self.action(2,"shoot",angle=0,power=1)
        with self.assertRaises(live.Denied):await self.action(1,"shoot",angle=0,power=float("inf"))
        old=self.s["rev"]
        response=await self.action(1,"shoot",angle=.005,power=1)
        self.assertEqual(response["phase"],"rolling")
        self.assertIn("motion",response)
        self.assertEqual(response["shotAudio"]["potted"],1)
        self.assertEqual(pool.room_view(self.s,2)["shotAudio"]["seq"],response["shotAudio"]["seq"])
        self.assertEqual(response["myPots"],0)
        self.assertNotIn("motion",pool.room_view(self.s,1,response["shotSeq"]))
        await pool.play(self.a,self.s,self.u[0],"shoot",{"rev":old,"angle":0,"power":1})
        self.assertEqual(self.s["shots"],1)
        pool.cancel_timer(self.s)
        await pool.settle(self.a,self.s)
        self.assertEqual(self.s["phase"],"ready")
        self.assertNotIn(5,self.s["balls"])
        self.assertEqual(pool.room_view(self.s,1)["myPots"],1)
        self.assertEqual(pool.room_view(self.s,2)["otherPots"],1)
        self.assertEqual(pool.room_view(self.s,2)["myPots"],0)
        self.assertEqual(pool.room_view(self.s,2)["shotAudio"]["potted"],1)
        self.assertTrue(self.s["turn"]==1)

    async def test_cue_ball_and_respotted_eight_are_not_counted(self):
        await self.match()
        fake={"balls":{2:[500,220]},"first":2,"potted":[(0,0),(8,1)],
              "rails":[1,2,3,4],"rail":True,"frames":[[]],"duration":.5,
              "events":[[.1,"pocket",0],[.2,"pocket",8]]}
        with patch.object(phys,"simulate",return_value=fake):
            response=await self.action(1,"shoot",angle=0,power=.8)
        self.assertEqual(response["shotAudio"]["potted"],0)
        self.assertEqual(response["motion"]["applause"],[])
        self.assertEqual(len(response["motion"]["events"]),2)
        pool.cancel_timer(self.s)
        await pool.settle(self.a,self.s)
        self.assertEqual(pool.room_view(self.s,2)["otherPots"],0)
        self.assertIn(8,self.s["balls"])

    async def test_stop_resume_resign_scores_both_once_and_replay(self):
        await self.match()
        self.assertEqual((await self.action(2,"pause"))["phase"],"paused")
        self.assertEqual((await self.action(1,"resume"))["phase"],"ready")
        await self.action(1,"resign")
        await pool.finish(self.a,self.s,2,"previous")
        self.assertEqual([(c.args[1],c.args[2],c.args[5],c.args[6]) for c in self.records.call_args_list],
                         [("pool:"+self.s["id"],1,-1,False),("pool:"+self.s["id"],2,3,True)])
        self.assertTrue(pool.room_view(self.s,2)["result"]["won"])
        self.assertEqual(pool.room_view(self.s,2)["result"]["points"],3)
        replay=await self.action(2,"replay")
        self.assertEqual(replay["state"]["phase"],"lobby")
        self.assertEqual(replay["state"]["count"],1)
        self.assertNotEqual(replay["go"],self.s["id"])
        self.assertTrue(replay["state"]["host"])

    async def test_computer_plays_from_same_physics_and_does_not_chat_or_score(self):
        response=await self.action(1,"computer")
        self.assertEqual(response["phase"],"ready")
        self.assertEqual(response["otherName"],"الكمبيوتر")
        self.assertNotIn("chat",response)
        self.s["turn"]=pool.CPU;self.s["balls"]=phys.rack(5)
        await pool.computer_turn(self.a,self.s)
        self.assertEqual(self.s["phase"],"rolling")
        await pool.finish(self.a,self.s,pool.CPU,"Computer won")
        self.records.assert_not_called()

    async def test_sixty_second_expiry_plays_one_shot_and_always_passes(self):
        await self.match()
        initial=pool.room_view(self.s,1)
        self.assertEqual(initial["left"],60)
        self.assertGreater(initial["leftMs"],59500)
        self.s["deadline"]=time.monotonic()-.01
        self.s["balls"]=phys.rack(5)
        with patch.object(phys,"computer_shot",return_value=(.005,1,None,None)):
            # A manual request arriving after expiry must not create a second shot.
            result=await self.action(1,"shoot",angle=-1,power=.4)
        self.assertTrue(result["autoShot"])
        self.assertEqual(self.s["shots"],1)
        pool.cancel_timer(self.s)
        await pool.settle(self.a,self.s)
        self.assertEqual(self.s["turn"],2) # Even though a ball fell legally.
        self.assertNotIn(5,self.s["balls"])
        self.assertEqual(pool.room_view(self.s,2)["left"],60)
        self.records.assert_not_called()

    async def test_pause_freezes_remaining_shot_time_until_resume(self):
        await self.match()
        self.s["deadline"]=time.monotonic()+16.5
        paused=await self.action(1,"pause")
        self.assertEqual(paused["phase"],"paused")
        self.assertEqual(paused["left"],17)
        resumed=await self.action(2,"resume")
        self.assertEqual(resumed["phase"],"ready")
        self.assertEqual(resumed["left"],17)


    async def test_pool_window_close_cancels_old_table_for_both(self):
        await self.match()
        self.a.pool=pool
        with patch.object(live,"A",self.a):
            await live.page_access(self.s,1,"state",{"page":"a"*32})
            result=await live.page_access(self.s,1,"close_page",{"page":"a"*32,"closeMatch":self.s["id"]})
            self.assertTrue(result["closed"])
            with self.assertRaises(live.Expired):
                await live.page_access(self.s,1,"state",{"page":"b"*32})
        self.assertEqual(pool.room_view(self.s,2)["phase"],"finished")
        self.assertTrue(pool.room_view(self.s,2)["result"]["won"])
