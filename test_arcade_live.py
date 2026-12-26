"""Isolated tests for the private match boundary; no bot or HTTP connection."""
import asyncio
import base64
import arena_voice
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

    async def finish_board(self):
        live.A.nonce=Mock(side_effect=['offer1','round2','offer2','round3'])
        self.s.update(chat=NS(id=-9),message_id=10)
        await self.act(1,'accept')
        await self.act(2,'accept')
        await self.act(2,'chat',text='old chat')
        self.s.update(phase='finishing',points={1:2,2:2})
        live.A.MATCHES.pop(-9)
        live.close(self.s,'draw')

    async def test_rematch_requires_two_players_and_resets_only_the_round(self):
        await self.finish_board()
        result=await self.act(1,'rematch',stamp='test')
        self.assertEqual(result['rematch'],'waiting')
        invite=dict(stamp='test',offer=result['offer'])
        self.assertEqual((await self.act(2,'state'))['rematch'],'incoming')
        with self.assertRaises(live.Denied):
            await self.act(3,'rematch_accept',**invite)
        await self.act(1,'rematch_accept',**invite)
        await self.act(2,'rematch_accept',stamp='test',offer='wrong')
        self.assertFalse(live.A.MATCHES)
        for view in await asyncio.gather(*(self.act(2,'rematch_accept',**invite) for _ in range(2))):
            self.assertEqual(view['phase'],'board')
            self.assertEqual(view['chat'],[])
            self.assertEqual(view['stamp'],'round2')
        new=live.ROOMS['test']
        self.assertIs(new,live.A.MATCHES[-9])
        self.assertEqual(new['points'],{1:0,2:0})
        self.assertEqual(self.s['points'],{1:2,2:2})
        self.assertNotIn('call',new)
        self.assertEqual((await self.act(1,'move',cell=0,seq=0,stamp='test'))['seq'],0)
        self.assertEqual((await self.act(1,'move',cell=0,seq=0,stamp='round2'))['seq'],1)

    async def test_rematch_expiry_and_busy_group(self):
        await self.finish_board()
        self.assertEqual((await self.act(2,'state'))['rematch'],'available')
        result=await self.act(2,'rematch',stamp='test')
        self.s['offer']['until']=0
        late=await self.act(1,'rematch_accept',stamp='test',offer=result['offer'])
        self.assertEqual(late['rematch'],'missed')
        result=await self.act(1,'rematch',stamp='test')
        other=live.A.MATCHES[-9]={'id':'busy'}
        blocked=await self.act(2,'rematch_accept',stamp='test',offer=result['offer'])
        self.assertIs(other,live.A.MATCHES.pop(-9))
        self.assertEqual(blocked['rematch'],'busy')
        self.s['rematch_until']=0
        self.assertEqual((await self.act(1,'rematch',stamp='test'))['rematch'],'expired')
        self.assertFalse(live.A.MATCHES)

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

    async def test_call_consent_and_cleanup(self):
        key=base64.b64encode(bytes([4])+bytes(64)).decode()
        a,b='a'*32,'b'*32
        await self.act(1,'accept')
        with self.assertRaises(live.Denied):
            await self.act(1,'voice_invite',device=a,key=key)
        await self.act(2,'accept')
        invite=(await self.act(1,'voice_invite',device=a,key=key))['voice']
        self.assertTrue(invite['outgoing'])
        self.assertNotIn('ticket',invite)
        self.assertNotIn('key',(await self.act(2,'state',device=b))['voice'])
        for uid, action, call_id in [(1,'voice_accept',invite['id']),(1,'voice_decline',invite['id']),
                                      (2,'voice_accept','expired'),(3,'voice_accept',invite['id']),
                                      (2,'voice_end',invite['id'])]:
            with self.assertRaises(live.Denied):
                await self.act(uid,action,device=b,key=key,callId=call_id)
        received=(await self.act(2,'voice_accept',device=b,key=key,callId=invite['id']))['voice']
        sent=(await self.act(1,'state',device=a))['voice']
        self.assertNotEqual(sent['ticket'],received['ticket'])
        self.assertEqual((await self.act(2,'state',device=a))['voice'],{'phase':'elsewhere'})
        self.assertEqual((await self.act(1,'state',device=a))['chat'],[])
        with self.assertRaises(live.Denied):
            await self.act(2,'voice_end',device=a,callId=invite['id'])
        link=self.s['call']['link']
        self.assertTrue(link.live())
        self.assertIn(sent['ticket'],arena_voice.TICKETS)
        live.close(self.s,'finished')
        self.assertFalse(link.live())
        self.assertNotIn(sent['ticket'],arena_voice.TICKETS)
        self.assertNotIn(received['ticket'],arena_voice.TICKETS)
        self.assertNotIn('voice',await self.act(2,'state',device=b))

    async def test_decline_timeout_and_hangup_preserve_the_board(self):
        key=base64.b64encode(bytes([4])+bytes(64)).decode()
        a,b='a'*32,'b'*32
        await self.act(1,'accept')
        await self.act(2,'accept')
        await self.act(2,'chat',text='hello')
        for reason in ('declined','missed','ended'):
            self.s.pop('lastCall',None)
            invite=(await self.act(2,'voice_invite',device=b,key=key))['voice']
            if reason=='declined':
                await self.act(1,'voice_decline',device=a,callId=invite['id'])
            elif reason=='missed':
                self.s['call']['until']=0
            else:
                await self.act(1,'voice_accept',device=a,key=key,callId=invite['id'])
                self.s['call']['link'].stop()
                await self.act(1,'voice_end',device=a,callId=invite['id'])
            result=await self.act(2,'state',device=b)
            self.assertEqual(result['voice']['reason'],reason)
            self.assertEqual(result['phase'],'board')
            self.assertEqual(result['chat'],[dict(mine=True,text='hello')])
            self.assertNotIn('call',self.s)
            with self.assertRaises(live.Denied):
                await self.act(1,'voice_accept',device=a,key=key,callId=invite['id'])
