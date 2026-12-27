"""Farm economy, privacy, storage, and transfer regression tests (no Telegram)."""
import os
import sqlite3
import tempfile
from types import SimpleNamespace as N
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
import arena_farm as f
import farm_economy as e

SAUDI=timezone(timedelta(hours=3))

def local_time(hour,minute=0,second=0,day=26):
    return int(datetime(2026,12,day,hour,minute,second,tzinfo=SAUDI).timestamp())


class FarmTests(unittest.TestCase):
    def setUp(self):
        self.file=tempfile.TemporaryDirectory();self.addCleanup(self.file.cleanup)
        self.path=os.path.join(self.file.name,"farm.sqlite")
        self.db=sqlite3.connect(self.path);self.addCleanup(lambda:self.db.close())
        f.install(self.db)
        self.t=180000;self.step=0
        self.c=-100777
        self.n1=self.go(1)["me"]["serial"]
        self.n2=self.go(2)["me"]["serial"]

    def go(self,uid,action="state",cid=None,**data):
        self.step+=1
        body={"op":"farm_test_id_"+str(self.step),"visible":True,**data}
        with patch.object(e,"now",return_value=self.t):
            out=f.dispatch(self.db,self.c if cid is None else cid,N(id=uid),f"لاعب {uid}",action,body)
        return out.get("farmState",out)

    def edit(self,uid,**values):
        y=f.Yard(self.db,self.c,uid,self.t);y.s.update(values);y.write();self.db.commit()

    def test_persistence_number_progress_and_isolated_group(self):
        self.assertEqual(self.n1,"0001");self.assertEqual(self.n2,"0002")
        s=self.go(1)
        self.assertEqual(s["coins"],500)
        self.assertEqual(sum(x["type"]=="sheep" for x in s["animals"]),3)
        self.assertEqual(len(s["animals"]),6)
        planted=self.go(1,"plant",crop="wheat")["plots"][0]
        self.t+=100
        self.db.close();self.db=sqlite3.connect(self.path)
        self.assertEqual(self.go(1)["me"]["serial"],self.n1)
        self.go(1,"harvest",id=planted["id"])
        self.assertEqual(self.go(1)["stock"]["wheat"],3)
        sold=self.go(1,"sell",item="wheat",qty=1)
        self.assertEqual(sold["coins"],508)
        self.assertEqual(self.go(1,cid=-100888)["coins"],500)
        self.assertEqual(self.go(1,cid=-100888)["me"]["serial"],self.n1)
        self.assertEqual(self.go(1)["coins"],508)

    def test_coin_leaderboard_read_only_scoped_and_excludes_owner_and_guests(self):
        for uid in range(3,15):self.go(uid)
        self.edit(1,coins=8100, peakCoins=50000)
        self.edit(2,coins=200)
        f.dispatch(self.db,self.c,N(id=98),"مالك البوت","state",{},is_bot_owner=True)
        self.go(99,cid=-100888)
        f.dispatch(self.db,self.c,N(id=97),"ضيف","state",{},guest=True)
        self.edit(97,coins=97000)
        snapshot={table:self.db.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall()
                  for table in ("farm_yards","farm_profiles","farm_log","farm_ops")}
        # A member can open the rankings before opening a farm. No wallet is created.
        board=f.dispatch(self.db,self.c,N(id=96),"قارئ","leaderboard",{},owner_id=98)["farmLeaderboard"]
        self.assertEqual(len(board),10)
        self.assertEqual(board[0],{"rank":1,"name":"لاعب 1","coins":8100})
        self.assertEqual([x["rank"] for x in board],list(range(1,11)))
        self.assertEqual([x["coins"] for x in board],[8100]+[500]*9)
        self.assertTrue(all(set(x)=={"rank","name","coins"} for x in board))
        for table,old in snapshot.items():
            self.assertEqual(self.db.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall(),old)
        with self.assertRaises(e.FarmError):
            f.dispatch(self.db,self.c,N(id=97),"ضيف","leaderboard",{},owner_id=98,guest=True)
        with self.assertRaises(e.FarmError):
            f.dispatch(self.db,98,N(id=98),"خاص","leaderboard",{},owner_id=98)
        with self.assertRaises(e.FarmError):
            f.dispatch(self.db,self.c,N(id=96),"قارئ","leaderboard",{})
        isolated=f.dispatch(self.db,-100888,N(id=96),"قارئ","leaderboard",{},owner_id=98)["farmLeaderboard"]
        self.assertEqual(isolated,[{"rank":1,"name":"لاعب 99","coins":500}])

    def test_transfer_confirmable_by_code_and_idempotent(self):
        self.assertEqual(self.go(1,"find",to="٠٠٠٢")["found"]["serial"],self.n2)
        for _ in range(2):self.go(1,"transfer",to=self.n2,amount=120,op="repeat-the-same-id")
        self.assertEqual(self.go(1)["coins"],380)
        self.assertEqual(self.go(2)["coins"],620)
        with self.assertRaises(e.FarmError):self.go(1,"transfer",to=self.n2,amount=999)
        with self.assertRaises(e.FarmError):self.go(1,"transfer",cid=-100888,to=self.n2,amount=10)
        self.assertEqual(self.go(2)["coins"],620)

    def test_market_escrow_has_only_one_buyer(self):
        self.go(1,"list",item="feed",qty=3,amount=42)
        listing=self.go(2)["listing"][0]["id"]
        self.assertEqual(self.go(1)["stock"]["feed"],5)
        self.go(2,"buy_offer",offer=listing)
        self.assertEqual(self.go(2)["stock"]["feed"],11)
        self.assertEqual(self.go(2)["coins"],458)
        self.assertEqual(self.go(1)["coins"],542)
        with self.assertRaises(e.FarmError):self.go(2,"buy_offer",offer=listing)
        self.go(1,"list",item="wood",qty=2,amount=20)
        self.go(1,"unlist",offer=self.go(1)["listing"][0]["id"])
        self.assertEqual(self.go(1)["stock"]["wood"],3)

    def test_read_only_visit_and_private_mail(self):
        neighbor=self.go(1)["neighbors"][0]
        self.assertEqual(set(neighbor),{"key","name"})
        snap=self.go(1,"visit",key=neighbor["key"])["visit"]
        self.assertEqual(set(snap),{"name","animals","plots","buildings"})
        with self.assertRaises(e.FarmError):self.go(1,"visit",cid=-100555,key=neighbor["key"])
        with self.assertRaises(e.FarmError):self.go(1,"message",to=neighbor["key"],text="لا")
        self.go(1,"message",to=self.n2,text="السلام عليكم")
        inbox=self.go(2)["mail"][0]
        self.assertEqual(inbox["text"],"السلام عليكم")
        self.assertNotIn("serial",inbox["sender"])
        self.assertFalse(self.go(3)["mail"])
        with self.assertRaises(e.FarmError):self.go(3,"mail_block",mail=inbox["id"])
        self.go(2,"mail_block",mail=inbox["id"])
        with self.assertRaises(e.FarmError):self.go(1,"message",to=self.n2,text="هذه محجوبة")

    def test_ten_messages_per_account_across_recipients_reset_at_saudi_midnight(self):
        self.go(3,cid=-100888)
        n3=self.go(3,cid=-100888)["me"]["serial"]
        midnight=f.day_start(self.t)+86400
        self.t=midnight-120
        for i in range(10):
            self.t+=3
            result=self.go(1,"message",cid=self.c if i%2 else -1007777,to=self.n2 if i%2 else n3,text="رسالة")
            self.assertEqual(result["mailLeft"],9-i)
        with self.assertRaisesRegex(e.FarmError,"١٠ رسائل"):
            self.go(1,"message",to=n3,text="تتجاوز الحد")
        third=self.go(3,cid=-100888)["mail"][0]
        self.assertEqual(third["text"],"رسالة")
        self.t=midnight
        self.assertEqual(self.go(1,"message",to=n3,text="يوم جديد")["mailLeft"],9)

    def test_second_farm_costs_fifty_thousand_once_and_keeps_identity_and_wallet(self):
        with self.assertRaises(e.FarmError):self.go(1,"buy_yard")
        with self.assertRaises(e.FarmError):self.go(1,yard=2)
        self.edit(1,coins=51_550)
        self.go(1,"plant",crop="tomato")
        first=self.go(1,"buy_yard",op="buy-second-plot")
        replay=self.go(1,"buy_yard",op="buy-second-plot")
        self.assertEqual(replay["coins"],1_550)
        self.assertEqual(first["yardPrice"],50_000)
        self.assertEqual(first["yards"],2)
        self.assertEqual(first["progress"]["peak"],51_550)
        self.assertEqual(first["progress"]["stages"][first["progress"]["index"]]["target"],50_000)
        with self.assertRaises(e.FarmError):self.go(1,"buy_yard")
        second=self.go(1,yard=2)
        self.assertEqual(second["me"],first["me"])
        self.assertEqual(second["coins"],first["coins"])
        self.assertFalse(second["plots"])
        self.assertNotEqual(first["animals"][0]["id"],second["animals"][0]["id"])
        self.go(1,"plant",yard=2,crop="wheat")
        self.go(1,"buy",yard=2,item="feed",qty=1)
        primary=self.go(1)
        self.assertEqual(primary["coins"],1_540)
        self.assertEqual(primary["plots"][0]["item"],"tomato")
        self.assertEqual(primary["stock"]["feed"],8)
        self.assertEqual(self.go(1,yard=2)["stock"]["feed"],9)
        self.db.close();self.db=sqlite3.connect(self.path)
        self.t+=100
        after=self.go(1,yard=2)
        self.assertEqual(after["plots"][0]["item"],"wheat")
        self.go(1,"harvest",yard=2,id=after["plots"][0]["id"])
        self.assertFalse(self.go(1)["stock"].get("wheat"))
        self.assertEqual(self.go(1,yard=2)["stock"]["wheat"],3)
        self.assertEqual(self.go(1)["progress"]["peak"],51_550)
        self.assertEqual(self.db.execute("SELECT count(*) FROM farm_profiles WHERE uid=1").fetchone()[0],1)
        self.assertEqual(self.db.execute("SELECT count(*) FROM farm_yards WHERE uid=1").fetchone()[0],1)

    def test_wallet_receipt_advances_milestone_and_spending_never_resets_it(self):
        self.edit(1,coins=1450)
        self.go(2,"transfer",to=self.n1,amount=100)
        self.assertEqual(self.go(1)["progress"]["peak"],1550)
        self.go(1,"buy",item="feed",qty=10)
        p=self.go(1)["progress"]
        self.assertEqual(p["peak"],1550)
        self.assertEqual(p["stages"][p["index"]]["target"],1500)

    def test_pledged_livestock_in_second_yard_is_resolved_without_touching_first(self):
        self.edit(2,coins=50_500)
        self.go(2,"buy_yard")
        due=self.t+86400
        loan=self.go(1,"loan_offer",to=self.n2,amount=100,due=due)["debts"][0]["id"]
        sheep=next(a["id"] for a in self.go(2,yard=2)["animals"] if a["type"]=="sheep")
        self.go(2,"loan_accept",yard=2,loan=loan,assets=[sheep])
        self.go(1,"build",building="barn")
        self.t=due+1
        self.go(1,"loan_asset",loan=loan)
        self.assertIn(sheep,{a["id"] for a in self.go(1)["animals"]})
        self.assertNotIn(sheep,{a["id"] for a in self.go(2,yard=2)["animals"]})
        self.assertEqual(len(self.go(2)["animals"]),6)

    def test_materials_from_mill_and_harvest_survive_closing(self):
        self.go(1,"build",building="house")
        self.t+=200
        self.assertEqual(self.go(1)["buildings"]["house"],2)
        self.go(1,"build",building="mill")
        self.t+=200
        self.go(1,"plant",crop="wheat")
        self.t+=100
        plot=self.go(1)["plots"][0]["id"]
        self.go(1,"harvest",id=plot)
        self.go(1,"craft",recipe="flour")
        self.t+=1000
        res=self.go(1,"craft_take",building="mill")
        self.assertEqual(res["stock"]["flour"],2)
        self.assertEqual(res["coins"],360-300)

    def test_loan_consent_extend_and_no_double_collection(self):
        debt=self.go(1,"loan_offer",to=self.n2,amount=100,due=self.t+86400)["debts"][0]["id"]
        self.assertEqual(self.go(1)["coins"],500)
        cow=next(a["id"] for a in self.go(2)["animals"] if a["type"]=="cow")
        self.go(2,"loan_accept",loan=debt,assets=[cow])
        self.assertEqual(self.go(2)["coins"],600)
        self.assertEqual(self.go(1)["coins"],400)
        with self.assertRaises(e.FarmError):self.go(2,"sell_animal",id=cow)
        with self.assertRaises(e.FarmError):self.go(1,"loan_collect",loan=debt)
        extension=self.t+2*86400
        self.go(1,"loan_extend",due=extension,loan=debt)
        self.go(2,"loan_extend_ok",loan=debt)
        self.assertEqual(self.go(1)["debts"][0]["due"],extension)
        self.t=extension+5
        self.go(2,"loan_pay",loan=debt,amount=33)
        self.go(1,"loan_collect",loan=debt)
        self.assertEqual(self.go(1)["coins"],500)
        self.assertEqual(self.go(2)["coins"],500)
        self.assertEqual(self.go(2)["debts"][0]["state"],"paid")
        with self.assertRaises(e.FarmError):self.go(1,"loan_collect",loan=debt)

    def test_debt_collateral_only_and_excess_refunded(self):
        loan=self.go(1,"loan_offer",to=self.n2,amount=100,due=self.t+86400)["debts"][0]["id"]
        sheep=next(a["id"] for a in self.go(2)["animals"] if a["type"]=="sheep")
        self.go(2,"loan_accept",loan=loan,assets=[sheep])
        self.go(1,"build",building="barn")
        self.t+=86400+1
        self.go(1,"loan_asset",loan=loan)
        self.assertEqual(self.go(1)["coins"],245)
        self.assertEqual(self.go(2)["coins"],605)
        self.assertEqual(self.go(2)["debts"][0]["state"],"secured")
        self.assertIn(sheep,{a["id"] for a in self.go(1)["animals"]})
        self.assertNotIn(sheep,{a["id"] for a in self.go(2)["animals"]})

    def test_saudi_night_spans_midnight_and_day_lasts_twenty_hours(self):
        before=self.go(1)
        dusk=e.world_clock(local_time(20,58))
        self.assertEqual(dusk[:2],("dusk",120))
        self.assertEqual(e.world_clock(local_time(20,57,59))[:2],("day",121))
        start=local_time(21)
        night=e.world_clock(start)
        self.assertEqual(night[:2],("night",4*3600))
        midnight=local_time(0,day=27)
        self.assertEqual(e.world_clock(midnight),("night",3600,night[2]))
        self.assertEqual(e.world_clock(midnight+3599),("night",1,night[2]))
        self.assertEqual(e.world_clock(midnight+3600)[:2],("day",20*3600))
        self.t=midnight
        view=self.go(1)
        self.assertEqual(view["worldEnds"],midnight+3600)
        self.assertEqual(view["untilDay"],3600)
        self.assertEqual(view["worldCycle"],night[2])
        self.assertEqual(view["coins"],before["coins"])
        with self.assertRaises(e.FarmError):self.go(1,"release")
        self.t+=3600
        self.assertTrue(all(not a["inside"] for a in self.go(1,"release")["animals"]))

    def test_wolf_warns_once_and_cannot_attack_twice_around_midnight(self):
        self.t=local_time(20,59,32)
        self.go(1,"release",tab="farm_clock_night")
        self.assertTrue(self.go(1,tab="farm_clock_night")["nightAlert"])
        self.t+=26
        self.go(1,tab="farm_clock_night")
        self.t+=4
        attacked=self.go(1,tab="farm_clock_night")
        self.assertEqual(len(attacked["animals"]),5)
        self.t=local_time(0,20,day=27)
        again=self.go(1,tab="farm_clock_night")
        self.assertEqual(again["worldCycle"],attacked["worldCycle"])
        self.assertEqual(len(again["animals"]),5)

    def test_herd_at_night_then_close_returns_clear_idempotent_state(self):
        self.go(1,"release",tab="browser-herd-test")
        self.assertFalse(self.go(1)["door"])
        self.assertTrue(all(not x["inside"] for x in self.go(1)["animals"]))
        self.t=local_time(21,1)
        sheltered=self.go(1,"herd",tab="browser-herd-test")
        self.assertTrue(all(x["inside"] for x in sheltered["animals"]))
        before=sheltered["work"]
        already=self.go(1,"herd",tab="browser-herd-test")
        self.assertEqual(already["work"],before)
        self.assertTrue(self.go(1,"door",closed=True)["door"])
        self.assertTrue(self.go(1,"door",closed=True)["door"])
        with self.assertRaises(e.FarmError):self.go(1,"release")
        self.assertTrue(self.go(1)["door"])

    def test_online_dusk_warning_loses_at_most_one_and_closing_protects(self):
        self.go(1,"release",tab="browser-tab-first")
        self.go(2,"release",tab="browser-tab-second")
        self.t=local_time(20,58,10)
        self.assertTrue(self.go(1,tab="browser-tab-first")["nightAlert"])
        self.assertTrue(self.go(2,tab="browser-tab-second")["nightAlert"])
        self.go(2,"away",tab="browser-tab-second",visible=False)
        self.t+=100
        self.go(1,tab="browser-tab-first")
        self.t+=11
        self.go(1,tab="browser-tab-first")
        # A new continuous dusk period for player one; player two remains protected.
        self.t=local_time(20,59,42,day=27)
        self.go(1,tab="browser-tab-first")
        self.t+=15
        self.go(1,tab="browser-tab-first")
        self.t+=13
        alarm=self.go(1,tab="browser-tab-first")
        self.assertEqual(len(alarm["animals"]),5)
        self.assertIn("الذئب",alarm["notice"])
        self.assertEqual(len(self.go(1,tab="browser-tab-first")["animals"]),5)
        self.assertEqual(len(self.go(2,tab="new-browser-tab-two")["animals"]),6)

    def test_active_market_listing_cannot_be_bought_by_guest_scope(self):
        self.go(1,"list",item="feed",qty=2,amount=33)
        listing=self.go(2)["listing"][0]["id"]
        with self.assertRaises(e.FarmError):self.go(2,"buy_offer",cid=-1000,offer=listing)
        self.assertEqual(len(self.go(1)["listing"]),1)
