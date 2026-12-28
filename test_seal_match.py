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
          const {grid,player,exit,spawns,collectibles,gold,guardRoute,gemTypes}=e.create(i);
          console.log(JSON.stringify({grid,player,exit,spawns,gold,guardRoute,gemTypes,collectibles:[...collectibles].sort((a,b)=>a-b)}));
        }"""
        rows=subprocess.check_output(["node","-e",js],cwd=Path(__file__).resolve().parent,text=True)
        for stage,line in enumerate(rows.splitlines(),1):
            v=game.view(game.create(stage,now=0))
            actual={k:v[k] for k in ("grid","player","exit","collectibles","gold","gemTypes")}
            actual["spawns"]=v["pursuers"]
            actual["guardRoute"]=[dict(x=x,y=y) for x,y in game.layout(stage)["guard_route"]]
            self.assertEqual(actual,json.loads(line),stage)
        self.assertRaises(ValueError,game.create,31)

    def setUp(self):
        self.s=game.create(now=0)
        self.s["grid"]=[[1]*11]+[[1]+[0]*9+[1] for _ in range(9)]+[[1]*11]
        self.s["positions"].update(runner=(1,1),hunter=(8,8),ai=(9,9))
        self.s.update(exit=(3,1),collectibles={13},gold=-1,remaining=1,gemTypes={})

    def test_runner_collects_and_ends_after_key_and_gate(self):
        self.assertTrue(game.input_direction(self.s,"runner","right",now=0))
        events=game.tick(self.s,.11)
        self.assertEqual([e["type"] for e in events],["move","collect","key_reveal"])
        self.assertEqual(self.s["score"],10)
        self.assertFalse(self.s["hasKey"])
        self.assertIsNotNone(self.s["keyCell"])
        p=self.s["positions"]
        blocked=game._key(self.s,self.s["exit"])
        dist,_=game._distances(self.s,p["runner"],blocked)
        self.assertGreaterEqual(dist[self.s["keyCell"]],5)
        self.assertNotIn(game._point(self.s,self.s["keyCell"]),(p["hunter"],p["ai"],self.s["exit"]))
        x,y=game._point(self.s,self.s["keyCell"])
        # Put the runner next to the surfaced key to exercise the pickup separately.
        p["runner"]=(x-1,y) if x>1 and (x-1,y)!=self.s["exit"] else (x+1,y)
        self.s["direction"]["runner"]="right" if p["runner"][0]<x else "left"
        self.assertIn({"type":"key_pickup"},game._step(self.s,"runner",.2))
        self.assertTrue(self.s["hasKey"])
        self.assertIsNone(self.s["keyCell"])
        p["runner"]=(2,1)
        self.s["direction"]["runner"]="right"
        self.assertIn({"type":"clear"},game._step(self.s,"runner",.3))
        self.assertEqual(self.s["winner"],"runner")
        self.assertEqual(game.tick(self.s,5),[])
        next_board=game.next_stage(self.s,now=1)
        self.assertEqual((next_board["stage"],next_board["score"]),(2,10))
        self.assertIsNone(next_board["keyCell"])
        self.assertFalse(next_board["hasKey"])

    def test_each_stage_has_predicted_amount_and_all_three_variants(self):
        for stage in range(1,31):
            s=game.layout(stage)
            self.assertEqual(len(s["collectibles"]),12+stage+(stage-1)//4)
            self.assertEqual(set(s["gemTypes"].values()),{"blue","purple","red"})
            self.assertNotIn(str(s["gold"]),s["gemTypes"])
        for gem,points in (("blue",10),("purple",15),("red",20)):
            self.setUp()
            self.s["gemTypes"]={"13":gem}
            game.input_direction(self.s,"runner","right",now=0)
            self.assertIn(dict(type="collect",points=points,gold=False,gem=gem),game.tick(self.s,.11))

    def test_gold_collects_bonus_and_increases_speed_temporarily(self):
        self.s.update(exit=(9,1),gold=13)
        self.assertTrue(game.input_direction(self.s,"runner","right",now=0))
        events=game.tick(self.s,.11)
        self.assertIn({"type":"collect","points":30,"gold":True,"gem":"gold"},events)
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
        self.s.update(guard_route=((1,3),(1,4),(1,5)))
        self.s["positions"].update(ai=(1,3),runner=(1,4))
        self.assertEqual(game.tick(self.s,2.99),[])
        events=game.tick(self.s,3)
        self.assertEqual(events[-1],{"type":"caught","by":"ai"})
        self.assertEqual(self.s["winner"],"hunter")

    def test_gate_patrol_stays_nearby_and_does_not_hog_gate(self):
        for stage in range(1,31):
            s=game.create(stage,now=0)
            distance,_=game._distances(s,s["exit"])
            self.assertEqual([distance[game._key(s,p)] for p in s["guard_route"]],[2,3,4])
            depths=[]
            for i in range(45):
                game._step(s,"ai",i)
                depths.append(distance[game._key(s,s["positions"]["ai"])])
            self.assertEqual(set(depths),{2,3,4})
            self.assertEqual(s["status"],"playing")
            self.assertEqual(s["positions"]["hunter"],s["spawns"][0])

    def test_closed_gate_cannot_be_entered_without_key(self):
        self.s["collectibles"]={14+11}
        self.s["positions"]["runner"]=(2,1)
        game.input_direction(self.s,"runner","right",now=0)
        game.tick(self.s,.11)
        self.assertEqual(self.s["positions"]["runner"],(2,1))
        self.s.update(collectibles=set(),remaining=0)
        game.tick(self.s,.3)
        self.assertEqual(self.s["positions"]["runner"],(2,1))
        self.assertEqual(self.s["status"],"playing")
        self.s["hasKey"]=True
        game.tick(self.s,.5)
        self.assertEqual(self.s["status"],"cleared")

    def test_human_hunter_cannot_enter_the_gate_approach(self):
        self.s["positions"]["hunter"]=(3,3)
        self.s["direction"]["hunter"]="up"
        self.assertEqual(game._step(self.s,"hunter",1),[])
        self.assertEqual(self.s["positions"]["hunter"],(3,3))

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
