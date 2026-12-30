"""Integration through the actual dispatcher and SQLite; no Telegram network."""
import asyncio
import os
import subprocess
import sys
from pathlib import Path
def test_real_entry(tmp_path):
    env=dict(os.environ,OWNER_ID="100",BOT_TOKEN="12345:testtoken",DB_PATH=str(tmp_path/"bot.sqlite"))
    for key in list(env):
        if key.lower().endswith("_proxy"):env.pop(key)
    r=subprocess.run([sys.executable,"-c",SCRIPT],env=env,cwd=Path(__file__).parent,
                     capture_output=True,text=True,timeout=45)
    assert r.returncode==0,r.stdout+r.stderr
SCRIPT=r"""
import asyncio
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
from telegram.constants import ChatType
import bot as b
import arcade_v3 as a
from test_hazzer import Bot,user,dm_update
from telegram.ext import Application,CommandHandler
h=a.hazzer
cid=-100227
b.db.execute("INSERT INTO external_group_control(chat_id,title,is_external,added_by,created_at,updated_at) VALUES(?,?,?,?,?,?)",(cid,"test",1,100,b.now(),b.now()))
b.db.commit()
b.arcade_admin_access.observe(b.db,cid,"administrator")
b.game_set_state(cid,100,enabled=True)
assert b.game_enabled(cid)
bot=Bot()
chat=NS(id=cid,type=ChatType.SUPERGROUP)
def up(uid,text="/hazzer",data=None,mid=0):
    u=user(uid);u.username=None;u.first_name=u.full_name;u.last_name=None
    q=NS(data=data,message=NS(message_id=mid),from_user=u,answer=AsyncMock()) if data else None
    return NS(effective_chat=chat,effective_user=u,callback_query=q,effective_message=NS(text=text,reply_text=AsyncMock()))
async def scenario():
    a.live.bind(a,bot)
    context=NS(bot=bot,args=[])
    await b.game_command(up(1),context)
    s=h.SESSIONS[cid]
    assert s["phase"]=="waiting" and "طريقة اللعب" in bot.sent[-1]["text"]
    await b.callback(up(2,data=f"ax:hz:{s['id']}:join",mid=s["mid"]),context)
    assert s["phase"]=="waiting" and "deadline" not in s
    for uid in (1,2,3):
        private=dm_update(uid)
        private.effective_user.username=None
        private.effective_user.first_name=private.effective_user.full_name
        private.effective_user.last_name=None
        await b.start(private,NS(bot=bot,args=["hz_"+s["id"]]))
    assert s["phase"]=="playing" and s["victim"] in (1,2,3)
    victim=s["victim"]
    private=dm_update(victim)
    private.effective_user.username=None
    private.effective_user.first_name=private.effective_user.full_name
    private.effective_user.last_name=None
    await b.start(private,NS(bot=bot,args=["hz_"+s["id"]]))
    assert any(k[0]==victim for k in h.PROMPTS)
    key=next(k for k in h.PROMPTS if k[0]==victim)
    answer=dm_update(victim,NS(message_id=key[1]),s["target"])
    assert await h.private_input(answer,context)
    assert b.game_points_total(cid,victim)==8
    s["next_at"]=0
    await h.tick(bot)
    loser=s["victim"]
    for word in ("تلسكوب","برغي","مسمار"):
        assert word!=s["target"]
        await h.prompt(s,user(loser))
        key=next(k for k in h.PROMPTS if k[0]==loser)
        assert await h.private_input(dm_update(loser,NS(message_id=key[1]),word),context)
    assert h.active_mute(cid,loser)>179
    assert b.game_points_total(cid,loser)==4
    assert b.db.execute("SELECT count(*) FROM tg_arcade_v4_mutes").fetchone()[0]==0
    assert b.db.execute("SELECT count(*) FROM member_violations").fetchone()[0]==0
    b.game_set_state(cid,100,enabled=False)
    assert cid not in h.SESSIONS
    b.game_set_state(cid,100,enabled=True)
    key=a.lounge.link_key(cid,b.TOKEN)
    other=next(u for u in range(3,6) if not h.active_mute(cid,u))
    value=await a.lounge.dispatch(a,bot,other,{"group":key,"action":"hazzer"},b.TOKEN,a.live.Denied)
    assert value["hazzerInvite"].startswith("https://t.me/test_hazzer_bot?start=hz_")
    assert h.SESSIONS[cid]["starter"]==other
    assert b.db.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
asyncio.run(scenario())
def no_poll(self,**kw):
    commands={c for handlers in self.handlers.values() for hh in handlers if isinstance(hh,CommandHandler) for c in hh.commands}
    assert "hazzer" in commands
    assert any(hh.callback.__name__=="hazzer_private_input" for hh in self.handlers[-21])
Application.run_polling=no_poll
b.start_health_server=lambda:None
b.main()
"""
