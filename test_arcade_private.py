import sqlite3
import time
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch

import arcade_live as live
import arcade_lobby as lounge
import arcade_million as million
import arcade_private as private
import arena_carrom as carrom
import arena_pool as pool
import member_services

PAGE="a"*32
UID=9876


class Practice(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.bot=NS(username="examplebot",get_chat_member=AsyncMock(side_effect=AssertionError("not a group")),send_message=AsyncMock(side_effect=AssertionError("no message")),edit_message_text=AsyncMock())
        self.record=Mock()
        self.core={"is_owner":lambda uid:False,"game_record":self.record,"now":lambda:datetime.now(timezone.utc).isoformat()}
        self.A=NS(db=lambda:self.db,enabled=lambda cid:cid>0,CORE=self.core,
            uidname=lambda u:u.full_name,live=live,lounge=lounge,pool=pool,carrom=carrom,million=million,group=NS(SESSIONS={}))
        for obj,attr,value in ((private,"LAST",{}),(lounge,"GAMES",{}),(pool,"SESSIONS",{}),(carrom,"SESSIONS",{}),
                               (live.color,"ACTIVE",{}),(live.bank,"ACTIVE",{}),(live,"ROOMS",{}),(live,"A",self.A),(live,"BOT",self.bot),
                               (million,"SESSIONS",{}),(million,"TIMERS",{}),(million,"A",self.A),(million,"CORE",self.core)):
            p=patch.object(obj,attr,value);p.start();self.addCleanup(p.stop)
        for obj,attr in ((live.bank.bank_narrator,"warm"),(million.million_result_voice,"warm")):
            p=patch.object(obj,attr);p.start();self.addCleanup(p.stop)
        lounge.install(self.db)
        million.install(self.A,{**self.core,"db":self.db,"GAME_LABELS":{}})
        self.db.execute("CREATE TABLE tg_arcade_v2_score_events(chat_id,game,user_id)")
        live.arcade_usage.install(self.db)
        self.addAsyncCleanup(self.stop_rooms)

    async def stop_rooms(self):
        for cid in list(pool.SESSIONS):pool.drop(self.A,cid)
        for cid in list(carrom.SESSIONS):carrom.drop(self.A,cid)
        for cid in list(million.SESSIONS):million.drop(cid)
        live.bank.drop(UID)
        live.color.drop(self.A,UID)

    async def lounge(self, action, uid=UID, **body):
        return await live.dispatch_with_counts(uid,{"group":"private","action":action,"page":PAGE,**body},"demo",True)

    async def act(self, key, action="state", uid=UID, **body):
        return await live.dispatch_with_counts(uid,{"room":key,"action":action,"page":PAGE,**body},"demo",False)

    async def test_personal_hub_same_styles_and_public_group_rows(self):
        rows=member_services.public_rows(True,"examplebot")
        self.assertEqual([x[0].text for x in rows],["التطبيقات التفاعلية","الألعاب التفاعلية"])
        self.assertTrue(rows[1][0].web_app.url.endswith("/lounge/?mode=solo"))
        self.assertEqual(len(member_services.public_rows(False,"examplebot")),1)

    async def test_solo_memory_and_farm_have_no_groups_or_invites(self):
        self.assertIsNone((await self.lounge("state"))["memory"])
        self.assertTrue((await self.lounge("memory_start"))["memory"]["round"])
        self.assertIsNone((await self.lounge("state",uid=UID+1))["memory"])
        self.assertTrue((await self.lounge("farm_open"))["farm"])
        farm=(await self.lounge("farm_state"))["farmState"]
        self.assertTrue(farm["privateSolo"])
        self.assertGreaterEqual(farm["coins"],0)
        self.assertNotIn("shareUrl",farm)
        for action in ("join_code","farm_transfer","farm_message","farm_buy_offer","farm_visit","xo"):
            with self.assertRaises(live.Denied):await self.lounge(action)
        self.bot.get_chat_member.assert_not_awaited()

    async def test_one_public_count_across_private_games_and_users(self):
        self.assertEqual((await self.lounge("state"))["uniqueGameUsers"],0)
        self.assertEqual((await self.lounge("memory_start"))["uniqueGameUsers"],1)
        self.assertEqual((await self.lounge("xo_practice"))["uniqueGameUsers"],1)
        self.assertEqual((await self.lounge("state",uid=UID+1))["uniqueGameUsers"],1)
        self.assertEqual((await self.lounge("xo_practice",uid=UID+1))["uniqueGameUsers"],2)
        self.assertEqual((await self.lounge("state"))["uniqueGameUsers"],2)
        self.bot.get_chat_member.assert_not_awaited()

    async def test_pool_computer_and_no_group_or_third_person(self):
        key=(await self.lounge("pool"))["arena"]
        s=pool.SESSIONS[UID]
        info=await self.act(key)
        self.assertTrue(info["privateSolo"])
        self.assertFalse(live.invite_open(s))
        self.assertIsNone(s["invite_code"])
        for action in ("human","join","invite","chat","share"):
            with self.assertRaises(live.Denied):await self.act(key,action,rev=s["rev"])
        with self.assertRaises(live.Denied):await self.act(key,uid=UID+1)
        info=await self.act(key,"computer",rev=s["rev"])
        self.assertEqual(info["mode"],"computer")
        self.assertEqual(set(s["players"]),{UID,pool.CPU})
        await pool.finish(self.A,s,UID,"فزت")
        self.record.assert_not_called()
        nxt=(await self.act(key,"replay"))["state"]
        self.assertTrue(nxt["privateSolo"])
        self.bot.send_message.assert_not_awaited()

    async def test_carrom_computer_without_watching_or_voice(self):
        s=carrom.SESSIONS.get(UID)
        self.assertIsNone(s)
        key=(await self.lounge("carrom"))["arena"]
        s=carrom.SESSIONS[UID]
        for action in ("human","doubles","invite","voice_invite","set_entry","join"):
            with self.assertRaises(live.Denied):await self.act(key,action,rev=s["rev"])
        info=await self.act(key,"computer",rev=s["rev"])
        self.assertEqual(info["mode"],"computer")
        self.assertNotIn("shareUrl",info)
        self.assertIsNone(carrom.watch_room(s["watchKey"]))
        await carrom.finish(self.A,s,0,"انتهت")
        self.assertTrue((await self.act(key,"replay"))["state"]["privateSolo"])
        self.bot.send_message.assert_not_awaited()

    async def test_color_private_cannot_request_two_players(self):
        for size in (2,3,True):
            with self.assertRaises(live.Denied):await self.lounge("color_control",size=size)
        key=(await self.lounge("color_control",size=1))["arena"]
        info=await self.act(key)
        self.assertTrue(info["solo"])
        with self.assertRaises(live.Denied):await self.act(key,"share")
        with self.assertRaises(live.Denied):await self.act(key,uid=UID+1)

    async def test_million_computer_wait_and_membership(self):
        key=(await self.lounge("million"))["arena"]
        info=await self.act(key)
        self.assertGreater(info["left"],30)
        info=await self.act(key,"join",stamp=info["stamp"])
        self.assertTrue(info["canChooseComputer"])
        with self.assertRaises(live.Denied):await self.act(key,"human",stamp=info["stamp"])
        with patch.object(million,"show",AsyncMock()) as shown:
            info=await self.act(key,"computer",stamp=info["stamp"])
            shown.assert_awaited_once()
        self.assertEqual(info["mode"],"computer")
        self.assertEqual(set(million.SESSIONS[UID]["players"]),{UID,million.COMPUTER_ID})
        self.bot.send_message.assert_not_awaited()

    async def test_bank_chat_and_group_start_disabled(self):
        key=(await self.lounge("question_bank"))["arena"]
        info=await self.act(key)
        self.assertTrue(info["privateSolo"])
        self.assertIsNone(info["share"])
        self.assertFalse(info["chatLive"])
        for action in ("bank_start","bank_chat","bank_chat_toggle","join"):
            with self.assertRaises(live.Denied):await self.act(key,action)
        with patch.object(live.bank.bank_narrator,"ready",return_value=True),patch.object(live.bank,"question",AsyncMock()) as q:
            await self.act(key,"bank_start_computer")
            q.assert_awaited_once()
        self.assertEqual(set(live.bank.ACTIVE[UID]["players"]),{UID,live.bank.COMPUTER_ID})

if __name__=="__main__":unittest.main()
