import sqlite3
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import arena_farm as farm
import farm_economy as e
import farm_rewards as rewards


class FarmRewardsTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        farm.install(self.db)
        self.t=180000
        self.step=0
        self.uid=1
        self.cid=-100001

    def go(self,action="state",cid=None,owner=False,**body):
        self.step+=1
        with patch.object(e,"now",return_value=self.t):
            result=farm.dispatch(self.db,self.cid if cid is None else cid,SimpleNamespace(id=self.uid),"مزارع",action,
                                 {"op":f"gift_test_op_{self.step}","visible":True,**body},is_bot_owner=owner)
        return result.get("farmState",result)

    def balance(self,amount,cid=None,**state):
        with farm.farm_transaction(self.db):
            y=farm.Yard(self.db,self.cid if cid is None else cid,self.uid,self.t)
            y.s.update(coins=amount,**state)
            y.write()

    def plant(self,cid=None):
        return self.go("plant",cid=cid,crop="wheat")["plots"][0]["id"]

    def test_claim_once_after_real_harvest_and_never_again_in_another_group(self):
        self.assertEqual(self.go()["milestoneGift"]["status"],"available")
        self.balance(1500)
        self.assertEqual(self.go()["coins"],1500)
        crop=self.plant()
        self.t+=180
        state=self.go("harvest",id=crop,op="repeat_harvest_op")
        self.assertEqual(state["coins"],7500)
        self.assertEqual(state["milestoneGift"]["status"],"received")
        self.assertEqual(self.go("harvest",id=crop,op="repeat_harvest_op")["coins"],7500)
        other=-100002
        self.go(cid=other)
        self.balance(1600,cid=other)
        crop=self.plant(cid=other)
        self.t+=180
        self.assertEqual(self.go("harvest",cid=other,id=crop)["coins"],1600)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM farm_log WHERE reason=?",(rewards.REWARD_LOG,)).fetchone()[0],1)

    def test_global_first_open_sets_deadline_and_transferred_production_does_not_count(self):
        self.go(owner=True)
        self.assertEqual(self.go()["coins"],50000)
        self.t+=rewards.WINDOW+1
        other=-100002
        self.go(cid=other)
        self.balance(1500,cid=other,produced=["wheat"])
        crop=self.plant(cid=other)
        self.t+=180
        state=self.go("harvest",cid=other,id=crop)
        self.assertEqual(state["milestoneGift"]["status"],"expired")
        self.assertEqual(state["coins"],1500)

    def test_at_deadline_with_historical_peak_and_rollback(self):
        self.go()
        self.balance(1500)
        crop=self.plant()
        self.balance(600)
        self.t+=rewards.WINDOW
        with patch.object(farm,"cards",side_effect=RuntimeError("rollback")):
            with self.assertRaises(RuntimeError):
                self.go("harvest",id=crop,op="retry_after_rollback")
        state=self.go("harvest",id=crop,op="retry_after_rollback")
        self.assertEqual(state["coins"],6600)
        self.assertEqual(state["milestoneGift"]["status"],"received")


if __name__=="__main__":
    unittest.main()
