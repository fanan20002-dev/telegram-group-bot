"""Exercise the real warning callbacks and SQLite, using only synthetic identities."""
import os
import subprocess
import sys
from pathlib import Path

def run_case(tmp_path, scenario):
    env = dict(os.environ, OWNER_ID="101", BOT_TOKEN="12345:testtoken", DB_PATH=str(tmp_path/"bot.sqlite"))
    completed = subprocess.run([sys.executable, "-c", SETUP + scenario], env=env,
                               cwd=Path(__file__).parent, text=True, capture_output=True, timeout=45)
    assert completed.returncode == 0, completed.stdout + completed.stderr

SETUP = r'''
import asyncio
import json
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
from telegram.constants import ChatType
import bot as b
internal, external, other = -1001001, -1002002, -1003003
member = 987654321
internal_staff = 102
external_owner = 202
ordinary = 303
for cid in (internal,other):
    b.db.execute("INSERT INTO watched_groups(chat_id,title) VALUES(?,?)", (cid, "Internal test"))
b.db.execute("INSERT INTO external_group_control(chat_id,title,is_external,added_by,created_at,updated_at,enabled,is_member) VALUES(?,?,1,?,?,?,1,1)",(external,"External test",external_owner,b.now(),b.now()))
b.db.execute("INSERT INTO staff_capabilities VALUES(?,?,?,?,?)",(internal_staff,"protection",internal,101,b.now()))
def seed(cid):
    reasons=json.dumps([{"at":"2026-12-31","reason":"SYNTHETIC_PRIVATE_HISTORY","type":"innovation_link"}])
    b.db.execute("INSERT OR REPLACE INTO member_violations(chat_id,user_id,display_name,username,warning_count,abuse_count,media_violation_count,innovation_link_count,last_reason,reasons_json,last_at) VALUES(?,?,?,?,1,0,1,1,?,?,?)",(cid,member,"Synthetic member","", "SYNTHETIC_PRIVATE_HISTORY",reasons,b.now()))
    b.db.commit()
for cid in (internal,external,other): seed(cid)
def u(uid): return NS(id=uid,full_name="Synthetic actor",username="",is_bot=False)
def cb(uid,data,*,cid=internal,private=False):
    chat=NS(id=uid if private else cid,type=ChatType.PRIVATE if private else ChatType.SUPERGROUP)
    q=NS(data=data,from_user=u(uid),answer=AsyncMock(),message=NS(chat_id=chat.id,message_id=1,reply_text=AsyncMock()),edit_message_text=AsyncMock(),edit_message_reply_markup=AsyncMock())
    return NS(callback_query=q,effective_chat=chat,effective_user=u(uid))
def ctx(fail=False): return NS(bot=NS(send_message=AsyncMock(side_effect=RuntimeError("DM blocked") if fail else None)),user_data={})
def assert_no_public(up,context):
    up.callback_query.message.reply_text.assert_not_awaited()
    up.callback_query.edit_message_text.assert_not_awaited()
    for call in context.bot.send_message.await_args_list:
        assert call.kwargs["chat_id"] == up.effective_user.id, call.kwargs
    for call in up.callback_query.answer.await_args_list:
        assert str(member) not in str(call) and "SYNTHETIC_PRIVATE_HISTORY" not in str(call)
def counts(cid):
    return b.db.execute("SELECT warning_count,innovation_link_count FROM member_violations WHERE chat_id=? AND user_id=?",(cid,member)).fetchone()
'''

def test_review_and_log_in_group_send_only_to_clicking_authorized_actor(tmp_path):
    run_case(tmp_path, r'''
async def main():
    for uid,cid in [(101,internal),(internal_staff,internal),(external_owner,external)]:
        for action in ("warnreview","warnlog"):
            context=ctx();up=cb(uid,f"{action}:{cid}:{member}",cid=cid)
            await b.callback(up,context)
            assert_no_public(up,context)
            call=context.bot.send_message.await_args
            assert call.kwargs["chat_id"]==uid
            assert str(member) in call.kwargs["text"] and "SYNTHETIC_PRIVATE_HISTORY" in call.kwargs["text"]
            assert up.callback_query.answer.await_count==1
            assert "الخاص" in str(up.callback_query.answer.await_args)
asyncio.run(main())
''')

