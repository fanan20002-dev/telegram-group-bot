import sqlite3
from contextlib import closing
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch
import asyncio
import ast
from pathlib import Path
import pytest

import arcade_extra
import arcade_live
import arcade_season as season


def test_new_season_starts_at_five_and_archives_previous_points():
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript("""
            CREATE TABLE tg_arcade_v2_score_events(chat_id,user_id,points);
            INSERT INTO tg_arcade_v2_score_events VALUES(-10,12,500);
            CREATE TABLE farm_yards(cid,uid,state);
            INSERT INTO farm_yards VALUES(-10,12,'{"coins":3200}');
        """)
        season.install(db)
        assert season.total(db,-10,12)==5
        assert season.rankings(db,-10)==[]
        assert season.record(db,-10,"match",12,"winner","pool",3,"2026-12-28")
        assert not season.record(db,-10,"match",12,"winner","pool",3,"2026-12-28")
        assert season.record(db,-10,"match",13,"other","pool",-1,"2026-12-28")
        assert season.record(db,-10,"other",13,"other","xo",3,"2026-12-28")
        assert season.total(db,-10,13,"pool")==4
        assert season.total(db,-10,13)==7
        assert not season.record(db,12,"private",12,"winner","pool",3,"2026-12-28")
        season.install(db)
        assert season.total(db,-10,12)==8
        assert db.execute("SELECT points FROM tg_arcade_v2_score_events").fetchone()[0]==500
        assert db.execute("SELECT state FROM farm_yards").fetchone()[0]=='{"coins":3200}'


def test_rankings_are_per_game_and_group_and_exclude_owner_without_ids():
    with closing(sqlite3.connect(":memory:")) as db:
        season.install(db)
        for n,g,u,pts in [(1,"xo",1,3),(2,"xo",2,-1),(3,"pool",2,3),(4,"xo",9,3)]:
            season.record(db,-10,str(n),u,f"player{u}",g,pts,"2026-12-28")
        season.record(db,-11,"1",2,"another chat","xo",3,"2026-12-28")
        v=season.board(db,-10,"xo",2,arcade_extra.title,excluded=9)
        assert v["mine"]=={"points":4,"title":"بدون لقب"}
        assert v["rows"]==[{"name":"player1","points":8,"wins":1,"title":"بدون لقب"},
                           {"name":"player2","points":4,"wins":0,"title":"بدون لقب"}]
        assert season.board(db,-10,"xo",9,arcade_extra.title,excluded=9)["mine"] is None
        assert arcade_extra.title(49)=="بدون لقب" and "مبتدئ" in arcade_extra.title(50)
        assert "نشيط" in arcade_extra.title(100)


def test_bot_writer_ignores_primary_owner_and_uses_season_table():
    from datetime import date
    with closing(sqlite3.connect(":memory:")) as db:
        season.install(db)
        source=ast.parse(Path("bot.py").read_text())
        methods=[node for node in source.body if isinstance(node,ast.FunctionDef)
                 and node.name in ("game_record","game_points_total","game_scores")]
        scope={"db":db,"arcade_season":season,"game_day":lambda:date(2026,12,28),
               "is_owner":lambda uid:uid==88, "OWNER_ID":88}
        exec(compile(ast.Module(body=methods,type_ignores=[]),"test-bot-season","exec"),scope)
        record=scope["game_record"]
        assert not record(-10,"win",88,"owner","pool",3,True)
        assert record(-10,"win",7,"player","pool",-1,False)
        assert scope["game_scores"](-10,game="pool")==[(7,4,1,0,"player")]


def test_room_board_verifies_membership_and_does_not_leak_to_guests_or_cpu():
    async def scenario():
        with closing(sqlite3.connect(":memory:")) as db:
            season.install(db)
            app=NS(enabled=lambda cid:True,db=lambda:db,CORE={"OWNER_ID":9},extra=arcade_extra)
            s={"cid":-10,"id":"abc","kind":"pool","host":1,"players":{1:"one",2:"two",3:"three"},"mode":"human",
               "code_reservations":{2:(0,NS(id=2),True)}}
            verify=AsyncMock()
            with patch.object(arcade_live,"A",app),patch.object(arcade_live,"ROOMS",{"abc":s}),patch.object(arcade_live,"member",verify):
                board=await arcade_live.dispatch(1,{"room":"abc","action":"leaderboard"})
                assert board["mine"]["points"]==5
                verify.assert_awaited_once_with(s,1,fresh=True)
                for uid in (2,4):
                    with pytest.raises(arcade_live.Denied):
                        await arcade_live.dispatch(uid,{"room":"abc","action":"leaderboard"})
                s["mode"]="computer"
                with pytest.raises(arcade_live.Denied):
                    await arcade_live.dispatch(1,{"room":"abc","action":"leaderboard"})
    asyncio.run(scenario())
