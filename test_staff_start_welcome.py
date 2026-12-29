import ast
import asyncio
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock

import staff_start_welcome as welcome
import bot_rating

def test_greeting_in_riyadh_escapes_user_and_shows_only_grants():
    moment = datetime(2026, 12, 27, 22, 59, tzinfo=timezone.utc)
    value = welcome.greeting(Obj(first_name="<خالد>"), [("<الملتقى>", ["حذف الرسائل"])], moment)
    assert "&lt;خالد&gt;" in value and "&lt;الملتقى&gt;" in value
    assert "الاثنين، ٢٨ ديسمبر ٢٠٢٦" in value and "٢٢:٥٩" not in value
    assert "حذف الرسائل" in value and "الحظر" not in value
    assert "صلاحياتك الحالية" not in welcome.greeting(Obj(first_name="محمد"), [], moment)


def test_telegram_admin_index_checks_scope_and_invalidates():
    async def run():
        admin = Obj(user=Obj(id=8, is_bot=False), status="administrator", can_delete_messages=True,
                    can_restrict_members=False)
        creator = Obj(user=Obj(id=9, is_bot=False), status="creator")
        ordinary = Obj(user=Obj(id=10, is_bot=False), status="member", can_delete_messages=True)
        index = welcome.AdminIndex()
        bot = Obj(get_chat_administrators=AsyncMock(return_value=[admin, creator, ordinary]))
        assert await index.matches(bot, 8, {-42: "Group"}) == {-42: ("حذف الرسائل",)}
        assert await index.matches(bot, 9, {-42: "Group"}) == {-42: ()}
        assert await index.matches(bot, 10, {-42: "Group"}) == {}
        assert await index.matches(bot, 8, {}) == {}
        bot.get_chat_administrators.assert_awaited_once()
        index.invalidate(-42)
        bot.get_chat_administrators.return_value = [creator]
        assert await index.matches(bot, 8, {-42: "Group"}) == {}
    asyncio.run(run())


