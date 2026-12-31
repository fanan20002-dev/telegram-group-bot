import asyncio
import math
import time
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch
import arcade_live as live
import arena_hockey as hockey
import arena_hockey_physics as phys
import arena_carrom_voice as voice
import arcade_private as practice
import student_web
from test_arena_carrom_voice import KEY
import arena_voice as relay

class Physics(unittest.TestCase):
    def test_goal_score_exactly_once_and_reset(self):
        world=phys.new(2)
        world["serve"]=0;world["puck"]=[phys.W-4,phys.H/2,1800,0.]
        for _ in range(5):phys.step(world)
        self.assertEqual(world["score"],[1,0]);self.assertEqual(world["round"],1)
        self.assertGreater(world["serve"],0)
        for _ in range(30):phys.step(world)
        self.assertEqual(world["score"],[1,0])
        world["serve"]=0;world["puck"]=[-4,phys.H/2,-1800,0.]
        for _ in range(5):phys.step(world)
        self.assertEqual(world["score"],[1,1])

    def test_closed_rail_rebounds_not_scores(self):
        world=phys.new(2);world["serve"]=0
        world["puck"]=[phys.W-30,60,1900.,0.]
        for _ in range(5):phys.step(world)
        self.assertLess(world["puck"][2],0)
        self.assertEqual(world["score"],[0,0])

    def test_mallet_contact_and_speed_limit(self):
        world=phys.new(2);world["serve"]=0
        world["puck"]=[250,270,0.,0.]
        phys.control(world,0,400,270)
        for _ in range(20):phys.step(world)
        self.assertGreater(world["puck"][2],0)
        self.assertLessEqual(math.hypot(*world["puck"][2:]),phys.MAX_PUCK_SPEED)
        self.assertGreater(world["hit"],0)

    def test_speed_collision_substep_safe_and_fast_half_crossing(self):
        world=phys.new(2);world["serve"]=0
        # A full fast swipe still advances within the collision-safe substep.
        phys.control(world,0,455,45)
        start=world["paddles"][0][:2]
        phys.step(world)
        self.assertLessEqual(math.dist(start,world["paddles"][0][:2]),phys.MAX_PADDLE_SPEED*phys.DT+1e-9)
        self.assertLess(phys.MAX_PADDLE_SPEED*phys.DT+phys.MAX_PUCK_SPEED*phys.DT,phys.R+phys.PUCK)
        for _ in range(23):phys.step(world)
        self.assertEqual(world["paddles"][0][:2],[455,45])
        # A head-on high-speed collision reverses the disc rather than tunneling.
        world=phys.new(2);world["serve"]=0;world["puck"]=[299,270,-phys.MAX_PUCK_SPEED,0.]
        phys.control(world,0,455,270)
        for _ in range(3):phys.step(world)
        self.assertGreater(world["puck"][2],0.)

    def test_moving_puck_grazes_stationary_mallet_continuously(self):
        world=phys.new(2);world["serve"]=0
        # Both endpoints are outside the stationary circle, but the puck
        # crosses the near-tangent chord at full speed within a tick.
        world["paddles"][0]=[200.,200.,0.,0.]
        world["targets"][0]=[200.,200.]
        world["puck"]=[190.,268.5,2400.,0.]
        phys.step(world)
        self.assertGreater(world["contact"],0)
        self.assertGreater(world["puck"][3],0.)
        self.assertGreaterEqual(math.dist(world["puck"][:2],world["paddles"][0][:2]),phys.CONTACT-.1)

    def test_moving_mallet_grazes_stationary_disc_continuously(self):
        world=phys.new(2);world["serve"]=0
        world["paddles"][0]=[200.,200.,0.,0.]
        world["targets"][0]=[400.,200.]
        world["puck"]=[210.,268.5,0.,0.]
        phys.step(world)
        self.assertGreater(world["hit"],0)
        self.assertGreater(math.hypot(*world["puck"][2:]),100.)
        self.assertGreaterEqual(math.dist(world["puck"][:2],world["paddles"][0][:2]),phys.CONTACT-.1)

    def test_high_speed_puck_repeated_head_on_blocks(self):
        for px,py,direction in [(180,270,-1),(820,270,1)]:
            world=phys.new(2);world["serve"]=0
            world["puck"]=[px-direction*175.,py,direction*phys.MAX_PUCK_SPEED,0.]
            for _ in range(8):phys.step(world)
            self.assertGreater(world["hit"],0)
            self.assertLess(world["puck"][2]*direction,0.)
            self.assertEqual(world["score"],[0,0])
            for pad in world["paddles"]:
                self.assertGreaterEqual(math.dist(world["puck"][:2],pad[:2]),phys.CONTACT-.1)

    def test_fast_mallet_pressing_disc_against_closed_rail_never_overlaps(self):
        world=phys.new(2);world["serve"]=0
        world["paddles"][0]=[110.,100.,0.,0.]
        world["targets"][0]=[45.,100.]
        world["puck"]=[24.,100.,0.,0.]
        for _ in range(30):
            phys.step(world)
            self.assertGreaterEqual(math.dist(world["puck"][:2],world["paddles"][0][:2]),phys.CONTACT-.1)
            self.assertEqual(world["score"],[0,0])

    def test_serve_pause_does_not_allow_mallet_covering_centre(self):
        world=phys.new(2)
        phys.control(world,0,phys.W/2,phys.H/2)
        phys.control(world,1,phys.W/2,phys.H/2)
        for _ in range(90):
            phys.step(world)
            for pad in world["paddles"]:
                self.assertGreaterEqual(math.dist(world["puck"][:2],pad[:2]),phys.CONTACT-.1)
        self.assertGreater(world["serve"],0)
        self.assertEqual(world["score"],[0,0])

    def test_random_four_player_sweeps_no_interpenetration(self):
        import random
        rng=random.Random(349)
        world=phys.new(4)
        for tick in range(12000):
            if tick%8==0:
                for slot in range(4):phys.control(world,slot,rng.uniform(0,phys.W),rng.uniform(0,phys.H))
            phys.step(world)
            self.assertFalse(phys.overlaps(*world["puck"][:2],world["paddles"],margin=phys.CONTACT-.1))
        self.assertGreater(world["hit"],100)
        self.assertGreater(sum(world["score"]),0)

    def test_four_disjoint_areas_and_finite_only(self):
        world=phys.new(4)
        for slot in range(4):
            self.assertFalse(phys.control(world,slot,float("nan"),0))
            self.assertFalse(phys.control(world,slot,True,20))
            self.assertTrue(phys.control(world,slot,1e20,-1e20))
            x,y=world["targets"][slot];lo,hi,a,b=phys.bounds(slot,4)
            self.assertTrue(lo<=x<=hi and a<=y<=b)
        self.assertFalse(phys.control(world,5,0,0))

    def test_slow_disc_restarts_and_cpu_difficulty(self):
        a,b=phys.new(2),phys.new(2)
        for w in (a,b):w["puck"]=[700.,100.,0.,0.]
        phys.computer(a,1);phys.computer(b,5)
        self.assertGreater(math.dist(b["targets"][1],b["paddles"][1][:2]),math.dist(a["targets"][1],a["paddles"][1][:2]))
        a["serve"]=0.;a["puck"]=[500.,270.,0.,0.]
        for _ in range(310):phys.step(a)
        self.assertGreater(a["serve"],0)

