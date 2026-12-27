import asyncio
import sqlite3
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

import arcade_extra as extra
import arcade_group as group
import arcade_v3 as v3
from test_legacy_join_wait import Bot, update


async def scenario():
    db=sqlite3.connect(":memory:")
    db.execute("CREATE TABLE scores (cid, event, uid, game, points, won, UNIQUE(cid,event,uid))")
    def record(cid,event,uid,name,game,points,won):
        db.execute("INSERT OR IGNORE INTO scores VALUES(?,?,?,?,?,?)",(cid,event,uid,game,points,won))
    def results(game,event):
        return db.execute("SELECT uid,points,won FROM scores WHERE game=? AND event=? ORDER BY uid",(game,event)).fetchall()
    bot=Bot()
    app=NS(enabled=lambda cid:True,uidname=lambda user:user.full_name,label=lambda k:k,
        groupchat=lambda c:True,valid=AsyncMock(return_value=True),group=group)
    core={"GAME_LABELS":{"xo":"إكس أو"},"game_record":record,"game_points_total":lambda cid,uid:55 if uid==1 else 5}
    chat=NS(id=-10049,type="supergroup")
    ctx=NS(bot=bot)
    with patch.object(group,"CORE",core),patch.object(group,"A",app),patch.object(extra,"CORE",core),patch.object(extra,"A",app),patch.object(v3,"CORE",core):
        assert extra.title(extra.total(chat.id,2))=="بدون لقب"
        assert extra.title(49)=="بدون لقب" and "مبتدئ" in extra.title(extra.total(chat.id,1))
        assert extra.next_title(50)[0]==100
        s=group.fresh_state(update(chat,1),ctx,"quiz");group.SESSIONS[chat.id]=s
        s.update(phase="open",deadline=float("inf"),item=NS(answer="الرياض"))
        with patch.object(group,"advance",new_callable=AsyncMock):
            assert await group.award(s,update(chat,1).effective_user,True)
            assert s["scores"]=={1:3}
            assert not db.execute("SELECT * FROM scores").fetchall()
        s["scores"][2]=1;s["names"][2]="المتسابق الآخر"
        await group.finish(s,"انتهت",completed_quiz=True)
        await group.finish(s,"انتهت",completed_quiz=True)
        assert results("quiz","group-result:"+s["id"])==[(1,3,1),(2,-1,0)]
        for internal,final,expected in [({1:3,2:3},True,[(1,0,0),(2,0,0)]),({1:3,2:1},False,[]),({1:3},True,[])]:
            s=group.fresh_state(update(chat,1),ctx,"quiz");group.SESSIONS[chat.id]=s
            s["scores"]=internal
            await group.finish(s,"انتهت",completed_quiz=final)
            assert results("quiz","group-result:"+s["id"])==expected
        # Native result preserves the original order-based roll tie-break.
        s=group.fresh_state(update(chat,1),ctx,"dice");group.SESSIONS[chat.id]=s
        s.update(phase="native",rolls={2:6,1:6},names={1:"الأول",2:"الثاني"})
        await group.native_finish(s)
        assert results("dice","native-result:"+s["id"])==[(1,-1,0),(2,3,1)]
        # Winner, withdrawal outcome, and draw share the same XO accounting path.
        for match_id,winner,expected in [("win",1,[(1,3,1),(2,-1,0)]),
                                          ("withdraw",2,[(1,-1,0),(2,3,1)]),
                                          ("draw",None,[(1,0,0),(2,0,0)])]:
            m={"cid":chat.id,"a":1,"b":2,"id":match_id,"kind":"xo",
               "names":{1:"الأول",2:"الثاني"},"points":{}}
            v3.MATCHES[chat.id]=m
            with patch.object(v3,"finish",new_callable=AsyncMock),patch.object(v3,"match_record"):
                await v3.board_finish(m,"تم",winner)
                await v3.board_finish(m,"تم",winner)
            assert results("xo",match_id)==expected
        v3.MATCHES.pop(chat.id,None)
        # Cooperative Snake: collecting alone adds no leaderboard points.
        sn=extra.snake_state(chat.id,1,"الأول");sn.update(waiting=False,mid=18,food=(4,4))
        extra.SNAKES[(chat.id,0)]=sn
        await extra.snake_callback(update(chat,1,mid=sn["mid"]),ctx,["ax","n",sn["id"],"0","r"])
        assert sn["scores"]=={1:3} and results("snake","snake-result:"+sn["id"])==[]
        sn.update(body=[(0,0),(0,1),(0,2)],dir="u")
        await extra.snake_callback(update(chat,2,mid=sn["mid"]),ctx,["ax","n",sn["id"],"1","u"])
        assert results("snake","snake-result:"+sn["id"])==[(2,-1,0)]
    db.close()


def test_native_outcomes():
    asyncio.run(scenario())


if __name__=="__main__":
    test_native_outcomes()
    print("PASS native end-of-round scoring, old quiz gameplay points, XO loss/draw, Snake and title threshold")
