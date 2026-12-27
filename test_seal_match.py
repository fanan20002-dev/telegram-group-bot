import json
from pathlib import Path
import shutil
import subprocess
import unittest
import seal_match as game


class SealMatchTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"),"Node required for client/server parity")
    def test_all_30_stages_match_browser_engine(self):
        js = """const e=require('./seal_engine.js');for(let i=1;i<=30;i++){
          const {grid,player,exit,spawns,collectibles,gold}=e.create(i);
          console.log(JSON.stringify({grid,player,exit,spawns,gold,collectibles:[...collectibles].sort((a,b)=>a-b)}));
        }"""
        rows=subprocess.check_output(["node","-e",js],cwd=Path(__file__).resolve().parent,text=True)
        for stage,line in enumerate(rows.splitlines(),1):
            v=game.view(game.create(stage,now=0))
            actual={k:v[k] for k in ("grid","player","exit","collectibles","gold")}
            actual["spawns"]=v["pursuers"]
            self.assertEqual(actual,json.loads(line),stage)
        self.assertRaises(ValueError,game.create,31)

    def setUp(self):
        self.s=game.create(now=0)
        self.s["grid"]=[[1]*11]+[[1]+[0]*9+[1] for _ in range(9)]+[[1]*11]
        self.s["positions"].update(runner=(1,1),hunter=(8,8),ai=(9,9))
        self.s.update(exit=(3,1),collectibles={13},gold=-1,remaining=1)

    def test_runner_collects_and_ends_even_without_recent_polls(self):
        self.assertTrue(game.input_direction(self.s,"runner","right",now=0))
        events=game.tick(self.s,1)
        self.assertEqual([e["type"] for e in events],["move","collect","move","clear"])
        self.assertEqual(self.s["score"],10)
        self.assertEqual(self.s["winner"],"runner")
        self.assertEqual(game.tick(self.s,5),[])
        self.assertEqual(game.next_stage(self.s,now=1)["stage"],2)
        self.assertEqual(game.next_stage(self.s,now=1)["score"],10)

    def test_gold_collects_bonus_and_increases_speed_temporarily(self):
        self.s.update(exit=(9,1),gold=13)
        self.assertTrue(game.input_direction(self.s,"runner","right",now=0))
        events=game.tick(self.s,.11)
        self.assertIn({"type":"collect","points":30,"gold":True},events)
        self.assertTrue(game.view(self.s)["boost"])
        self.assertLess(self.s["next_at"]["runner"],.20)
        game.input_direction(self.s,"runner",None,now=.11)
        game.tick(self.s,2.8)
        self.assertFalse(game.view(self.s)["boost"])

    def test_human_hunter_win_no_self_claim(self):
        self.s["positions"]["hunter"]=(1,2)
        self.assertFalse(game.input_direction(self.s,"ai","up",now=0))
        self.assertFalse(game.input_direction(self.s,"hunter",{},now=0))
        self.assertTrue(game.input_direction(self.s,"hunter","up",now=0))
        events=game.tick(self.s,.3)
        self.assertEqual(events[-1],{"type":"caught","by":"hunter"})
        self.assertEqual(self.s["winner"],"hunter")
        self.assertIs(game.next_stage(self.s),self.s)

    def test_ai_catches_after_grace(self):
        self.s["positions"]["ai"]=(1,2)
        self.assertEqual(game.tick(self.s,2.99),[])
        events=game.tick(self.s,3)
        self.assertEqual(events[-1],{"type":"caught","by":"ai"})
        self.assertEqual(self.s["winner"],"hunter")

    def test_holding_then_stop_and_no_retroactive_motion(self):
        self.assertTrue(game.input_direction(self.s,"hunter","left",now=1))
        self.assertEqual(self.s["positions"]["hunter"],(8,8))
        game.tick(self.s,1.15)
        self.assertEqual(self.s["positions"]["hunter"],(7,8))
        self.assertTrue(game.input_direction(self.s,"hunter",None,now=1.15))
        game.tick(self.s,2)
        self.assertEqual(self.s["positions"]["hunter"],(7,8))
        self.assertEqual(game.view(self.s)["pursuers"][0],{"x":7,"y":8})
        json.dumps(game.view(self.s))


if __name__=="__main__":
    unittest.main()
