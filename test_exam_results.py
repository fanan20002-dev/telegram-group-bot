import asyncio
import sqlite3
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

from exam_results import END, START, ExamCard

def update(uid=1, typ="private"):
    return NS(effective_user=NS(id=uid), effective_chat=NS(id=uid, type=typ),
              effective_message=NS(reply_text=AsyncMock()),
              callback_query=NS(answer=AsyncMock(), edit_message_text=AsyncMock()))

def setup():
    db=sqlite3.connect(":memory:")
    db.executescript("""CREATE TABLE watched_groups(chat_id int);
        CREATE TABLE external_group_control(chat_id int,is_external int,enabled int,is_member int);
        INSERT INTO watched_groups VALUES (-10),(-20),(-30),(-40);
        INSERT INTO external_group_control VALUES (-10,0,1,1),(-20,1,1,1),(-30,0,0,1),(-40,0,1,0);""")
    feature=ExamCard(db,1,"https://example.org",lambda:[(n,"") for n in (-10,-20,-30,-40,-50)])
    bot = NS(username='testbot',get_me=AsyncMock(return_value=NS(id=101)),
        get_chat_member=AsyncMock(return_value=NS(status="administrator")),
        send_animation=AsyncMock(return_value=NS(message_id=123)),
        send_message=AsyncMock(),edit_message_media=AsyncMock())
    feature.bot=bot
    return db,feature,bot

def test_only_enabled_internal_and_once():
    db,feature,bot=setup()
    asyncio.run(feature.send_once(bot,START-1))
    asyncio.run(feature.send_once(bot,END))
    assert not bot.send_animation.await_count
    asyncio.run(feature.send_once(bot,START))
    args=bot.send_animation.await_args
    assert args.args[0] == -10 and args.kwargs["protect_content"]
    code=db.execute("SELECT code FROM exam_results_2026_deliveries").fetchone()[0]
    assert feature.audience(code)==-10 and feature.state()==(START,0)
    asyncio.run(feature.send_once(bot,START+1))
    assert bot.send_animation.await_count==1

def test_membership_verified_and_external_reclassification_denied():
    db,feature,bot=setup()
    asyncio.run(feature.send_once(bot,START))
    code=db.execute("SELECT code FROM exam_results_2026_deliveries").fetchone()[0]
    bot.get_chat_member.return_value=NS(status="left")
    assert asyncio.run(feature.read(19,code)) is None
    bot.get_chat_member.return_value=NS(status="member")
    assert not asyncio.run(feature.read(20,code))["released"]
    db.execute("UPDATE external_group_control SET is_external=1 WHERE chat_id=-10")
    assert asyncio.run(feature.read(20,code)) is None
    assert asyncio.run(feature.read(20,'invalid')) is None

def test_owner_only_confirmation_and_idempotent_edit():
    db,feature,bot=setup()
    asyncio.run(feature.send_once(bot,START))
    ctx=NS(bot=bot)
    asyncio.run(feature.release(update(2),ctx))
    asyncio.run(feature.release(update(1,'group'),ctx))
    assert not bot.edit_message_media.await_count and feature.state()[1]==0
    owner=update()
    asyncio.run(feature.control(owner,ctx))
    assert bot.edit_message_media.await_count==0 and feature.state()[1]==0
    asyncio.run(feature.release(owner,ctx))
    assert feature.state()[1]>0 and bot.edit_message_media.await_args.kwargs['chat_id']==-10
    assert bot.edit_message_media.await_args.kwargs['message_id']==123
    asyncio.run(feature.release(owner,ctx))
    assert bot.edit_message_media.await_count==1

def test_uncertain_delivery_never_retried():
    db,feature,bot=setup()
    bot.send_animation.side_effect=TimeoutError()
    asyncio.run(feature.send_once(bot,START))
    asyncio.run(feature.send_once(bot,START+1))
    assert bot.send_animation.await_count==1
    code=db.execute("SELECT code FROM exam_results_2026_deliveries").fetchone()[0]
    assert feature.audience(code) is None
