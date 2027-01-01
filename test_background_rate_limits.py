"""Temporary Telegram limits must preserve group scope and avoid request storms."""
import os,subprocess,sys
from pathlib import Path

def test_rate_limit_group_directory_and_scope(tmp_path):
    env=dict(os.environ,BOT_TOKEN="12345:testtoken",OWNER_ID="100",DB_PATH=str(tmp_path/"bot.sqlite"))
    script=r'''
import asyncio
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock,patch
from datetime import timedelta
from telegram.error import RetryAfter
import bot as b
cid=-100102
b.db.execute("INSERT INTO external_group_control(chat_id,title,is_external,added_by,created_at,updated_at,enabled,is_member) VALUES(?,?,?,?,?,?,1,1)",(cid,"test",0,100,b.now(),b.now()))
b.db.execute("INSERT INTO watched_groups(chat_id,title) VALUES(?,?)",(cid,"test"));b.db.commit()
async def run():
    assert b.telegram_retry_seconds(NS(retry_after=3))==4
    assert b.telegram_retry_seconds(NS(retry_after=timedelta(seconds=3)))==4
    bot=NS(get_chat=AsyncMock(side_effect=RetryAfter(20)))
    assert not await b.sync_group_link_record(bot,cid)
    assert not await b.sync_group_link_record(bot,cid-1)
    assert bot.get_chat.await_count==1
    assert b._directory_retry_until>b.time.monotonic()
    assert not b.db.execute("SELECT 1 FROM group_link_directory WHERE chat_id=?",(cid,)).fetchone()
    # Background workers share a paced start budget; a cooldown avoids issuing further calls.
    b._directory_retry_until=0
    b._background_group_next_call=0
    b._BACKGROUND_GROUP_CALL_INTERVAL=.025
    stamps=[]
    async def record():
        stamps.append(b.time.monotonic())
        return True
    assert all(await asyncio.gather(*(b.background_group_call(record) for _ in range(4))))
    assert all(y-x>=.020 for x,y in zip(stamps,stamps[1:]))
    limited=AsyncMock(side_effect=RetryAfter(20))
    try:await b.background_group_call(limited)
    except RetryAfter:pass
    else:raise AssertionError("RetryAfter not propagated")
    never=AsyncMock()
    try:await b.background_group_call(never)
    except b.BackgroundGroupDeferred:pass
    else:raise AssertionError("Telegram cooldown not applied")
    assert never.await_count==0
    b._directory_retry_until=0
    b._background_group_next_call=0
    # An uncertain owner check must NOT reclassify an internal group.
    async def member(chat_id,user_id):
        if user_id==100:raise RetryAfter(30)
        return NS(status="administrator",is_member=True)
    active=NS(get_me=AsyncMock(return_value=NS(id=999)),get_chat_member=AsyncMock(side_effect=member),get_chat=AsyncMock(return_value=NS(title="test")))
    async def sleep(n):
        if n>=300:raise asyncio.CancelledError()
    try:
        with patch.object(b.asyncio,"sleep",side_effect=sleep):
            await b.active_group_refresh_worker(NS(bot=active))
    except asyncio.CancelledError:pass
    assert b.db.execute("SELECT is_external FROM external_group_control WHERE chat_id=?",(cid,)).fetchone()==(0,)
    assert b.db.execute("SELECT 1 FROM watched_groups WHERE chat_id=?",(cid,)).fetchone()
    assert active.get_chat_member.await_count >= 2
    # An unrecognized status must not archive a group as though it were definitely gone.
    b._directory_retry_until=0
    unknown=NS(get_me=AsyncMock(return_value=NS(id=999)),get_chat_member=AsyncMock(return_value=NS(status="unknown")))
    try:
        with patch.object(b.asyncio,"sleep",side_effect=sleep):
            await b.active_group_refresh_worker(NS(bot=unknown))
    except asyncio.CancelledError:pass
    assert b.db.execute("SELECT is_member,enabled FROM external_group_control WHERE chat_id=?",(cid,)).fetchone()==(1,1)
    assert b.db.execute("SELECT 1 FROM watched_groups WHERE chat_id=?",(cid,)).fetchone()
    # A rate-limited release is deferred, not falsely recorded as restored.
    due="2026-01-01T00:00:00+00:00"
    for uid in (801,802):
        b.db.execute("INSERT INTO automatic_mutes(chat_id,user_id,muted_until,reason,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",(cid,uid,due,"test","active",b.now(),b.now()))
    b.db.commit()
    mocked=AsyncMock(side_effect=RetryAfter(20))
    async def sleep_cycle(n):
        if n>=30:raise asyncio.CancelledError()
    try:
        with patch.object(b,"automatic_unmute_due",mocked),patch.object(b.asyncio,"sleep",side_effect=sleep_cycle):
            await b.automatic_unmute_worker(NS(bot=active))
    except asyncio.CancelledError:pass
    assert mocked.await_count==1
    assert b.db.execute("SELECT COUNT(*) FROM automatic_mutes WHERE status='active'").fetchone()==(2,)
    # Confirmed restoration publishes a name, not a numeric member ID.
    from telegram import ChatPermissions
    fake=NS(get_chat_member=AsyncMock(return_value=NS(status="restricted",can_send_messages=False,user=NS(full_name="Member <test>"))),
            get_chat=AsyncMock(return_value=NS(permissions=ChatPermissions(can_send_messages=True))),
            restrict_chat_member=AsyncMock(return_value=True),send_message=AsyncMock())
    assert await b.automatic_unmute_due(fake,cid,801,due,"")=="restored"
    msg=fake.send_message.await_args.kwargs["text"]
    assert "801" not in msg and "Member &lt;test&gt;" in msg
    fake.restrict_chat_member.return_value=False
    try:await b.automatic_unmute_due(fake,cid,802,due,"")
    except RuntimeError:pass
    else:raise AssertionError("unconfirmed restoration")
    assert b.db.execute("SELECT status FROM automatic_mutes WHERE user_id=802").fetchone()==("active",)
asyncio.run(run())
'''
    r=subprocess.run([sys.executable,"-c",script],env=env,cwd=Path(__file__).parent,capture_output=True,text=True,timeout=40)
    assert r.returncode==0,r.stdout+r.stderr
