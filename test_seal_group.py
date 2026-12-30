import sqlite3
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import arcade_season
import seal_group


class Denied(Exception):
    pass


class SealGroupTest(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        arcade_season.install(self.db)
        def record(cid,e,uid,name,game,points,won):
            arcade_season.record(self.db,cid,e,uid,name,game,points,"2026-12-27")
        self.api=SimpleNamespace(CORE={"game_record":record},uidname=lambda u:u.name)
        self.bot=SimpleNamespace(username="TestSealBot")
        self.players=[SimpleNamespace(id=i,name=f"لاعب {i}") for i in range(1,4)]
        self.now=10
        self.mock=patch("seal_group.time.monotonic",lambda:self.now)
        self.mock.start()
        seal_group.ROOMS.clear()

    def tearDown(self):
        seal_group.ROOMS.clear()
        self.mock.stop()
        self.db.close()

    def run_action(self, player, action, cid=-5, **kwargs):
        return seal_group.dispatch(self.api,self.bot,cid,self.players[player-1],"seal_"+action,kwargs,Denied)

    def test_two_seats_roles_chat_and_idempotent_resignation(self):
        room=self.run_action(1,"create")["sealRoom"]
        self.assertEqual(self.run_action(1,"create")["sealRoom"],room)
        host=self.run_action(1,"state",room=room)["sealState"]
        self.assertEqual(host["left"],240)
        self.assertEqual(host["invite"]["url"],"https://t.me/TestSealBot?start=lounge_seal_"+room)
        with self.assertRaises(Denied):
            self.run_action(2,"state",cid=-6,room=room)
        with self.assertRaises(Denied):
            self.run_action(2,"chat",room=room,text="Guest")
        self.now+=121  # invitation must remain valid after the old two-minute cutoff
        hunter=self.run_action(2,"state",room=room)["sealState"]
        self.assertEqual(hunter["phase"],"playing")
        self.assertEqual(hunter["role"],"hunter")
        self.assertEqual(len(hunter["players"]),2)
        self.assertIsNone(hunter["invite"])
        with self.assertRaises(Denied):
            self.run_action(3,"state",room=room)
        with self.assertRaises(Denied):
            self.run_action(1,"move",room=room,direction="diagonal")
        self.assertEqual(self.run_action(1,"move",room=room,direction="left")["sealState"]["role"],"runner")
        with self.assertRaises(Denied):
            self.run_action(1,"chat",room=room,text="\u202e")
        self.run_action(1,"chat",room=room,text="  أهلاً\u202e   وسهلاً ")
        chat=self.run_action(2,"state",room=room)["sealState"]["chat"]
        self.assertEqual(chat,[dict(id=1,name="لاعب 1",text="أهلاً وسهلاً",mine=False)])
        with self.assertRaises(Denied):
            self.run_action(1,"chat",room=room,text="rate limit")
        finished=self.run_action(2,"leave",room=room)["sealState"]
        self.assertEqual((finished["phase"],finished["winner"],finished["reason"]),("finished","runner","withdrawal"))
        self.run_action(2,"leave",room=room)
        self.run_action(1,"state",room=room)
        self.assertEqual(arcade_season.total(self.db,-5,1,"seal"),8)
        self.assertEqual(arcade_season.total(self.db,-5,2,"seal"),4)
        with self.assertRaises(Denied):
            self.run_action(1,"chat",room=room,text="Finished")

    def test_expired_and_cancelled_never_score(self):
        room=self.run_action(1,"create")["sealRoom"]
        self.now+=240
        with self.assertRaises(Denied):
            self.run_action(2,"state",room=room)
        state=self.run_action(1,"state",room=room)["sealState"]
        self.assertEqual((state["phase"],state["reason"]),("closed","expired"))
        second=self.run_action(1,"create")["sealRoom"]
        self.assertNotEqual(second,room)
        self.assertEqual(self.run_action(1,"leave",room=second)["sealState"]["reason"],"cancelled")
        self.assertEqual(arcade_season.total(self.db,-5,1,"seal"),5)
        seal_group.drop(-5)
        self.assertFalse(seal_group.ROOMS)


    def test_campaign_keeps_roles_score_and_chat_until_final_win(self):
        room=self.run_action(1,"create")["sealRoom"]
        self.run_action(2,"state",room=room)
        self.run_action(1,"chat",room=room,text="بالتوفيق")
        obj=seal_group.ROOMS[room]
        for stage in range(1,31):
            board=obj["board"]
            self.assertEqual(board["stage"],stage)
            board.update(status="cleared" if stage<30 else "won",winner="runner",score=stage*10)
            out=self.run_action(1,"state",room=room)["sealState"]
            self.assertEqual(out["stage"],stage)
            if stage==30:
                self.assertEqual((out["phase"],out["winner"]),("finished","runner"))
                break
            self.assertEqual((out["phase"],out["winner"],out["left"]),("intermission",None,3))
            self.assertEqual(out["board"]["status"],"cleared")
            self.assertEqual(self.run_action(2,"create")["sealRoom"],room)
            self.assertTrue(seal_group.can_open(obj,2,self.now))
            self.assertFalse(seal_group.can_open(obj,3,self.now))
            with self.assertRaises(Denied):
                self.run_action(3,"state",room=room)
            self.assertEqual(arcade_season.total(self.db,-5,1,"seal"),5)
            self.now+=2.5
            out=self.run_action(2,"state",room=room)["sealState"]
            self.assertEqual((out["phase"],out["role"],out["stage"],out["left"]),("playing","hunter",stage+1,600))
            self.assertEqual(out["board"]["score"],stage*10)
            self.assertEqual(out["chat"][0]["text"],"بالتوفيق")
            self.assertEqual([p["role"] for p in out["players"]],["runner","hunter"])
        self.run_action(1,"state",room=room)
        self.assertEqual(arcade_season.total(self.db,-5,1,"seal"),8)
        self.assertEqual(arcade_season.total(self.db,-5,2,"seal"),4)

    def test_transition_leave_scores_and_abandonment_has_no_phantom_winner(self):
        room=self.run_action(1,"create")["sealRoom"]
        self.run_action(2,"state",room=room)
        seal_group.ROOMS[room]["board"].update(status="cleared",winner="runner")
        self.run_action(1,"state",room=room)
        end=self.run_action(1,"leave",room=room)["sealState"]
        self.assertEqual((end["winner"],end["reason"]),("hunter","withdrawal"))
        self.assertEqual(arcade_season.total(self.db,-5,2,"seal"),8)
        room=self.run_action(1,"create")["sealRoom"]
        self.run_action(2,"state",room=room)
        seal_group.ROOMS[room]["board"].update(status="cleared",winner="runner")
        self.run_action(2,"state",room=room)
        self.now+=303
        seal_group.sweep(self.now)
        self.assertNotIn(room,seal_group.ROOMS)
        self.assertEqual(arcade_season.total(self.db,-5,2,"seal"),8)


if __name__=="__main__":
    unittest.main()
