import asyncio
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
import sqlite3

import arcade_lobby
import arcade_season
import seal_group
import student_web


class Denied(Exception):
    pass


def test_group_lounge_invite_is_posted_once_roles_and_verified_links():
    async def scenario():
        cid, token = -123, "test-bot-key"
        key = arcade_lobby.link_key(cid, token)
        user = lambda uid: NS(id=uid,is_bot=False)
        member = AsyncMock(side_effect=lambda chat_id,user_id:NS(user=user(user_id),status="member" if user_id!=9 else "left"))
        bot = NS(username="Test_Bot",get_chat_member=member,send_message=AsyncMock())
        db=sqlite3.connect(":memory:")
        db.execute("CREATE TABLE tg_arcade_game_users (chat_id INTEGER,game TEXT,user_id INTEGER,PRIMARY KEY(chat_id,game,user_id))")
        db.execute("CREATE TABLE tg_arcade_unique_players (user_id INTEGER PRIMARY KEY)")
        arcade_season.install(db)
        def record(cid,e,uid,name,kind,points,won):
            if uid!=700:arcade_season.record(db,cid,e,uid,name,kind,points,"2026-12-28")
        A=NS(enabled=lambda x:x==cid, uidname=lambda u:"Human "+str(u.id), db=lambda:db,
             extra=NS(title=lambda _: "بدون لقب"),CORE={"OWNER_ID":700,"game_record":record},live=NS(muted=lambda c,u:False))
        call=lambda uid,action,**body:arcade_lobby.dispatch(A,bot,uid,{"group":key,"action":action,**body},token,Denied)
        a=await call(1,"seal_create",stage=17)
        assert (await call(1,"seal_create"))==a and bot.send_message.await_count==1
        rid=a["sealRoom"]
        assert bot.send_message.await_args.kwargs["reply_markup"].inline_keyboard[0][0].url.endswith("lounge_seal_"+rid)
        assert (await call(1,"seal_state",room=rid))["sealState"]["phase"]=="lobby"
        try:await call(9,"seal_state",room=rid)
        except Denied:pass
        else:raise AssertionError("nonmember seated")
        game=(await call(2,"seal_state",room=rid))["sealState"]
        assert game["role"]=="hunter" and game["board"]["stage"]==17 and game["phase"]=="playing"
        assert db.execute("SELECT COUNT(*) FROM tg_arcade_unique_players").fetchone()[0]==2
        end=(await call(2,"seal_leave",room=rid))["sealState"]
        assert end["phase"]=="finished" and end["winner"]=="runner"
        ranking=(await call(1,"seal_board"))["sealLeaderboard"]
        assert [r["points"] for r in ranking["rows"]]==[8,4]
        db.close()
    seal_group.ROOMS.clear();arcade_lobby.SEAL_MEMBERS.clear()
    try:asyncio.run(scenario())
    finally:seal_group.ROOMS.clear();arcade_lobby.SEAL_MEMBERS.clear()


def test_delivered_mini_app_assets_and_entry_buttons():
    for route in ("/seal/","/seal/main.js","/seal/style.css","/seal/scene.js","/seal/engine.js","/seal/water.webp","/seal/ice.webp"):
        file,ctype=student_web.ASSETS[route]
        assert (student_web.BASE/file).stat().st_size>100
    home=(student_web.BASE/"arcade_lobby.html").read_text()
    assert 'data-game="seal_create"' in home and 'data-game="seal_open"' in home