class Rooms(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.cid=-1001
        self.users={i:NS(id=i,is_bot=False,full_name=f"Player {i}") for i in range(1,10)}
        self.bot=NS(username="testbot",send_message=AsyncMock(return_value=NS(message_id=42)),
                    edit_message_text=AsyncMock(),get_chat_member=AsyncMock(side_effect=self.member))
        self.record=Mock()
        self.A=NS(enabled=lambda cid:cid==self.cid or cid>0,uidname=lambda u:u.full_name,
                  CORE={"game_record":self.record,"OWNER_ID":4},hockey=hockey)
        for ctx in (patch.object(live,"A",self.A),patch.object(live,"BOT",self.bot),
                    patch.object(live,"ROOMS",{}),patch.object(hockey,"SESSIONS",{}),
                    patch.object(live,"muted",return_value=False)):
            ctx.start();self.addCleanup(ctx.stop)
        self.s=hockey.build(self.A,self.bot,self.cid,self.users[1])
        self.addAsyncCleanup(self.cleanup)

    async def member(self,chat_id=None,user_id=None):
        return NS(user=self.users[user_id],status="left" if user_id==5 else "member")

    async def cleanup(self):
        for s in tuple(hockey.SESSIONS.values()):
            hockey.drop(self.A,s["cid"])
        await asyncio.sleep(0)

    async def act(self,uid,action,**data):
        return await live.dispatch(uid,dict(action=action,room=self.s["id"],page=f"player-{uid:012d}",rev=self.s["rev"],**data))

    async def singles(self):
        await self.act(1,"human")
        self.assertTrue(live.invite_open(self.s))
        out=await live.open_invite_link(2,self.s["invite_code"])
        self.assertEqual(out["path"],"/hockey/?room="+self.s["id"])
        return await self.act(2,"state")

    async def test_singles_same_invitation_turns_to_spectator(self):
        v=await self.singles()
        self.assertEqual(v["phase"],"playing")
        self.assertEqual(v["roster"][1]["side"],1)
        self.assertFalse(live.invite_open(self.s))
        self.assertIsNone(live.lookup_code(self.s["invite_code"]))
        self.assertIs(hockey.watch_code(self.s["invite_code"]),self.s)
        d=await live.open_invite_link(5,self.s["invite_code"])
        self.assertEqual(d["path"],"/hockey/?room="+self.s["id"])
        v=await self.act(5,"state",device="5"*32)
        self.assertTrue(v["spectator"]);self.assertFalse(v["member"])
        self.assertNotIn("voice",v);self.assertNotIn("shareUrl",v)
        msg=await self.act(5,"chat",text="لعب حلو")
        self.assertTrue(msg["chat"][0]["spectator"])
        self.assertEqual((await self.act(1,"state"))["chat"][0]["text"],"لعب حلو")
        for action,args in [("sync",{"x":80,"y":80}),("join",{}),("resign",{}),("voice_invite",{"key":KEY,"device":"5"*32})]:
            with self.assertRaises(live.Denied):await self.act(5,action,**args)
        with self.assertRaises(live.Denied):await self.act(6,"state")
        await self.act(1,"set_entry",open=False)
        with self.assertRaises(live.Expired):await live.open_invite_link(6,self.s["invite_code"])

    async def test_doubles_controls_and_score_records(self):
        await self.act(1,"doubles")
        for uid in (2,3,4):await self.act(uid,"join")
        self.assertEqual(self.s["seats"],{1:0,2:1,3:2,4:3})
        for uid in (1,2,3,4):
            v=await self.act(uid,"sync",x=5000,y=-30)
            self.assertNotIn("roster",v)
            self.assertEqual(v["phase"],"playing")
            self.assertEqual(v["frame"]["score"],[0,0])
        w=self.s["world"]
        for i,t in enumerate(w["targets"]):
            self.assertEqual(tuple(t),phys.limit(i,4,5000,-30))
        with self.assertRaises(live.Denied):await self.act(1,"sync",x=float("inf"),y=30)
        await hockey.finish(self.A,self.s,0,"اختبار")
        self.assertEqual({c.args[2]:c.args[5] for c in self.record.call_args_list},{1:3,2:-1,3:3})
        self.assertIsNone(hockey.watch_code(self.s["invite_code"]))

    async def test_numbered_movement_ack_rate_limit_and_stale_packets(self):
        await self.singles()
        first=await self.act(1,"sync",x=210,y=115,inputSeq=1)
        self.assertEqual(first["inputAck"],1)
        # An acknowledgement is withheld if a command was throttled; retry the
        # same newest command rather than losing a final touch-end position.
        self.s["lastControl"][1]=time.monotonic()+1
        limited=await self.act(1,"sync",x=430,y=400,inputSeq=2)
        self.assertEqual(limited["inputAck"],1)
        self.assertEqual(self.s["world"]["targets"][0],[210,115])
        self.s["lastControl"][1]=0
        second=await self.act(1,"sync",x=430,y=400,inputSeq=2)
        self.assertEqual(second["inputAck"],2)
        self.s["lastControl"][1]=0
        old=await self.act(1,"sync",x=100,y=100,inputSeq=1)
        self.assertEqual(old["inputAck"],2)
        self.assertEqual(self.s["world"]["targets"][0],[430,400])
        # A stale legacy packet is also ignored once a numbered stream is active.
        await self.act(1,"sync",x=100,y=100)
        self.assertEqual(self.s["world"]["targets"][0],[430,400])
        self.assertEqual((await self.act(2,"state"))["inputAck"],0)
        for seq in (True,0,-1,2**53,1.5,None):
            with self.assertRaises(live.Denied):
                await self.act(1,"sync",x=430,y=400,inputSeq=seq)
        await live.open_invite_link(5,self.s["invite_code"])
        self.assertNotIn("inputAck",await self.act(5,"state"))
        with self.assertRaises(live.Denied):await self.act(5,"sync",inputSeq=1)

    async def test_voice_exact_roster_and_cleanup(self):
        await self.singles()
        ring=(await self.act(1,"voice_invite",key=KEY,device="1"*32))["voice"]
        self.assertEqual(ring["phase"],"ring")
        joined=(await self.act(2,"voice_accept",callId=ring["id"],key=KEY,device="2"*32))["voice"]
        self.assertEqual(joined["phase"],"talk")
        ticket=joined["peers"][0]["ticket"]
        with relay.LOCK:link=relay.TICKETS[ticket][0]
        self.assertTrue(link.live())
        await self.act(1,"resign")
        self.assertFalse(link.live())

    async def test_four_minute_deadline_and_guest_block(self):
        deadline=self.s["deadline"]
        self.assertAlmostEqual(deadline-time.monotonic(),240,delta=1)
        await self.act(1,"doubles")
        await self.act(2,"join")
        self.assertEqual(self.s["deadline"],deadline)
        with self.assertRaises(live.Denied):await self.act(3,"sync",x=10,y=10)

    async def test_score_seven_ends_match(self):
        await self.singles()
        self.s["world"]["score"][0]=6
        self.s["world"]["serve"]=0
        self.s["world"]["puck"]=[phys.W-4,phys.H/2,1800,0.]
        await asyncio.sleep(.15)
        self.assertEqual(self.s["phase"],"finished")
        self.assertEqual(self.s["result"]["team"],0)
        self.assertEqual(self.s["world"]["score"],[7,0])
        other=await self.act(2,"sync",x=700,y=250)
        self.assertEqual(other["phase"],"finished")
        self.assertEqual(other["frame"]["score"],[7,0])

    async def test_solo_guard_and_cpu_mode(self):
        solo=hockey.build(self.A,self.bot,7,self.users[7])
        page="private-room-12345"
        v=await live.dispatch(7,dict(room=solo["id"],page=page,action="computer",rev=1,level=5))
        self.assertTrue(v["privateSolo"]);self.assertEqual(v["level"],5)
        self.assertIn("الكمبيوتر",[p["name"] for p in v["roster"]])
        for uid,action in [(8,"state"),(7,"chat"),(7,"voice_invite"),(7,"join")]:
            with self.assertRaises(live.Denied):await live.dispatch(uid,dict(room=solo["id"],page=page,action=action))
        await hockey.finish(self.A,solo,0,"اختبار")
        self.record.assert_not_called()

    async def test_local_practice_is_private_no_server_rally_and_no_points(self):
        solo=hockey.build(self.A,self.bot,7,self.users[7])
        page="private-room-local"
        v=await live.dispatch(7,dict(room=solo["id"],page=page,action="computer",rev=1,level=5,localPractice=True))
        self.assertTrue(v["localPractice"])
        self.assertEqual(solo["tick"],0)
        await asyncio.sleep(.1)
        self.assertEqual(solo["tick"],0)
        self.assertEqual(solo["world"]["puck"][:2],[500.,270.])
        for uid,score in [(8,[7,1]),(7,[6,3]),(7,[8,0]),(7,[7,7]),(7,[True,7])]:
            with self.assertRaises(live.Denied):
                await live.dispatch(uid,dict(room=solo["id"],page=page,action="practice_finish",score=score))
        result=await live.dispatch(7,dict(room=solo["id"],page=page,action="practice_finish",score=[7,4]))
        self.assertEqual(result["phase"],"finished")
        self.assertTrue(result["result"]["won"])
        self.assertEqual(result["frame"]["score"],[7,4])
        self.record.assert_not_called()
        repeat=await live.dispatch(7,dict(room=solo["id"],page=page,action="practice_finish",score=[7,4]))
        self.assertEqual(repeat["frame"]["score"],[7,4])

    async def test_group_cannot_enable_local_practice_or_submit_score(self):
        await self.act(1,"computer",localPractice=True)
        self.assertFalse(self.s.get("localPractice"))
        with self.assertRaises(live.Denied):await self.act(1,"practice_finish",score=[7,0])
        self.assertEqual(self.s["world"]["score"],[0,0])

    async def test_stream_reuses_existing_seat_auth_and_rejects_viewer_input(self):
        import hockey_socket
        await self.singles()
        base={"room":self.s["id"],"page":"player-000000000001","device":""}
        # Same authenticated seat, exact page, same sequence/ack as HTTP.
        view=await hockey_socket.tick(1,base,{"x":345,"y":132,"inputSeq":1},False,"fixture")
        self.assertEqual(view["inputAck"],1)
        self.assertEqual(self.s["world"]["targets"][0],[345,132])
        for uid,bad in [(1,{**base,"page":"old-page-1"}),(6,base)]:
            with self.assertRaises(live.Denied):
                await hockey_socket.tick(uid,bad,None,False,"fixture")
        await live.open_invite_link(5,self.s["invite_code"])
        viewer=await hockey_socket.tick(5,base,None,False,"fixture")
        self.assertTrue(viewer["spectator"])
        with self.assertRaises(live.Denied):
            await hockey_socket.tick(5,base,{"x":50,"y":50,"inputSeq":2},False,"fixture")
        self.assertEqual(self.s["world"]["targets"][0],[345,132])

    async def test_assets_routes(self):
        for path in ("/hockey/","/hockey/style.css","/hockey/main.js"):
            filename,ctype=student_web.ASSETS[path]
            self.assertTrue((student_web.BASE/filename).is_file())
