import test_arena_farm as fixtures_module
import unittest
import arena_farm as f
import arena_estates as estate
import farm_economy as e


class EstateTests(unittest.TestCase):
    def setUp(self):
        fixtures=fixtures_module.FarmTests()
        fixtures.setUp();self.addCleanup(fixtures.doCleanups)
        self.h=fixtures
        self.h.edit(1,coins=52_000)
        self.h.go(1,"buy_yard")

    def go(self,uid,act="state",**fields):
        return self.h.go(uid,act,**fields)

    def qualify(self,uid,yard,*,build=5,produce=5):
        y=f.Yard(self.h.db,self.h.c,uid,self.h.t)
        y.select(yard)
        for k,level in estate.BUILD[:build]:y.s["buildings"][k]=level
        y.s["produced"]=list(estate.PRODUCTS[:produce])
        y.write();self.h.db.commit()

    def listed(self,yard=2):
        self.qualify(1,yard)
        return self.go(1,"estate_list",yard=yard,amount=1150)["estate"]["offers"][0]["id"]

    def contract(self,key,price=1000):
        self.h.edit(2,coins=2400)
        return self.go(2,"estate_bid",listing=key,amount=price)["estate"]["contracts"][0]["id"]

    def test_eligibility_is_separate_50_percent_gates(self):
        self.qualify(1,2,build=4,produce=9)
        self.assertEqual(self.go(1,yard=2)["estate"]["qualification"]["build"],40)
        with self.assertRaises(e.FarmError):self.go(1,"estate_list",yard=2,amount=100)
        self.qualify(1,2,build=5,produce=4)
        with self.assertRaises(e.FarmError):self.go(1,"estate_list",yard=2,amount=100)
        self.qualify(1,2,build=5,produce=5)
        listed=self.go(1,"estate_list",yard=2,amount=100)
        self.assertTrue(listed["estate"]["frozen"])
        self.assertEqual(listed["estate"]["qualification"]["produce"],50)
        with self.assertRaises(e.FarmError):self.go(1,"plant",yard=2,crop="wheat")
        self.go(1,"plant",yard=1,crop="wheat")
        key=listed["estate"]["offers"][0]["id"]
        self.go(1,"estate_cancel",listing=key)
        self.go(1,"plant",yard=2,crop="wheat")

    def test_sale_is_atomic_shared_wallet_safe_and_deduplicated(self):
        key=self.listed(2)
        shown=self.go(2,"estate_view",listing=key)["estateView"]
        self.assertEqual(shown["price"],1150)
        self.assertNotIn("serial",shown)
        plot_id=self.go(1,yard=2)["animals"][0]["id"]
        c=self.contract(key)
        with self.assertRaises(e.FarmError):self.go(2,"estate_confirm",contract=c)
        self.go(1,"estate_accept",contract=c)
        self.assertEqual(self.go(1)["coins"],2000)
        self.assertEqual(self.go(2)["coins"],2400)
        self.h.edit(2,coins=999)
        with self.assertRaises(e.FarmError):self.go(2,"estate_confirm",contract=c)
        self.assertEqual(self.go(1)["yards"],2)
        self.assertEqual(self.go(2)["coins"],999)
        self.h.edit(2,coins=2400)
        bought=self.go(2,"estate_confirm",contract=c,op="estate-confirm-test")
        self.assertEqual(bought["coins"],1400)
        self.assertEqual(bought["yards"],2)
        self.assertEqual(bought["yardEpoch"],1)
        self.assertEqual(self.go(1)["coins"],3000)
        self.assertEqual(self.go(1)["yards"],1)
        self.assertEqual(self.go(2,yard=2)["me"]["serial"],self.h.n2)
        self.assertIn(plot_id,{x["id"] for x in self.go(2,yard=2)["animals"]})
        self.assertEqual(self.go(2,"estate_confirm",contract=c,op="estate-confirm-test")["coins"],1400)
        self.assertEqual(self.go(2)["estate"]["contracts"][0]["state"],"sold")
        with self.assertRaises(e.FarmError):self.go(1,"plant",crop="wheat",yardEpoch=0)
        self.assertEqual(self.go(1,yard=2,yardEpoch=0)["yard"],1)

    def test_primary_sale_preserves_seller_second_plot_and_all_ids(self):
        y2_before=self.go(1,yard=2)["animals"][0]["id"]
        y1_before=self.go(1,yard=1)["animals"][0]["id"]
        key=self.listed(1)
        c=self.contract(key)
        self.go(1,"estate_accept",contract=c)
        self.go(2,"estate_confirm",contract=c)
        self.assertEqual(self.go(1)["me"]["serial"],self.h.n1)
        self.assertEqual(self.go(1)["animals"][0]["id"],y2_before)
        self.assertEqual(self.go(2,yard=2)["animals"][0]["id"],y1_before)

    def test_negotiation_is_shared_quota_with_no_numeric_id_exposure(self):
        key=self.listed()
        sent=self.go(2,"estate_message",listing=key,text="هل السعر قابل للتفاوض؟")
        self.assertEqual(sent["mailLeft"],9)
        inbox=self.go(1)["mail"][0]
        self.assertNotIn("serial",inbox["sender"])
        self.assertTrue(inbox["negotiation"])
        with self.assertRaises(e.FarmError):self.go(3,"estate_reply",mail=inbox["id"],text="غير مسموح")
        self.go(1,"estate_reply",mail=inbox["id"],text="اقترح سعرك من العرض")
        self.assertEqual(self.go(2)["mail"][0]["text"],"اقترح سعرك من العرض")
        with self.assertRaises(e.FarmError):self.go(3,"estate_message",cid=-100123,listing=key,text="خارج القرية")
        self.h.t+=3
        for _ in range(9):
            self.go(2,"message",to=self.h.n1,text="متابعة")
            self.h.t+=3
        with self.assertRaisesRegex(e.FarmError,"١٠ رسائل"):
            self.go(2,"estate_message",listing=key,text="تتجاوز الحد")

    def test_only_real_collection_earns_production_progress(self):
        self.go(1,"buy",yard=2,item="egg",qty=2)
        self.assertEqual(self.go(1,yard=2)["estate"]["qualification"]["produce"],0)
        self.h.t+=200
        hen=next(a["id"] for a in self.go(1,yard=2)["animals"] if a["type"]=="hen")
        got=self.go(1,"collect",yard=2,id=hen)
        self.assertEqual(got["estate"]["qualification"]["produce"],10)
        self.assertEqual(self.go(1)["estate"]["qualification"]["produce"],0)
