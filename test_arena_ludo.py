import asyncio, random, time, unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch
import arcade_live as live
import arcade_private as private
import arena_ludo as ludo
import arena_ludo_rules as rules
import arena_carrom_voice as voice
from test_arena_carrom_voice import KEY
import student_web

class Rules(unittest.TestCase):
    def test_start_six_three_sixes_and_exact_home(self):
        g=rules.new([0,2])
        rules.roll(g,0,4);self.assertEqual(g["turn"],2)
        rules.roll(g,2,6);rules.move(g,2,0);self.assertEqual(g["pieces"][2][0],0)
        rules.roll(g,2,6);rules.move(g,2,0)
        rules.roll(g,2,6);self.assertEqual(g["turn"],0);self.assertEqual(g["pieces"][2][0],6)
        g["pieces"][0]=[55,rules.HOME,rules.HOME,rules.HOME]
        rules.roll(g,0,2);self.assertEqual(g["turn"],2)
        g["turn"]=0;rules.roll(g,0,1);rules.move(g,0,0)
        self.assertEqual(g["winner"],0)
    def test_capture_safe_and_blockades(self):
        g=rules.new([0,1]);g["pieces"][0][0]=12;g["pieces"][1][0]=1
        rules.roll(g,0,2);rules.move(g,0,0)
        self.assertEqual(g["pieces"][1][0],-1);self.assertEqual(g["turn"],0)
        g["pieces"][0][0]=12;g["pieces"][1][0]=0
        rules.roll(g,0,1);rules.move(g,0,0);self.assertEqual(g["pieces"][1][0],0)
        g["turn"]=0;g["pieces"][0][0]=12;g["pieces"][1][:2]=[2,2]
        rules.roll(g,0,4);self.assertEqual(g["turn"],1)
    def test_invalid_and_three_player_forfeit(self):
        g=rules.new([0,1,2])
        with self.assertRaises(ValueError):rules.roll(g,1)
        rules.roll(g,0,6)
        with self.assertRaises(ValueError):rules.roll(g,0)
        with self.assertRaises(ValueError):rules.move(g,0,True)
        rules.forfeit(g,0);self.assertEqual(g["turn"],1);rules.forfeit(g,1);self.assertEqual(g["winner"],2)
    def test_many_complete_games_invariants(self):
        rng=random.Random(431)
        for slots in ([0,2],[0,1,2],[0,1,2,3]):
            for seed in range(25):
                g=rules.new(slots)
                for turn in range(20000):
                    if g["winner"] is not None:break
                    s=g["turn"]
                    if g["die"] is None:rules.roll(g,s,rng.randint(1,6))
                    else:rules.move(g,s,rules.choice(g,s))
                    self.assertTrue(all(-1<=x<=rules.HOME for ps in g["pieces"].values() for x in ps))
                self.assertIsNotNone(g["winner"]);self.assertEqual(g["pieces"][g["winner"]],[rules.HOME]*4)
    def test_assets(self):
        for url in ("/ludo/","/ludo/style.css","/ludo/main.js"):
            self.assertTrue((student_web.BASE/student_web.ASSETS[url][0]).exists())
        for f in ("arcade_lobby.html","game_join.js"):self.assertNotIn("data-game=\"hockey\"",Path(f).read_text())
