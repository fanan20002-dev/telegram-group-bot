import asyncio
import sqlite3
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch

import arcade_lobby as lounge
import arcade_v3 as arcade
import arcade_live as live
import arcade_group as group
import student_web


class SQLiteProxy:
    """Match the bot's thread-local database API (normal method forwarding only)."""
    def __init__(self, connection):
        self.connection = connection

    def __getattr__(self, name):
        return getattr(self.connection, name)


class LoungeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.addCleanup(lounge.GAMES.clear)
        self.addCleanup(lounge.FARM_MEMBERS.clear)
        lounge.install(self.db)
        self.token = "telegram-test-token"
        self.cid = -1001234
        self.group = lounge.link_key(self.cid, self.token)
        self.enabled = True
        self.user = NS(id=27, is_bot=False)
        self.chat = NS(id=self.cid, type="supergroup")
        self.bot = NS(username="test_bot", get_chat_member=AsyncMock(return_value=NS(user=self.user,status="member")),
                      get_chat=AsyncMock(return_value=self.chat))
        self.allow = AsyncMock(return_value=True)
        self.xo = AsyncMock()
        self.million = AsyncMock()
        self.A = NS(enabled=lambda cid: cid == self.cid and self.enabled, db=lambda: self.db,
                    CORE={"is_owner":lambda uid:False}, valid=self.allow, uidname=lambda u:"مزارع", multi_start=self.xo, MATCHES={}, live=NS(muted=lambda *a:False,valid_page=live.valid_page,new_from_lounge=AsyncMock(),lookup_code=Mock(return_value=None),claim_code=Mock(return_value=False)),
                    million=NS(SESSIONS={}, start=self.million))

    async def act(self, action="state", **body):
        return await lounge.dispatch(self.A, self.bot, self.user.id,
                                     {"group":self.group, "action":action,"page":"a"*32,**body},self.token,live.Denied)

    async def test_only_members_of_enabled_group(self):
        self.assertEqual(await self.act(), {"memory":None})
        with self.assertRaises(live.Denied):
            await self.act(group=lounge.link_key(-1007777,self.token))
        self.bot.get_chat_member.return_value.status = "left"
        with self.assertRaises(live.Denied):
            await self.act("memory_start")
        self.bot.get_chat_member.return_value.status = "member"
        self.enabled = False
        for action in ("state","memory_start","xo","million"):
            with self.assertRaises(live.Denied):
                await self.act(action)
        self.xo.assert_not_awaited()
        self.million.assert_not_awaited()

    async def test_launch_revalidates_and_does_not_start_a_game(self):
        send = AsyncMock()
        up = NS(effective_user=self.user,effective_message=NS(reply_text=send))
        ctx = NS(bot=self.bot)
        await lounge.launch(self.A,up,ctx,self.group,self.token,"https://example.com")
        markup=send.await_args.kwargs["reply_markup"]
        self.assertEqual(markup.inline_keyboard[0][0].text,"▶️ افتح الألعاب")
        self.assertEqual(markup.inline_keyboard[0][0].web_app.url,
                         "https://example.com/lounge/?group="+self.group)
        self.xo.assert_not_awaited()
        self.enabled = False
        await lounge.launch(self.A,up,ctx,self.group,self.token,"https://example.com")
        self.assertNotIn("reply_markup",send.await_args.kwargs)

    async def test_shared_farm_opens_repeatable_personal_yard_for_an_outside_verified_user(self):
        original=(await self.act("farm_state"))["farmState"]
        link=original["shareUrl"]
        shared="f_"+lounge.link_key(self.cid,self.token,"farm-share")
        self.assertEqual(link,"https://t.me/test_bot?start=lounge_"+shared)
        with patch.dict("os.environ",{"FARM_MINI_APP_SHORT_NAME":"myfarm"}):
            self.assertEqual(lounge.farm_url(self.bot,self.cid,self.token),
                             "https://t.me/test_bot/myfarm?startapp="+shared)
        send=AsyncMock()
        receiver=NS(id=83,is_bot=False)
        up=NS(effective_user=receiver,effective_message=NS(reply_text=send))
        ctx=NS(bot=self.bot)
        self.bot.get_chat_member.return_value=NS(user=receiver,status="left")
        await lounge.launch(self.A,up,ctx,shared,self.token,"https://example.com")
        entry=send.await_args.kwargs["reply_markup"].inline_keyboard[0][0]
        self.assertEqual(entry.web_app.url,"https://example.com/farm/?group="+shared)
        async def play(action="farm_state",group_key=shared,**fields):
            data=await lounge.dispatch(self.A,self.bot,83,
                {"group":group_key,"action":action,"uid":self.user.id,
                 "to":original["me"]["serial"],**fields},self.token,live.Denied)
            return data.get("farmState",data)
        mine=await play()
        self.assertNotEqual(mine["me"]["serial"],original["me"]["serial"])
        self.assertTrue(mine["guest"])
        neighbor=mine["neighbors"][0]
        self.assertEqual(set(neighbor),{"key","name"})
        self.assertEqual(mine["mail"],[])
        self.assertEqual(mine["listing"],[])
        for forbidden in ("farm_transfer","farm_contribute","farm_buy_offer","xo","state"):
            with self.assertRaises(live.Denied):await play(forbidden)
        for bad in (self.group,"f_"+self.group,shared+"z"):
            with self.assertRaises(live.Denied):await play(group_key=bad)
        planted=await play("farm_plant",crop="wheat",op="guest-plant-test")
        self.assertEqual(len(planted["plots"]),1)
        self.assertEqual((await play())["me"],mine["me"])
        self.assertEqual((await play())["shareUrl"],link)
        self.assertEqual(self.db.execute("SELECT count(*) FROM farm_yards").fetchone()[0],2)
        # A member cannot read or contact a private guest as a neighbor.
        regular=(await self.act("farm_state"))["farmState"]
        self.assertEqual(set(regular["neighbors"][0]),{"key","name"})
        with self.assertRaises(live.Denied):await self.act("farm_visit",to=mine["me"]["serial"])
        snapshot=(await play("farm_visit",key=neighbor["key"]))["visit"]
        self.assertNotIn("serial",snapshot)
        sent=await play("farm_message",text="مرحباً",op="guest-mail-test")
        self.assertEqual(sent["mailLeft"],9)
        self.assertEqual((await self.act("farm_state"))["farmState"]["mail"][0]["text"],"مرحباً")
        self.bot.get_chat_member.return_value.status="kicked"
        with self.assertRaises(live.Denied):await play()
        await lounge.launch(self.A,up,ctx,shared,self.token,"https://example.com")
        self.assertNotIn("reply_markup",send.await_args.kwargs)
        # If they later join, the same farm and number are reused.
        self.bot.get_chat_member.return_value.status="member"
        joined=await play(group_key=self.group)
        self.assertFalse(joined["guest"])
        self.assertEqual(joined["me"],mine["me"])
        self.assertEqual(joined["plots"],planted["plots"])
        self.assertEqual(self.db.execute("SELECT count(*) FROM farm_yards").fetchone()[0],2)

    async def test_state_does_not_post_and_explicit_buttons_reuse_game_handlers(self):
        await self.act("state")
        self.xo.assert_not_awaited()
        self.million.assert_not_awaited()
        async def start(up,ctx,kind):
            self.assertEqual((up.effective_chat.id,up.effective_user.id,kind),(self.cid,27,"xo"))
            self.A.MATCHES[self.cid] = {"a":27,"id":"xo-room"}
        self.xo.side_effect=start
        self.assertEqual(await self.act("xo"), {"arena":"xo-room"})
        self.A.million.SESSIONS[self.cid] = {"starter":27,"id":"million-room"}
        self.assertEqual(await self.act("million"), {"arena":"million-room"})

    async def test_memory_never_resumes_across_pages_and_stale_close_is_ignored(self):
        first=(await self.act("memory_start"))["memory"]
        self.assertIsNone((await self.act("state",page="b"*32))["memory"])
        second=(await self.act("memory_start",page="b"*32))["memory"]
        self.assertNotEqual(first["round"],second["round"])
        await self.act("memory_close",round=first["round"])
        self.assertEqual((await self.act("state",page="b"*32))["memory"]["round"],second["round"])
        await self.act("memory_close",page="b"*32,round=second["round"])
        self.assertIsNone((await self.act("state",page="b"*32))["memory"])

    async def test_code_opens_only_an_invite_in_the_verified_group(self):
        self.A.live.lookup_code.return_value={"kind":"pool","id":"table"}
        self.A.live.claim_code.return_value=True
        result=await self.act("join_code",code="2345ABCD")
        self.A.live.lookup_code.assert_called_once_with("2345ABCD",self.cid)
        self.assertEqual(result,{"arena":"table","game":"pool","joinedByCode":True})
        self.A.live.claim_code.return_value=False
        with self.assertRaises(live.Denied):await self.act("join_code",code="2345ABCD")

    async def test_farm_reuses_verified_group_gate_and_persists_when_disabled(self):
        self.A.db = lambda: SQLiteProxy(self.db)
        self.assertEqual(await self.act("farm_open"),{"farm":True})
        farm=(await self.act("farm_state"))["farmState"]
        self.assertEqual(farm["coins"],500)
        self.assertEqual(farm["me"]["serial"],"0001")
        self.enabled=False
        with self.assertRaises(live.Denied):await self.act("farm_state")
        lounge.drop(self.cid)
        self.enabled=True
        self.assertEqual((await self.act("farm_state"))["farmState"]["me"],farm["me"])
        lounge.FARM_MEMBERS.clear()
        self.bot.get_chat_member.return_value.status="left"
        with self.assertRaises(live.Denied):await self.act("farm_state")

    async def test_owner_start_is_verified_and_old_wallet_is_credited_only_once(self):
        regular=(await self.act("farm_state", is_bot_owner=True))["farmState"]
        self.assertEqual(regular["coins"],500)
        await self.act("farm_buy",item="feed",qty=2,op="owner-test-buy")
        self.A.CORE["is_owner"]=lambda uid:uid==self.user.id
        for _ in range(2):
            owner=(await self.act("farm_state"))["farmState"]
            self.assertEqual(owner["coins"],49_980)
            self.assertEqual(owner["me"],regular["me"])
            self.assertEqual(owner["stock"]["feed"],regular["stock"]["feed"]+2)
        ledger=self.db.execute("SELECT amount FROM farm_log WHERE reason LIKE 'استكمال%'").fetchall()
        self.assertEqual(ledger,[(49_500,)])
        self.A.CORE["is_owner"]=lambda uid:False
        self.assertEqual((await self.act("farm_state"))["farmState"]["coins"],49_980)

    async def test_primary_owner_new_farm_gets_exactly_fifty_thousand(self):
        self.A.CORE["is_owner"]=lambda uid:uid==self.user.id
        for _ in range(2):
            self.assertEqual((await self.act("farm_state"))["farmState"]["coins"],50_000)
        self.assertEqual(self.db.execute("SELECT amount FROM farm_log").fetchall(),[(50_000,)])

    async def test_failed_farm_action_rolls_back_only_its_own_changes(self):
        self.A.db = lambda: SQLiteProxy(self.db)
        self.db.execute("CREATE TABLE unrelated (saved INTEGER)")
        self.db.execute("INSERT INTO unrelated VALUES (1)")
        with self.assertRaises(live.Denied):
            await self.act("farm_plant", crop="wheat", op="invalid")
        self.assertTrue(self.db.in_transaction)
        self.assertEqual(self.db.execute("SELECT saved FROM unrelated").fetchall(), [(1,)])
        self.assertEqual(self.db.execute("SELECT count(*) FROM farm_yards").fetchone()[0], 0)
        self.db.rollback()
        self.assertEqual(self.db.execute("SELECT saved FROM unrelated").fetchall(), [])

    async def test_central_stop_during_membership_await(self):
        async def fetching(*args,**kwargs):
            await asyncio.sleep(0)
            self.enabled = False
            return NS(user=self.user,status="member")
        self.bot.get_chat_member.side_effect=fetching
        with self.assertRaises(live.Denied):
            await self.act("xo")
        self.xo.assert_not_awaited()

    async def test_memory_private_score_and_stop(self):
        with patch.object(lounge.random, "shuffle"):
            g=(await self.act("memory_start"))["memory"]
        self.assertFalse(any(g["cells"]))
        for i in range(6):
            g=(await self.act("memory_flip",cell=i,revision=g["revision"]))["memory"]
            repeated=(await self.act("memory_flip",cell=i,revision=g["revision"]-1))["memory"]
            self.assertEqual({k:v for k,v in repeated.items() if k!="left_ms"}, {k:v for k,v in g.items() if k!="left_ms"})
            g=(await self.act("memory_flip",cell=i+6,revision=g["revision"]))["memory"]
        self.assertTrue(g["complete"])
        self.assertEqual(g["best"],6)
        self.assertIsNone(lounge.best(self.db,self.cid,28))
        self.assertIsNone(lounge.best(self.db,self.cid-1,27))
        lounge.drop(self.cid)
        self.assertEqual(await self.act(),{"memory":None})
        self.assertEqual(lounge.best(self.db,self.cid,27),6)

    async def test_countdown_resumes_and_expires_at_server_deadline(self):
        with patch.object(lounge.time,"monotonic",return_value=1000), patch.object(lounge.random,"shuffle"):
            g=(await self.act("memory_start"))["memory"]
            self.assertEqual(g["left_ms"],60000)
            self.assertEqual((await self.act())["memory"]["round"],g["round"])
            first=(await self.act("memory_flip",cell=0,revision=0,round=g["round"]))
            self.assertNotIn("feedback",first)
            miss=(await self.act("memory_flip",cell=1,revision=1,round=g["round"]))
            self.assertEqual(miss["feedback"],"wrong")
        with patch.object(lounge.time,"monotonic",return_value=1050):
            self.assertEqual((await self.act())["memory"]["left_ms"],10000)
            g=(await self.act("memory_flip",cell=0,revision=2,round=g["round"]))["memory"]
            match=await self.act("memory_flip",cell=6,revision=g["revision"],round=g["round"])
            self.assertEqual(match["feedback"],"correct")
        with patch.object(lounge.time,"monotonic",return_value=1060):
            g=match["memory"]
            expired=await self.act("memory_flip",cell=2,revision=g["revision"],round=g["round"])
            self.assertTrue(expired["memory"]["expired"])
            self.assertEqual(expired["memory"]["left_ms"],0)
            self.assertEqual(expired["memory"]["revision"],g["revision"])
            self.assertIsNone(expired.get("feedback"))
            self.assertIsNone(lounge.best(self.db,self.cid,27))
            new=(await self.act("memory_start"))["memory"]
            self.assertNotEqual(new["round"],g["round"])
            self.assertEqual(new["left_ms"],60000)
            stale=await self.act("memory_flip",cell=2,revision=0,round=g["round"])
            self.assertEqual(stale["memory"]["revision"],0)

    async def test_invalid_key_and_existing_entry_paths(self):
        self.assertIsNone(lounge.group_id(self.group,"wrong-token"))
        token=self.token
        self.assertEqual(lounge.group_id(self.group,token),self.cid)
        self.assertIn("/lounge/",student_web.ASSETS)
        with patch.object(group,"A",NS(lounge=lounge,enabled=lambda _:True)), patch.object(group,"CORE",{"TOKEN":token}):
            rows=group.menu(self.bot,self.cid).inline_keyboard
        self.assertEqual(rows[0][0].url,f"https://t.me/test_bot?start=lounge_{self.group}")
        callbacks = {item.callback_data for row in rows for item in row}
        self.assertFalse(callbacks & {"ax:arena:xo","ax:arena:million"})
        self.assertIn("ax:milboard:all", callbacks)
        self.assertEqual(sum(b.text == "🕹️ الألعاب التفاعلية" for row in rows for b in row), 1)
        html = (student_web.BASE / "arcade_lobby.html").read_text()
        self.assertIn('data-game="xo"', html)
        self.assertIn('data-game="million"', html)
