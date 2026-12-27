"""Isolated tests for the private match boundary; no bot or HTTP connection."""
import asyncio
import base64
import arena_voice
from types import SimpleNamespace as NS
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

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
        return await live.dispatch(uid,dict(room='test',action=action,**{"page":f"{uid:032x}",**fields}))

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


    async def test_old_room_not_resumable_in_new_page_and_opponent_sees_end(self):
        async def finish(s,reason,winner):
            self.assertEqual(winner,2)
            live.A.MATCHES.pop(s["cid"],None)
            live.close(s,reason)
        live.A.board_finish=AsyncMock(side_effect=finish)
        await self.act(1,"accept")
        await self.act(2,"accept")
        self.assertEqual((await self.act(1,"state"))["phase"],"board")
        with self.assertRaises(live.Expired):await self.act(1,"state",page="b"*32)
        live.A.board_finish.assert_awaited_once()
        self.assertEqual((await self.act(2,"state"))["phase"],"finished")
        with self.assertRaises(live.Expired):await self.act(1,"state")

    async def test_close_signal_requires_same_page_and_round(self):
        async def finish(s,reason,winner):
            live.A.MATCHES.pop(s["cid"],None)
            live.close(s,reason)
        live.A.board_finish=AsyncMock(side_effect=finish)
        await self.act(1,"accept")
        await self.act(2,"accept")
        await self.act(1,"close_page",page="c"*32,closeMatch="test")
        await self.act(1,"close_page",closeMatch="stale-round")
        live.A.board_finish.assert_not_awaited()
        await self.act(1,"close_page",closeMatch="test")
        await self.act(1,"close_page",closeMatch="test")
        live.A.board_finish.assert_awaited_once()


    async def test_private_code_reserves_one_player_and_expires(self):
        code=self.s["invite_code"]
        self.assertEqual(live.lookup_code(code),self.s)
        self.assertIsNone(live.lookup_code(code,-10))
        pending=(await self.act(1,"state"))["invite"]
        self.assertTrue(pending["url"].endswith(code))
        self.assertNotIn("test",pending["code"])
        self.assertTrue(live.claim_code(self.s,NS(id=2,is_bot=False,first_name="Guest"),guest=True))
        self.assertFalse(live.claim_code(self.s,NS(id=3,is_bot=False),guest=True))
        self.assertTrue((await self.act(1,"state"))["invite"]["used"])
        with self.assertRaises(live.Denied):await self.act(3,"accept")
        await self.act(1,"accept")
        await self.act(2,"accept")
        self.assertIsNone(live.lookup_code(code))
        self.assertIsNone((await self.act(1,"state"))["invite"])
        self.assertEqual(live.code_guest(self.s,2).id,2)
        with self.assertRaises(live.Denied):await self.act(2,"rematch")
        another={"id":"fresh","bot":self.s["bot"]}
        live.invitation(another,"xo")
        self.assertNotEqual(another["invite_code"],code)

    async def test_external_code_handoff_does_not_authorize_another_guest(self):
        self.s["chat"]=NS(id=-9)
        self.s["bot"].get_chat_member=AsyncMock(return_value=NS(status="left"))
        live.A.valid=AsyncMock(return_value=False)
        code=self.s["invite_code"]
        for uid in (2,3):
            user=NS(id=uid,is_bot=False,first_name="Guest")
            reply=AsyncMock()
            await live.launch(NS(effective_user=user,effective_message=NS(reply_text=reply)),NS(bot=self.s["bot"]),"j"+code)
            if uid==2:self.assertIn("reply_markup",reply.await_args.kwargs)
            else:self.assertNotIn("reply_markup",reply.await_args.kwargs)
        self.assertIn(2,live.reservations(self.s))
        self.assertIsNone(live.code_guest(self.s,3))


    async def test_link_launch_joins_existing_round_without_second_accept(self):
        self.s.update(chat=NS(id=-9),auto_accept_host=True)
        self.s["bot"].get_chat_member=AsyncMock(side_effect=lambda chat_id,user_id:NS(status="member" if user_id==1 else "left",user=NS(id=user_id,is_bot=False,first_name="Guest")))
        live.A.valid=AsyncMock(return_value=False)
        reply=AsyncMock()
        await self.act(1,"state")
        await live.launch(NS(effective_user=NS(id=2,is_bot=False,first_name="Guest"),
                             effective_message=NS(reply_text=reply)),NS(bot=self.s["bot"]),"j"+self.s["invite_code"])
        self.assertIn("reply_markup",reply.await_args.kwargs)
        joined=await self.act(2,"state")
        self.assertEqual(joined["phase"],"board")
        self.assertEqual(self.s["b"],2)

    def test_reserve_two_open_carrom_seats_without_overbooking(self):
        self.s.update(kind="carrom",phase="lobby",mode="doubles",size=4,host=1,players={1:"one",2:"two"})
        with patch.object(live,"muted",return_value=False):
            for uid in (3,4):
                self.assertTrue(live.claim_code(self.s,NS(id=uid,is_bot=False),guest=True,auto=True))
            self.assertFalse(live.claim_code(self.s,NS(id=5,is_bot=False),guest=True,auto=True))
        self.assertEqual(live.unseated_holds(self.s),{3,4})
        self.assertEqual(live.invite_data(self.s,1)["remaining"],2)

    def test_open_quiz_invite_is_not_limited_by_two_seats(self):
        self.s.update(kind="question_bank",phase="open",host=1,players={1:{},2:{}},deadline=0)
        self.assertIsNone(live.invite_data(self.s,1)["remaining"])
        self.assertFalse(live.invite_data(self.s,1)["waiting"])
        with patch.object(live,"muted",return_value=False):
            for uid in (3,4,5):
                self.assertTrue(live.claim_code(self.s,NS(id=uid,is_bot=False),guest=True,auto=True))
        self.s["phase"]="finished"
        self.assertIsNone(live.lookup_code(self.s["invite_code"]))

    async def test_named_miniapp_reserves_authenticated_seat_only(self):
        self.s["chat"]=NS(id=-9)
        cm=AsyncMock(return_value=NS(status="left",user=NS(id=2,is_bot=False,first_name="Guest")))
        with patch.object(live,"BOT",NS(get_chat_member=cm)):
            data=await live.open_invite_link(2,self.s["invite_code"])
            self.assertEqual(data,{"path":"/arena/?room=test"})
            self.assertTrue(live.reservation_for(self.s,2)[2])
            with self.assertRaises(live.Denied):
                await live.open_invite_link(3,self.s["invite_code"])
