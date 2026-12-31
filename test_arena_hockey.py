import asyncio
import math
import time
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch
import arcade_live as live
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

class RetiredHockey(unittest.IsolatedAsyncioTestCase):
    async def test_no_menu_or_active_engine(self):
        import arcade_v3 as A
        import arcade_group
        import arcade_usage
        from pathlib import Path
        self.assertFalse(hasattr(A,"hockey"))
        self.assertNotIn("hockey",arcade_group.CATEGORIES["sports"][1])
        self.assertNotIn("hockey",arcade_usage.GAMES)
        self.assertNotIn("hockey",practice.ROOM_ACTIONS)
        self.assertNotIn('data-game="hockey"',Path("arcade_lobby.html").read_text())
        msg=NS(text="/hockey",reply_text=AsyncMock())
        up=NS(effective_message=msg,callback_query=None)
        await A.command(up,NS())
        msg.reply_text.assert_awaited_once()
        self.assertIn("إيقاف",msg.reply_text.call_args.args[0])

    async def test_old_rooms_codes_and_api_are_denied(self):
        import arcade_lobby as lounge
        room={"kind":"hockey","cid":-1,"id":"oldroom","invite_code":"ABCDEFGH","phase":"lobby"}
        with patch.object(live,"ROOMS",{"oldroom":room}),patch.object(live,"A",NS(enabled=lambda _:True)):
            self.assertFalse(live.invite_open(room))
            self.assertIsNone(live.lookup_code("ABCDEFGH"))
            with self.assertRaises(live.Expired):await live.dispatch_round(1,{"room":"oldroom","action":"state"})
            with self.assertRaises(live.Expired):await live.open_invite_link(1,"ABCDEFGH")
            msg=AsyncMock()
            await live.launch(NS(effective_user=NS(id=1),effective_message=NS(reply_text=msg)),NS(),"oldroom")
            msg.assert_awaited_once()
        with self.assertRaises(live.Denied):
            await practice.dispatch(NS(),NS(),1,{"action":"hockey"},live.Denied)
        with self.assertRaises(live.Denied):
            await lounge.dispatch(NS(enabled=lambda _:True),NS(),1,{"group":lounge.link_key(-1,"test"),"action":"hockey"},"test",live.Denied)

    def test_old_assets_and_websocket_unavailable(self):
        for path in ("/hockey/main.js","/hockey/style.css","/hockey/sim.js","/hockey/audio.js","/hockey/live","/hockey/hit-v1.mp3","/hockey/clap-v1.mp3"):
            self.assertFalse(student_web.handle_get(Mock(),path))
        handler=Mock()
        self.assertTrue(student_web.handle_get(handler,"/hockey/"))
        handler.send_response.assert_called_once_with(302)
        handler.send_header.assert_any_call("Location","/lounge/?mode=solo")
