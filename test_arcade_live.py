"""Isolated tests for the private match boundary; no bot or HTTP connection."""
import asyncio
from types import SimpleNamespace as NS
from unittest import IsolatedAsyncioTestCase
from unittest.mock import Mock, patch

import arcade_live as live


class PrivateMatchTests(IsolatedAsyncioTestCase):
    def setUp(self):
        service=NS(enabled=lambda cid: True, uidname=lambda u:u.first_name, MATCHES={},
                   arm=Mock(), XO_LINES=((0,1,2),), other=lambda s,u:s['b'] if u==s['a'] else s['a'])
        for ctx in (patch.object(live,'A',service), patch.object(live,'muted',return_value=False),
                    patch.object(live,'ROOMS',{})):
            ctx.start()
            self.addCleanup(ctx.stop)
        async def get_member(chat_id,user_id):
            await asyncio.sleep(0)
            return NS(status='member',user=NS(id=user_id,first_name=str(user_id),is_bot=False))
        self.s=service.MATCHES[-9]=dict(id='test',cid=-9,bot=NS(username='test',get_chat_member=get_member),
                                      a=1,b=None,phase='invite',deadline=live.time.monotonic()+60,
                                      names={1:'one'},points={1:0})
        live.invitation(self.s,'xo')

    async def act(self,uid,action,**fields):
        return await live.dispatch(uid,dict(room='test',action=action,**fields))

    async def test_consent_and_private_chat(self):
        await self.act(1,'accept')
        self.assertEqual((await self.act(1,'accept'))['phase'],'invite')
        with self.assertRaises(live.Denied):
            await self.act(1,'chat',text='early')
        await self.act(3,'state')
        await self.act(2,'accept')
        await self.act(1,'chat',text='private')
        self.assertEqual((await self.act(2,'state'))['chat'],[{'mine':False,'text':'private'}])
        for action in ['state','chat','move','accept','resign']:
            with self.assertRaises(live.Denied):
                await self.act(3,action,user_id=1,text='spoof')
        live.close(self.s,'end')
        self.assertFalse(self.s['messages'])
        self.assertNotIn('chat',await self.act(2,'state'))

    async def test_last_seat_and_turn_are_exclusive(self):
        await self.act(1,'accept')
        results=await asyncio.gather(self.act(2,'accept'),self.act(3,'accept'),return_exceptions=True)
        self.assertEqual(sum(isinstance(item,live.Denied) for item in results),1)
        rival=self.s['b']
        with self.assertRaises(live.Denied):
            await self.act(rival,'move',seq=0,cell=2)
        await self.act(1,'move',seq=0,cell=2)
        for cell,seq in [(2,1),(3,0),(9,1)]:
            with self.assertRaises(live.Denied):
                await self.act(rival,'move',seq=seq,cell=cell)
        state=await self.act(rival,'move',seq=1,cell=3)
        self.assertEqual(state['seq'],2)
