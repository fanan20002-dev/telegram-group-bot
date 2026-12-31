import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

import arcade_live as live
import arcade_lobby as lounge
import arcade_usage as usage


class UsageTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)/"games.sqlite"
        db=self.db=sqlite3.connect(self.path)
        self.addCleanup(db.close)
        lounge.install(db)
        db.executescript("""
        CREATE TABLE tg_arcade_v2_score_events(chat_id,game,user_id);
        INSERT INTO tg_arcade_v2_score_events VALUES (-1,'pool',17),(-1,'pool',17),(-9,'pool',44);
        INSERT INTO tg_arcade_memory_best VALUES (-1,7,6);
        INSERT INTO farm_yards VALUES (-1,20,'{}',1),(-2,20,'{}',1);
        CREATE TABLE tg_million_games(chat_id,session,round);
        INSERT INTO tg_million_games VALUES (-1,'played',1),(-1,'lobby',0);
        CREATE TABLE tg_million_players(chat_id,session,user_id);
        INSERT INTO tg_million_players VALUES (-1,'played',3),(-1,'lobby',4),(-1,'played',-1);
        """)
        usage.install(db)

    def test_seed_existing_confirmed_participation_and_rerun(self):
        self.assertEqual(usage.totals(self.db,-1),{
            "farm":1,"xo":0,"million":1,"pool":1,"carrom":0,"ludo":0,"memory":1,"color_control":0,"question_bank":0,"seal":0,"hazzer":0})
        usage.install(self.db)
        self.assertEqual(usage.total(self.db,-1,"pool"),1)
        self.assertEqual(usage.total(self.db,-9,"pool"),1)

    def test_never_count_lobbies_computers_or_duplicate_players(self):
        for kind,phase,players,extra in (
            ("xo","board",(22,23),{"a":22,"b":23,"consented":True}),
            ("pool","ready",(22,0),{}),
            ("million","reading",(22,-1),{"round":1}),
            ("color_control","playing",(22,23,25),{}),
        ):
            room=dict(cid=-2,kind=kind,phase="lobby",players=players)
            view={"phase":"lobby"}
            usage.add_room(self.db,room,view)
            self.assertEqual(view["playerCount"],0)
            room.update(phase=phase,**extra)
            view={"phase":phase}
            usage.add_room(self.db,room,view)
            count=len({x for x in players if x>0})
            self.assertEqual(view["playerCount"],count)
            # The same humans play again in a different round.
            room.pop("usage_counted",None)
            usage.add_room(self.db,room,view)
            self.assertEqual(view["playerCount"],count)
            self.assertEqual(usage.total(self.db,-3,kind),0)
        with sqlite3.connect(self.path) as reopened:
            self.assertEqual(usage.total(reopened,-2,"color_control"),3)

    def test_retired_game_history_retained_but_not_listed(self):
        self.db.execute("INSERT INTO tg_arcade_game_users VALUES (-1,'hockey',123)")
        self.db.commit()
        usage.install(self.db)
        self.assertNotIn("hockey",usage.totals(self.db,-1))
        self.assertEqual(usage.unique_total(self.db),6)

    def test_unique_growth_across_groups_games_and_restarts(self):
        # Same historical farmer exists in two different groups, and one scored in another.
        self.assertEqual(usage.unique_total(self.db),5)
        usage.record(self.db,-1,"pool",(17,22,0,-1,True))
        usage.record(self.db,-2,"color_control",(22,23))
        usage.record(self.db,22,"xo",(22,))
        self.assertEqual(usage.unique_total(self.db),7)
        self.db.execute("INSERT INTO farm_yards VALUES (-2,23,'{}',1)")
        self.db.execute("INSERT INTO farm_yards VALUES (-2,24,'{}',1)")
        self.db.execute("INSERT INTO tg_arcade_v2_score_events VALUES (-2,'chess',25)")
        self.db.commit()
        self.assertEqual(usage.unique_total(self.db),9)
        usage.install(self.db)
        with sqlite3.connect(self.path) as reopened:
            self.assertEqual(usage.unique_total(reopened),9)

    async def test_authorized_count_wrappers_for_room_memory_farm(self):
        cid=-1001234; uid=29; token="offline-test"
        key=lounge.link_key(cid,token)
        author=NS(id=uid,is_bot=False)
        bot=NS(username="count_test_bot",get_chat_member=AsyncMock(return_value=NS(user=author,status="member")))
        service=NS(lounge=lounge,db=lambda:self.db,enabled=lambda c:c==cid,uidname=lambda u:"مزارع",
                   CORE={"is_owner":lambda _:False},live=NS(muted=lambda *a:False,valid_page=live.valid_page))
        self.addCleanup(lounge.GAMES.clear)
        self.addCleanup(lounge.FARM_MEMBERS.clear)
        with patch.object(live,"A",service), patch.object(live,"BOT",bot):
            async def call(act,**kwargs):
                return await live.dispatch_with_counts(uid,{"action":act,"group":key,"page":"a"*32,**kwargs},token,True)
            first=await call("state")
            self.assertEqual(first["playerCounts"]["memory"],0)
            self.assertEqual(first["uniqueGameUsers"],5)
            self.assertEqual(first["playerCounts"]["farm"],0)
            self.assertTrue(first["farmShare"].startswith("https://t.me/count_test_bot?start=lounge_f_"))
            self.assertEqual(self.db.execute("SELECT count(*) FROM farm_yards").fetchone()[0],2)
            for _ in range(2):
                started=await call("memory_start",user_id=5000)
                self.assertEqual(started["memory"]["playerCount"],1)
            f=await call("farm_state")
            self.assertEqual(f["farmState"]["playerCount"],1)
            refreshed=await call("state",page="b"*32)
            self.assertEqual(refreshed["playerCounts"]["farm"],1)
            self.assertEqual(refreshed["uniqueGameUsers"],6)
            with self.assertRaises(live.Denied):
                await call("state",group=lounge.link_key(-100999,token))
            self.assertEqual(self.db.execute("SELECT user_id FROM tg_arcade_game_users WHERE chat_id=?",(cid,)).fetchall(),[(uid,)])
            room=dict(cid=cid,kind="pool",phase="ready",players={22:"مضيف",23:"ضيف"})
            with patch.object(live,"ROOMS",{"verified":room}),patch.object(live,"dispatch",AsyncMock(return_value={"phase":"ready"})):
                view=await live.dispatch_with_counts(uid,{"room":"verified"},token,False)
                self.assertEqual(view["playerCount"],2)
                self.assertEqual(set(view),{"phase","playerCount"})