def test_private_start_does_not_expose_staff_text_to_ordinary_members():
    source = Path(__file__).with_name("bot.py")
    nodes = {x.name: x for x in ast.parse(source.read_text()).body if isinstance(x, ast.AsyncFunctionDef)}
    db = sqlite3.connect(":memory:")
    db.executescript("""
    CREATE TABLE external_group_control(chat_id,title,is_external,added_by,is_member,enabled);
    CREATE TABLE staff_capabilities(user_id,capability,chat_id);
    CREATE TABLE group_roles(chat_id,user_id,role);
    INSERT INTO external_group_control VALUES(-1,'ملتقى',0,11,1,1),(-2,'مغلق',0,11,1,0),(-3,'خارجي',1,11,1,1);
    INSERT INTO staff_capabilities VALUES(21,'members',-1),(21,'members',-2),(21,'members',-3),(21,'unknown',0);
    """)
    staff = welcome.AdminIndex()
    for cid in (-1,-3):
        staff.remember(cid, [])
    scope = dict(db=db, bot_rating=bot_rating, defaultdict=defaultdict, asyncio=asyncio, staff_start_welcome=welcome,
                 _staff_start_admins=staff, can_use_capability=lambda u,c,g: True,
                 is_owner=lambda u:u==11, is_deputy_owner=lambda u:False,
                 is_delegated_owner=lambda u:False, is_general_manager=lambda u:False,
                 is_protection_manager=lambda u:False, external_owner_staff_group_rows=lambda u:[],
                 STAFF_CAPABILITY_LABELS={"members":"إدارة الأعضاء"},
                 MADAR_INTRO_TEXT=ast.literal_eval(next(
                     n.value for n in ast.parse(source.read_text()).body if isinstance(n,ast.Assign)
                     and any(isinstance(target,ast.Name) and target.id=="MADAR_INTRO_TEXT" for target in n.targets))), ChatType=Obj(PRIVATE="private"),
                 member_services=Obj(public_rows=lambda *a: [["التطبيقات التفاعلية"],["الألعاب التفاعلية"]],
                                     encyclopedia_button=lambda: "🗺️ موسوعة درع | 🔴 جديد"),
                 InlineKeyboardMarkup=lambda x:x, InlineKeyboardButton=lambda label, **kw: Obj(text=label, **kw),
                 remember_delegated_user=lambda u:None)
    exec(compile(ast.Module(body=[nodes["staff_start_permissions"],nodes["start"]],type_ignores=[]),
                 str(source),"exec"),scope)
    async def run():
        for uid, expected in ((20,False),(21,True),(11,True)):
            reply = AsyncMock()
            u = Obj(effective_user=Obj(id=uid,first_name="خالد"),
                    effective_chat=Obj(type="private"),effective_message=Obj(reply_text=reply))
            await scope["start"](u,Obj(args=[],bot=Obj(username="bot")))
            reply.assert_awaited_once()
            text = reply.await_args.args[0]
            buttons = reply.await_args.kwargs["reply_markup"]
            assert buttons[-4:-1] == [["التطبيقات التفاعلية"], ["الألعاب التفاعلية"], ["🗺️ موسوعة درع | 🔴 جديد"]]
            assert "🗺️ <b>موسوعة درع</b> · 🔴 <b>جديد</b>" in text
            assert buttons[-1][0].callback_data == "bot_rating:open"
            if expected:
                assert buttons[0][0].callback_data == "staff_start_panel" and "فتح اللوحة" in text
            else:
                assert len(buttons) == 4 and "فتح اللوحة" not in text
            assert "يا خالد" in text and "التاريخ:" in text
            assert ("فريق الإدارة والإشراف" in text) == expected
            assert "التطبيقات التفاعلية" in text and "الألعاب التفاعلية" in text and "/games" in text
            if uid == 21:
                assert "<b>ملتقى:</b> إدارة الأعضاء" in text
                assert "مغلق" not in text and "خارجي" not in text and "unknown" not in text
            if uid == 20:
                assert "صلاحياتك الحالية" not in text and "/panel" not in text
                assert "لفتح لوحة الإدارة" not in text and "يا خالد" in text
    asyncio.run(run())


def test_staff_panel_button_delegates_to_existing_panel_only_in_private():
    source = Path(__file__).with_name("bot.py")
    node = next(n for n in ast.parse(source.read_text()).body
                if isinstance(n, ast.AsyncFunctionDef) and n.name == "callback")
    panel = AsyncMock()
    answer = AsyncMock()
    scope = dict(time=Obj(perf_counter=lambda: 0), bot_rating=bot_rating, ChatType=Obj(PRIVATE="private"),
                 panel=panel, safe_callback_answer=answer)
    exec(compile(ast.Module(body=[node],type_ignores=[]),str(source),"exec"),scope)
    async def run():
        q = Obj(data="staff_start_panel")
        for chat in (Obj(type="group",id=-1),Obj(type="private",id=2)):
            await scope["callback"](Obj(callback_query=q,effective_chat=chat,effective_user=Obj(id=1)),None)
        panel.assert_not_awaited()
        private = Obj(callback_query=q,effective_chat=Obj(type="private",id=1),effective_user=Obj(id=1))
        await scope["callback"](private,None)
        panel.assert_awaited_once_with(private,None)
    asyncio.run(run())


def test_encyclopedia_shortcut_is_direct_and_group_buttons_stay_unchanged(monkeypatch):
    import member_services
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://localtest.example")
    button = member_services.encyclopedia_button()
    assert button.text == "🗺️ موسوعة درع | 🔴 جديد"
    assert button.web_app.url == "https://localtest.example/dir3/"
    assert all(b.web_app is None for row in member_services.public_rows(False, "test_bot") for b in row)
    assert all(b.text != button.text for row in member_services.public_rows(False, "test_bot") for b in row)