class Rooms(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.users={i:NS(id=i,is_bot=False,full_name="Player "+str(i)) for i in range(1,8)}
        self.bot=NS(username="testbot",get_chat_member=AsyncMock(side_effect=lambda chat_id,user_id:NS(user=self.users[user_id],status="left" if user_id==6 else "member")),send_message=AsyncMock(return_value=NS(message_id=42)),edit_message_text=AsyncMock())
        self.record=Mock();self.A=NS(ludo=ludo,enabled=lambda _:True,uidname=lambda u:u.full_name,valid=AsyncMock(return_value=True),CORE={"OWNER_ID":7,"game_record":self.record})
        for obj,k,v in [(live,"ROOMS",{}),(live,"A",self.A),(live,"BOT",self.bot),(live,"muted",Mock(return_value=False)),(ludo,"SESSIONS",{})]:
            p=patch.object(obj,k,v);p.start();self.addCleanup(p.stop)
        self.addAsyncCleanup(self.cleanup)
    async def cleanup(self):
        for cid in list(ludo.SESSIONS):ludo.drop(self.A,cid)
        await asyncio.sleep(0)
    async def act(self,s,uid,action="state",**body):
        return await live.dispatch(uid,dict(room=s["id"],action=action,page=f"page-{uid:012d}",rev=s["rev"],**body))
    async def room(self,size):
        s=ludo.build(self.A,self.bot,-100,self.users[1],size=size)
        s["mid"]=42;self.assertGreaterEqual(s["deadline"]-time.monotonic(),239)
        await self.act(s,1)
        for uid in range(2,size+1):
            dest=await live.open_invite_link(uid,s["invite_code"])
            self.assertEqual(dest["path"],"/ludo/?room="+s["id"])
            await self.act(s,uid)
        self.assertEqual(s["phase"],"playing");return s
    async def test_two_four_and_server_randomness(self):
        for size in (2,4):
            s=await self.room(size)
            before=s["rev"]
            with patch.object(rules.secrets,"randbelow",return_value=5):
                a=await self.act(s,1,"roll",value=1)
            self.assertEqual(a["board"]["die"],6)
            with self.assertRaises(live.Denied):await self.act(s,2,"move",piece=0)
            await self.act(s,1,"move",piece=0)
            self.assertEqual(s["world"]["pieces"][0][0],0)
            self.assertGreater(s["rev"],before)
            ludo.drop(self.A,-100)
    async def test_spectator_guest_chat_and_no_controls_or_voice(self):
        s=await self.room(3)
        await live.open_invite_link(6,s["invite_code"])
        v=await self.act(s,6);self.assertTrue(v["spectator"]);self.assertFalse(v["member"]);self.assertNotIn("voice",v)
        v=await self.act(s,6,"chat",text="بالتوفيق")
        self.assertEqual(v["chat"][-1]["text"],"بالتوفيق")
        for action in ("roll","move","voice_invite","set_entry"):
            with self.assertRaises(live.Denied):await self.act(s,6,action,piece=0,open=False,device="6"*32,key=KEY)
        await self.act(s,1,"set_entry",open=False)
        with self.assertRaises(live.Expired):await live.open_invite_link(5,s["invite_code"])
    async def test_voice_three_requires_every_seat_and_terminates_on_forfeit(self):
        s=await self.room(3)
        v=await self.act(s,1,"voice_invite",device="1"*32,key=KEY)
        call=v["voice"]["id"];self.assertEqual(v["voice"]["phase"],"ring")
        v=await self.act(s,2,"voice_accept",device="2"*32,key=KEY,callId=call);self.assertEqual(v["voice"]["phase"],"ring")
        v=await self.act(s,3,"voice_accept",device="3"*32,key=KEY,callId=call);self.assertEqual(len(v["voice"]["peers"]),2)
        await self.act(s,3,"resign");self.assertIsNone(s.get("call"));self.assertEqual(s["world"]["forfeits"],[2])
        await self.act(s,2,"resign");self.assertEqual(s["result"]["winner"],0)
        self.assertEqual([x.args[5] for x in self.record.call_args_list],[3,-1,-1])
    async def test_private_and_resume(self):
        s=ludo.build(self.A,self.bot,1,self.users[1])
        v=await self.act(s,1,"computer",size=4);self.assertTrue(v["privateSolo"]);self.assertEqual(len(v["roster"]),4)
        with self.assertRaises(live.Denied):await self.act(s,2)
        with self.assertRaises(live.Denied):await self.act(s,1,"chat",text="test")
        d=await live.dispatch(1,dict(room=s["id"],action="state",page="new-page-123456789"))
        self.assertEqual(d["phase"],"playing")
        with self.assertRaises(live.Expired):await self.act(s,1)
        await ludo.finish(self.A,s,0,"انتهت");self.record.assert_not_called()
    async def test_stale_revision_and_completion_only_once(self):
        s=await self.room(2);g=s["world"];g["pieces"][0]=[55,56,56,56];g["die"]=1
        v=await live.dispatch(1,dict(room=s["id"],action="move",page="page-000000000001",rev=s["rev"]-1,piece=0))
        self.assertEqual(g["pieces"][0][0],55)
        v=await self.act(s,1,"move",piece=0);self.assertTrue(v["result"]["won"])
        await ludo.finish(self.A,s,0,"duplicate");self.assertEqual(self.record.call_count,2)
