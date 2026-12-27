import asyncio
import sqlite3
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

import arcade_admin_access as access


class VerifiedBotRole(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        access.install(self.db)
        self.cid=-10023456
        self.bot=SimpleNamespace(id=28,get_chat_member=AsyncMock())

    async def test_roles_do_not_leak_between_groups_or_private(self):
        self.assertFalse(access.effective(self.db,self.cid,True))
        access.observe(self.db,self.cid,"member")
        self.assertFalse(access.effective(self.db,self.cid,True))
        access.observe(self.db,self.cid,"administrator")
        self.assertTrue(access.effective(self.db,self.cid,True))
        self.assertFalse(access.effective(self.db,self.cid-1,True))
        self.assertFalse(await access.ensure(self.db,self.bot,28))
        self.bot.get_chat_member.assert_not_awaited()

    async def test_never_override_manual_stop_or_owner_block(self):
        access.observe(self.db,self.cid,"administrator")
        self.assertFalse(access.effective(self.db,self.cid,False))
        self.assertFalse(access.effective(self.db,self.cid,True,True))
        access.observe(self.db,self.cid,"member")
        self.assertFalse(access.effective(self.db,self.cid,True))
        access.observe(self.db,self.cid,"administrator")
        self.assertFalse(access.effective(self.db,self.cid,False))

    async def test_fetch_existing_group_once_and_verify_bot_identity(self):
        self.bot.get_chat_member.return_value=SimpleNamespace(user=SimpleNamespace(is_bot=True,id=99),status="administrator")
        self.assertFalse(await access.ensure(self.db,self.bot,self.cid))
        self.bot.get_chat_member.return_value=SimpleNamespace(user=SimpleNamespace(is_bot=True,id=28),status="administrator")
        self.assertTrue(await access.ensure(self.db,self.bot,self.cid))
        self.assertTrue(await access.ensure(self.db,self.bot,self.cid))
        self.assertEqual(self.bot.get_chat_member.await_count,2)

    async def test_outdated_event_cannot_reenable_and_transient_error_not_demotion(self):
        now=time.time()
        access.observe(self.db,self.cid,"administrator",now-800)
        access.observe(self.db,self.cid,"member",now-600)
        access.observe(self.db,self.cid,"administrator",now-700)
        self.assertFalse(access.effective(self.db,self.cid,True))
        access.observe(self.db,self.cid,"administrator",now-500)
        self.bot.get_chat_member.side_effect=OSError("temporarily unavailable")
        self.assertTrue(await access.ensure(self.db,self.bot,self.cid))

    async def test_live_promotion_wins_over_in_flight_lookup(self):
        entered=asyncio.Event()
        release=asyncio.Event()
        async def get_status(**kwargs):
            entered.set()
            await release.wait()
            return SimpleNamespace(user=SimpleNamespace(is_bot=True,id=28),status="member")
        self.bot.get_chat_member.side_effect=get_status
        task=asyncio.create_task(access.ensure(self.db,self.bot,self.cid))
        await entered.wait()
        access.observe(self.db,self.cid,"administrator")
        release.set()
        self.assertTrue(await task)


if __name__=="__main__":unittest.main()
