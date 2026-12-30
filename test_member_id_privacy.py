"""Member-ID visibility regression; no network or live user data."""
import ast
import asyncio
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock, patch
from telegram import InlineKeyboardMarkup, InlineKeyboardButton
from telegram.constants import ChatType
import arcade_moderation as mod

SRC=Path(__file__).with_name("bot.py")
NODES={n.name:n for n in ast.parse(SRC.read_text()).body if isinstance(n,ast.AsyncFunctionDef)}
def isolated(names,scope):
    exec(compile(ast.Module(body=[NODES[n] for n in names],type_ignores=[]),str(SRC),"exec"),scope)
def actor(uid):
    return Obj(id=uid,full_name=f"اختبار {uid}",username="test"+str(uid))
def update(uid=11, cid=-1001, text="ID", target=None, private=False, query=False):
    msg=Obj(text=text,reply_to_message=Obj(from_user=target,sender_chat=None) if target else None,reply_text=AsyncMock())
    chat=Obj(id=cid if not private else uid,type=ChatType.PRIVATE if private else ChatType.SUPERGROUP)
    q=Obj(answer=AsyncMock(),edit_message_reply_markup=AsyncMock(),message=msg) if query else None
    return Obj(effective_user=actor(uid),effective_chat=chat,effective_message=msg,callback_query=q)
def test_start_never_exposes_id_even_when_owner_opens_group():
    async def run():
        scope=dict(remember_delegated_user=lambda u:None,register_group=lambda c,u:None,
                   ChatType=ChatType,InlineKeyboardMarkup=InlineKeyboardMarkup,
                   InlineKeyboardButton=InlineKeyboardButton,member_services=Obj(public_rows=lambda *a:[[InlineKeyboardButton("التطبيقات",callback_data="apps")]]))
        isolated(["start"],scope)
        for uid in (11,12):
            up=update(uid=uid)
            await scope["start"](up,Obj(args=[],bot=Obj(username="bot")))
            rows=up.effective_message.reply_text.await_args.kwargs["reply_markup"].inline_keyboard
            buttons={b.callback_data for row in rows for b in row}
            assert {"gm:menu","public:back","apps"}<=buttons
            assert not any(s.startswith("ax:mod:id:") for s in buttons)
    asyncio.run(run())

def test_legacy_button_strips_public_and_denies_ordinary_or_wrong_group():
    async def run():
        mod.PENDING.clear(); bot=Obj(send_message=AsyncMock())
        with patch.object(mod,"allowed",AsyncMock(return_value=False)):
            up=update(uid=12,query=True)
            up.effective_message.reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("لعبة",callback_data="gm:menu")],[InlineKeyboardButton("استخراج",callback_data="ax:mod:id:-1001")]])
            await mod.callback(up,Obj(bot=bot),["ax","mod","id","-1001"])
            rem=up.callback_query.edit_message_reply_markup.await_args.kwargs["reply_markup"]
            assert len(rem.inline_keyboard)==1 and rem.inline_keyboard[0][0].callback_data=="gm:menu"
            bot.send_message.assert_not_awaited();assert mod.PENDING=={}
            assert up.callback_query.answer.await_args.kwargs["show_alert"]
        with patch.object(mod,"allowed",AsyncMock(return_value=True)) as allowed:
            bad=update(uid=11,cid=-1002,query=True)
            await mod.callback(bad,Obj(bot=bot),["ax","mod","id","-1001"])
            allowed.assert_not_awaited();assert mod.PENDING=={}
    asyncio.run(run())

def test_authorized_private_extraction_and_revoked_pending_permissions():
    async def run():
        mod.PENDING.clear(); bot=Obj(send_message=AsyncMock())
        with patch.object(mod,"allowed",AsyncMock(return_value=True)):
            request=update(uid=11,private=True,query=True)
            await mod.callback(request,Obj(bot=bot),["ax","mod","id","-1001"])
            assert bot.send_message.await_args.kwargs["chat_id"]==11
            assert (-1001,11) in mod.PENDING
            reply=update(uid=11,target=actor(22))
            assert await mod.handle_text(reply,Obj(bot=bot))
            assert bot.send_message.await_args.kwargs["chat_id"]==11
            assert "22" in bot.send_message.await_args.kwargs["text"]
            reply.effective_message.reply_text.assert_not_awaited()
            assert not mod.PENDING
            await mod.callback(request,Obj(bot=bot),["ax","mod","id","-1001"])
        bot.send_message.reset_mock()
        with patch.object(mod,"allowed",AsyncMock(return_value=False)):
            reply=update(uid=11,target=actor(22))
            assert await mod.handle_text(reply,Obj(bot=bot))
            bot.send_message.assert_not_awaited()
            assert not mod.PENDING
    asyncio.run(run())

def test_direct_id_command_requires_grant_for_other_member_and_never_replies_publicly_with_id():
    async def run():
        bot=Obj(send_message=AsyncMock());ctx=Obj(bot=bot,args=[])
        scope=dict(arcade_v3=Obj(moderation=mod),ChatType=ChatType)
        isolated(["id_cmd"],scope);fn=scope["id_cmd"]
        with patch.object(mod,"allowed",AsyncMock(return_value=False)):
            up=update(uid=12,target=actor(22));await fn(up,ctx)
            assert "22" not in up.effective_message.reply_text.await_args.args[0]
            bot.send_message.assert_not_awaited()
        with patch.object(mod,"allowed",AsyncMock(return_value=True)):
            up=update(uid=11,target=actor(22));await fn(up,ctx)
            assert bot.send_message.await_args.kwargs["chat_id"]==11
            assert "22" in bot.send_message.await_args.kwargs["text"]
            up.effective_message.reply_text.assert_not_awaited()
            # If user has not started the bot, no fallback publicly discloses ID.
            bot.send_message.side_effect=RuntimeError("no private chat")
            up=update(uid=11,target=actor(22));await fn(up,ctx)
            assert "22" not in up.effective_message.reply_text.await_args.args[0]
        self_id=update(uid=12)
        await fn(self_id,ctx)
        assert "12" in self_id.effective_message.reply_text.await_args.args[0]
    asyncio.run(run())
