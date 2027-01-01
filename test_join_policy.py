"""Join gate integration, actual bot dispatcher and real SQLite, simulated Telegram."""
import os
import subprocess
import sys
from pathlib import Path

def test_join_policy(tmp_path):
    env = dict(os.environ, OWNER_ID="101", BOT_TOKEN="12345:testtoken", DB_PATH=str(tmp_path/"bot.sqlite"))
    result = subprocess.run([sys.executable,"-c",SCRIPT], env=env, cwd=Path(__file__).parent,
                            text=True,capture_output=True,timeout=45)
    assert result.returncode == 0, result.stdout+result.stderr

SCRIPT = r'''
import asyncio
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
from datetime import datetime, timezone
from telegram import ChatPermissions
from telegram.constants import ChatType
from telegram.error import BadRequest
import bot as b

def user(i): return NS(id=i,full_name=f"عضو {i}",username=f"person{i}",is_bot=False,first_name=f"عضو {i}",last_name=None)
def chat(i): return NS(id=i,title=f"قروب {i}",type=ChatType.SUPERGROUP,username=None)
def state(uid,status="member",**kw): return NS(user=user(uid),status=status,**kw)
internal,external=-1001,-1002
for cid,scope,inviter in [(internal,0,101),(external,1,666)]:
    b.db.execute("INSERT INTO external_group_control(chat_id,title,is_external,added_by,created_at,updated_at,enabled,is_member) VALUES(?,?,?,?,?,?,1,1)",(cid,f"قروب {cid}",scope,inviter,b.now(),b.now()))
b.db.execute("INSERT INTO watched_groups(chat_id,title) VALUES(?,?)",(internal,"داخلي"))
b.db.executemany("INSERT INTO deputy_owners(user_id) VALUES(?)",[(102,),(103,)])
b.db.executemany("INSERT INTO staff_capabilities VALUES(?,?,?,?,?)",[(102,"join_approval",internal,101,b.now()),(104,"join_approval",0,101,b.now()),(105,"members",internal,101,b.now())])
b.db.commit()
class FakeBot:
    id=999
    def __init__(self):
        self.get_chat_administrators=AsyncMock(side_effect=lambda chat_id: [state(101 if chat_id==internal else 202,"creator"),state(777,"administrator",can_invite_users=True)])
        self.get_chat_member=AsyncMock(side_effect=self.member)
        self.get_chat=AsyncMock(side_effect=lambda chat_id:NS(**vars(chat(chat_id)),invite_link="https://t.me/+unsafe",permissions=ChatPermissions(can_send_messages=True,can_send_audios=False,can_send_photos=True,can_invite_users=True,can_pin_messages=False)))
        self.get_chat_member_count=AsyncMock(return_value=100)
        self.set_chat_permissions=AsyncMock(return_value=True)
        self.create_chat_invite_link=AsyncMock(return_value=NS(invite_link="https://t.me/+safe",creates_join_request=True))
        self.edit_chat_invite_link=AsyncMock(return_value=NS(invite_link="https://t.me/+converted",creates_join_request=True))
        self.revoke_chat_invite_link=AsyncMock(return_value=True)
        self.send_message=AsyncMock(return_value=True)
        self.approve_chat_join_request=AsyncMock(return_value=True)
        self.decline_chat_join_request=AsyncMock(return_value=True)
        self.ban_chat_member=AsyncMock(return_value=True)
        self.unban_chat_member=AsyncMock(return_value=True)
    def member(self,chat_id,user_id):
        if user_id==self.id: return state(user_id,"administrator",can_invite_users=True)
        if user_id==777: return state(user_id,"administrator",can_invite_users=True)
        if user_id==778: return state(user_id,"administrator",can_invite_users=False)
        if user_id==(101 if chat_id==internal else 202): return state(user_id,"creator")
        return state(user_id)
def cb(uid,data,private=True):
    c=NS(id=uid if private else internal,type=ChatType.PRIVATE if private else ChatType.SUPERGROUP)
    q=NS(data=data,from_user=user(uid),answer=AsyncMock(),message=NS(text="طلب",message_id=1,reply_text=AsyncMock()),edit_message_text=AsyncMock())
    return NS(callback_query=q,effective_user=user(uid),effective_chat=c)
def request(cid,uid):
    return NS(chat_join_request=NS(chat=chat(cid),from_user=user(uid)),effective_user=user(uid),effective_chat=chat(cid))
def join(cid,uid,actor,link=False,via=False,request_link=False):
    cm=NS(chat=chat(cid),old_chat_member=state(uid,"left"),new_chat_member=state(uid,"member"),from_user=user(actor),date=datetime.now(timezone.utc),invite_link=NS(creates_join_request=request_link) if link else None,via_join_request=via)
    return NS(chat_member=cm,effective_user=user(actor),effective_chat=chat(cid))
def recipients(bot): return [k.kwargs["chat_id"] for k in bot.send_message.await_args_list]
def status(cid,uid): return b.db.execute("SELECT status FROM join_request_events WHERE chat_id=? AND user_id=?",(cid,uid)).fetchone()[0]
async def scenario():
    bot=FakeBot();ctx=NS(bot=bot,user_data={})
    # Scope is verified by actual creator; inviter 666 and ungranted deputy 103 do not receive.
    assert await b.join_request_reviewers(bot,internal)=={101,102}
    assert await b.join_request_reviewers(bot,external)=={202}
    await b.chat_join_request_handler(request(internal,300),ctx)
    assert set(recipients(bot))=={101,102} and status(internal,300)=="pending"
    for call in bot.send_message.await_args_list:
        assert "عضو 300" in call.kwargs["text"] and "@person300" in call.kwargs["text"] and "300" in call.kwargs["text"]
        assert len(call.kwargs["reply_markup"].inline_keyboard[0])==2
    bot.approve_chat_join_request.assert_not_awaited()
    bot.unban_chat_member.assert_not_awaited()
    bot.send_message.reset_mock()
    await b.chat_join_request_handler(request(external,301),ctx)
    assert recipients(bot)==[202] and status(external,301)=="pending"
    for uid in [101,102,103,104,666,777]:
        await b._callback_impl(cb(uid,f"joinreq_approve:{external}:301"),ctx)
    bot.approve_chat_join_request.assert_not_awaited()
    for uid in [103,104,777]:
        await b._callback_impl(cb(uid,f"joinreq_approve:{internal}:300"),ctx)
    bot.approve_chat_join_request.assert_not_awaited()
    await b._callback_impl(cb(101,f"joinreq_approve:{internal}:300",private=False),ctx)
    bot.approve_chat_join_request.assert_not_awaited()
    await b._callback_impl(cb(102,f"joinreq_approve:{internal}:300"),ctx)
    assert status(internal,300)=="approved"
    bot.approve_chat_join_request.assert_awaited_once_with(chat_id=internal,user_id=300)
    await b._callback_impl(cb(202,f"joinreq_deny:{external}:301"),ctx)
    assert status(external,301)=="denied"
    bot.decline_chat_join_request.assert_awaited_once_with(chat_id=external,user_id=301)
    # No false approval if Telegram returns False.
    await b.chat_join_request_handler(request(internal,302),ctx)
    bot.approve_chat_join_request.return_value=False
    await b._callback_impl(cb(101,f"joinreq_approve:{internal}:302"),ctx)
    assert status(internal,302)=="pending"
    # Lock defaults preserve unrelated capabilities; no admin is demoted.
    await b.enable_all_member_invites(bot,internal)
    perms=bot.set_chat_permissions.await_args.kwargs["permissions"]
    assert perms.can_invite_users is False and perms.can_send_messages is True and perms.can_send_audios is False and perms.can_send_photos is True and perms.can_pin_messages is False
    assert bot.set_chat_permissions.await_args.kwargs["use_independent_chat_permissions"] is True
    assert b.get_settings(internal)["add_lock"]==1
    # All link generation uses creates_join_request, new created before old revoked.
    link=await b.create_managed_join_request_link(bot,internal)
    assert link=="https://t.me/+safe" and bot.create_chat_invite_link.await_args.kwargs["creates_join_request"] is True
    bot.create_chat_invite_link.reset_mock()
    assert await b.create_managed_join_request_link(bot,internal)==link
    bot.create_chat_invite_link.assert_not_awaited()
    bot.create_chat_invite_link.return_value=NS(invite_link="https://t.me/+ext",creates_join_request=True)
    assert await b.sync_group_link_record(bot,external)
    assert b.db.execute("SELECT invite_link,link_status FROM group_link_directory WHERE chat_id=?",(external,)).fetchone()==("https://t.me/+ext","join_request")
    # Existing approval consumed, ordinary direct add/self-link join blocked, native invite admin allowed.
    bot.ban_chat_member.reset_mock()
    await b.chat_member_handler(join(internal,300,999,link=True),ctx)
    assert status(internal,300)=="joined"
    bot.ban_chat_member.assert_not_awaited()
    await b.chat_member_handler(join(internal,313,313,link=True),ctx)
    bot.ban_chat_member.assert_awaited_once_with(chat_id=internal,user_id=313)
    bot.ban_chat_member.reset_mock()
    bot.send_message.reset_mock()
    await b.chat_member_handler(join(external,314,400),ctx)
    bot.ban_chat_member.assert_awaited_once_with(chat_id=external,user_id=314)
    assert set(recipients(bot))=={202}
    bot.ban_chat_member.reset_mock()
    await b.chat_member_handler(join(external,315,777),ctx)
    bot.ban_chat_member.assert_not_awaited()
    await b.chat_member_handler(join(external,316,778),ctx)
    bot.ban_chat_member.assert_awaited_once_with(chat_id=external,user_id=316)
    bot.ban_chat_member.reset_mock()
    await b.chat_member_handler(join(external,317,777,link=True),ctx)
    bot.ban_chat_member.assert_awaited_once_with(chat_id=external,user_id=317)
    # Native approval from the real Telegram creator or a scoped deputy
    # must be recorded, not treated as unauthorized link entry.
    await b.chat_join_request_handler(request(internal,330),ctx)
    bot.ban_chat_member.reset_mock()
    await b.chat_member_handler(join(internal,330,101,link=True,request_link=True),ctx)
    assert status(internal,330)=="joined"
    assert b.db.execute("SELECT decided_by FROM join_request_events WHERE chat_id=? AND user_id=?",(internal,330)).fetchone()[0]==101
    bot.ban_chat_member.assert_not_awaited()
    await b.chat_join_request_handler(request(internal,331),ctx)
    await b.chat_member_handler(join(internal,331,102,via=True),ctx)
    assert status(internal,331)=="joined"
    bot.ban_chat_member.assert_not_awaited()
    # Only the external creator can accept a native approval in an external group.
    await b.chat_member_handler(join(external,332,202,link=True,request_link=True),ctx)
    assert status(external,332)=="joined"
    bot.ban_chat_member.assert_not_awaited()
    # Ordinary invite links, self and unauthorized Telegram admins remain blocked.
    for cid,target,actor,req_link in [(internal,333,333,True),(internal,334,777,True),(internal,335,103,True),(external,336,101,True),(internal,337,101,False)]:
        bot.ban_chat_member.reset_mock()
        await b.chat_member_handler(join(cid,target,actor,link=True,request_link=req_link),ctx)
        bot.ban_chat_member.assert_awaited_once_with(chat_id=cid,user_id=target)
    # A missing Telegram request is reconciled only via actual member state.
    await b.chat_join_request_handler(request(internal,340),ctx)
    bot.approve_chat_join_request.side_effect=BadRequest("Hide_requester_missing")
    await b._callback_impl(cb(101,f"joinreq_approve:{internal}:340"),ctx)
    assert status(internal,340)=="joined"
    bot.unban_chat_member.reset_mock()
    await b.chat_join_request_handler(request(internal,341),ctx)
    bot.get_chat_member.side_effect=lambda chat_id,user_id: state(user_id,"left") if user_id==341 else bot.member(chat_id,user_id)
    await b._callback_impl(cb(102,f"joinreq_approve:{internal}:341"),ctx)
    assert status(internal,341)=="expired"
    bot.unban_chat_member.assert_not_awaited()
    await b.chat_join_request_handler(request(internal,341),ctx)
    assert status(internal,341)=="pending"
    bot.get_chat_member.side_effect=bot.member
    bot.approve_chat_join_request.side_effect=None
    bot.approve_chat_join_request.return_value=True
    # Stale consumed approval cannot permit a new direct link join.
    bot.ban_chat_member.reset_mock()
    await b.chat_member_handler(join(internal,300,300,link=True),ctx)
    bot.ban_chat_member.assert_awaited_once_with(chat_id=internal,user_id=300)
    # Explicit re-entry ban remains absolute, including authorized addition.
    b.db.execute("INSERT INTO reentry_restrictions(chat_id,user_id,display_name,username,reason,created_at,status) VALUES(?,?,?,?,?,?,'blocked')",(internal,318,"عضو","test","manual",b.now()));b.db.commit()
    bot.ban_chat_member.reset_mock()
    await b.chat_member_handler(join(internal,318,101),ctx)
    bot.ban_chat_member.assert_awaited_once_with(chat_id=internal,user_id=318)
    # Per-member approval override: owner alone, no direct-add exception even for owner/admin.
    b.db.execute("INSERT INTO owner_only_join_members VALUES(?,?,?)",(880,b.now(),101));b.db.commit()
    bot.send_message.reset_mock();bot.approve_chat_join_request.reset_mock();bot.approve_chat_join_request.return_value=True
    await b.chat_join_request_handler(request(internal,880),ctx)
    assert recipients(bot)==[101] and status(internal,880)=="pending"
    await b._callback_impl(cb(102,f"joinreq_approve:{internal}:880"),ctx)
    await b._callback_impl(cb(102,f"joinreq_deny:{internal}:880"),ctx)
    bot.approve_chat_join_request.assert_not_awaited()
    assert status(internal,880)=="pending"
    bot.ban_chat_member.reset_mock()
    await b.chat_member_handler(join(internal,880,101),ctx)
    bot.ban_chat_member.assert_awaited_once_with(chat_id=internal,user_id=880)
    assert status(internal,880)=="pending"
    await b._callback_impl(cb(101,f"joinreq_approve:{internal}:880"),ctx)
    assert status(internal,880)=="approved"
    bot.approve_chat_join_request.assert_awaited_once_with(chat_id=internal,user_id=880)
    bot.ban_chat_member.reset_mock()
    await b.chat_member_handler(join(internal,880,999,link=True,via=True),ctx)
    assert status(internal,880)=="joined"
    bot.ban_chat_member.assert_not_awaited()
    bot.send_message.reset_mock()
    await b.chat_join_request_handler(request(external,880),ctx)
    assert recipients(bot)==[202] and status(external,880)=="pending"
    bot.ban_chat_member.reset_mock()
    await b.chat_member_handler(join(external,880,777),ctx)
    bot.ban_chat_member.assert_not_awaited()
    # A scoped owner-only member still requires the primary owner, even for a native approval.
    b.db.execute("INSERT INTO owner_only_join_members VALUES(?,?,?)",(881,b.now(),101));b.db.commit()
    await b.chat_join_request_handler(request(internal,881),ctx)
    bot.ban_chat_member.reset_mock()
    await b.chat_member_handler(join(internal,881,102,link=True,request_link=True),ctx)
    bot.ban_chat_member.assert_awaited_once_with(chat_id=internal,user_id=881)
    bot.ban_chat_member.reset_mock()
    await b.chat_member_handler(join(internal,881,101,link=True,request_link=True),ctx)
    assert status(internal,881)=="joined"
    bot.ban_chat_member.assert_not_awaited()
    # A native approval cannot bypass a blocked re-entry.
    bot.ban_chat_member.reset_mock()
    await b.chat_member_handler(join(internal,318,101,link=True,request_link=True),ctx)
    bot.ban_chat_member.assert_awaited_once_with(chat_id=internal,user_id=318)
    # Fail closed if creator cannot be verified.
    bot.get_chat_administrators.side_effect=RuntimeError("offline")
    assert await b.join_request_reviewers(bot,external)==set()
    assert b.db.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
asyncio.run(scenario())
'''
