import ast
import asyncio
import sqlite3
import time
from telegram.error import RetryAfter
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

SOURCE = Path(__file__).with_name("bot.py")

def test_external_directory_saves_counts_without_notices():
    db = sqlite3.connect(":memory:")
    db.executescript("""
        CREATE TABLE external_group_control (chat_id INTEGER, is_external INTEGER, added_by INTEGER);
        INSERT INTO external_group_control VALUES (-42, 1, 25);
        CREATE TABLE group_link_directory (
            chat_id INTEGER PRIMARY KEY, title TEXT, group_type TEXT, invite_link TEXT,
            member_count INTEGER, link_status TEXT, last_updated_at TEXT,
            last_member_event_at TEXT, owner_id INTEGER, owner_name TEXT,
            owner_username TEXT, last_metadata_notice_at TEXT
        );
    """)
    module = ast.parse(SOURCE.read_text())
    deferred = next(item for item in module.body if isinstance(item, ast.ClassDef) and item.name == "BackgroundGroupDeferred")
    node = next(item for item in module.body
                if isinstance(item, ast.AsyncFunctionDef) and item.name == "sync_group_link_record")
    bot = SimpleNamespace(
        get_chat=AsyncMock(return_value=SimpleNamespace(title="Group One", username="group_one")),
        get_chat_administrators=AsyncMock(return_value=[SimpleNamespace(
            status="creator", user=SimpleNamespace(id=19, full_name="Owner", username="owner"))]),
        get_chat_member_count=AsyncMock(return_value=10519),
        send_message=AsyncMock(),
    )
    scope = dict(db=db, OWNER_ID=25, time=time, RetryAfter=RetryAfter, _directory_retry_until=0.0, telegram_retry_seconds=lambda exc:float(exc.retry_after)+1, now=lambda: "2026-12-27T22:16:00",
                 membership_notification_recipients=lambda: [25],
                 external_group_active=lambda cid: True,
                 current_managed_request_link=lambda cid: "https://t.me/+request_one",
                 _staff_start_admins=SimpleNamespace(remember=lambda *a: None))
    exec(compile(ast.Module(body=[deferred, node], type_ignores=[]), str(SOURCE), "exec"), scope)
    sync = scope["sync_group_link_record"]
    async def run():
        assert await sync(bot, -42)
        for n in (10518, 10517, 10520):
            bot.get_chat_member_count.return_value = n
            assert await sync(bot, -42, member_event=True)
            assert db.execute("SELECT member_count FROM group_link_directory").fetchone() == (n,)
            bot.send_message.assert_not_called()
        bot.get_chat_member_count.side_effect = RuntimeError("synthetic temporary failure")
        scope["log"] = SimpleNamespace(debug=lambda *a: None)
        assert await sync(bot, -42)
        assert db.execute("SELECT member_count FROM group_link_directory").fetchone() == (10520,)
        bot.send_message.assert_not_called()
        bot.get_chat_member_count.side_effect = None
        bot.get_chat_member_count.return_value = 10522
        bot.get_chat.return_value = SimpleNamespace(title="Group Two", username="group_two")
        scope["current_managed_request_link"] = lambda cid: "https://t.me/+request_two"
        bot.get_chat_administrators.return_value[0].user = SimpleNamespace(
            id=22, full_name="New Owner", username="new_owner")
        assert await sync(bot, -42)
        bot.send_message.assert_awaited_once()
        notice = bot.send_message.await_args.kwargs["text"]
        assert all(x in notice for x in ("تغير اسم القروب", "تغير مالك القروب", "تغير رابط القروب"))
        assert "عدد الأعضاء" not in notice
        assert db.execute("SELECT member_count,title,owner_id,invite_link FROM group_link_directory").fetchone() == (
            10522, "Group Two", 22, "https://t.me/+request_two")
    asyncio.run(run())