def test_access_denial_and_blocked_private_messages_never_spill_into_group(tmp_path):
    run_case(tmp_path, r'''
async def main():
    for uid,cid in [(ordinary,internal),(internal_staff,other),(external_owner,internal),(101,external)]:
        for action in ("warnreview","warnlog","warnremove_last"):
            context=ctx();up=cb(uid,f"{action}:{cid}:{member}",cid=cid)
            await b.callback(up,context)
            assert_no_public(up,context);context.bot.send_message.assert_not_awaited()
            assert up.callback_query.answer.await_args.kwargs["show_alert"]
            assert counts(cid)==(1,1)
    for action in ("warnreview","warnlog"):
        context=ctx(True);up=cb(101,f"{action}:{internal}:{member}")
        await b.callback(up,context)
        assert_no_public(up,context)
        assert "الخاص" in str(up.callback_query.answer.await_args)
    assert counts(internal)==(1,1)
asyncio.run(main())
''')

def test_remove_last_warn_keeps_action_and_result_private_even_if_dm_fails(tmp_path):
    run_case(tmp_path, r'''
async def main():
    for fail in (False,True):
        seed(internal)
        context=ctx(fail);up=cb(internal_staff,f"warnremove_last:{internal}:{member}")
        await b.callback(up,context)
        assert_no_public(up,context)
        assert counts(internal)==(0,0)
        assert context.bot.send_message.await_args.kwargs["chat_id"]==internal_staff
        assert str(member) in context.bot.send_message.await_args.kwargs["text"]
        assert "تم إلغاء" in str(up.callback_query.answer.await_args)
        assert up.callback_query.answer.await_count==1
    assert counts(external)==(1,1)
asyncio.run(main())
''')

def test_private_panel_still_works_and_group_panel_does_not_expose_records(tmp_path):
    run_case(tmp_path, r'''
async def main():
    for action in ("warnreview","warnlog"):
        context=ctx();up=cb(101,f"{action}:{internal}:{member}",private=True)
        await b.callback(up,context)
        assert_no_public(up,context)
        assert str(member) in context.bot.send_message.await_args.kwargs["text"]
    for data in (f"warnings_group:{internal}","warnings_group_list","warnings_log_search",f"warnings_grant_group:{internal}","warnings_center","warnings_grant_id"):
        context=ctx();up=cb(101,data)
        await b.callback(up,context)
        assert_no_public(up,context)
        assert context.user_data=={}
        assert up.callback_query.answer.await_args.kwargs["show_alert"]
    context=ctx();up=cb(101,f"warnings_group:{internal}",private=True)
    await b.callback(up,context)
    assert str(member) in up.callback_query.edit_message_text.await_args.args[0]
asyncio.run(main())
''')

def test_manual_group_warning_does_not_print_raw_id_when_profile_lookup_fails(tmp_path):
    run_case(tmp_path, r'''
from html.parser import HTMLParser
class VisibleText(HTMLParser):
    def __init__(self): super().__init__(); self.parts=[]
    def handle_data(self,data): self.parts.append(data)
async def main():
    context=ctx();context.args=[str(member),"test reason"]
    context.bot.get_chat_member=AsyncMock(side_effect=RuntimeError("profile unavailable"))
    b.require_admin=AsyncMock(return_value=True)
    msg=NS(reply_text=AsyncMock(),reply_to_message=None)
    up=NS(effective_user=u(101),effective_chat=NS(id=internal,type=ChatType.SUPERGROUP,title="Internal test"),effective_message=msg)
    await b.warn_cmd(up,context)
    assert "تم تسجيل الإنذار" in msg.reply_text.await_args.args[0]
    assert str(member) not in msg.reply_text.await_args.args[0]
    card=context.bot.send_message.await_args.kwargs
    assert card["chat_id"]==internal
    visible=VisibleText();visible.feed(card["text"])
    assert str(member) not in "".join(visible.parts)
    assert "عضو" in "".join(visible.parts)
asyncio.run(main())
''')
