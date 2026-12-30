import asyncio
import sqlite3
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
import pytest
import hazzer as h
from hazzer_words import WORDS, CATEGORIES, normalize, correct, leaks, single_word

class Bot:
    username="test_hazzer_bot"
    id=9999
    def __init__(self):
        self.sent=[]
        self.edited=[]
        self.members=set(range(1,10))
    async def send_message(self,**kw):
        self.sent.append(kw)
        return NS(message_id=len(self.sent),text=kw["text"],from_user=NS(id=self.id))
    async def edit_message_text(self,**kw):
        self.edited.append(kw)
    async def get_chat_member(self,chat_id,user_id):
        return NS(user=NS(id=user_id,is_bot=False),status="member" if user_id in self.members else "left")

def user(uid):return NS(id=uid,is_bot=False,full_name=f"لاعب {uid}")
def group_update(chat,uid):
    return NS(effective_chat=chat,effective_user=user(uid),callback_query=NS(answer=AsyncMock()),effective_message=NS(reply_text=AsyncMock()))
def dm_update(uid,ref=None,text=""):
    return NS(effective_user=user(uid),effective_chat=NS(id=uid,type="private"),
              effective_message=NS(reply_to_message=ref,text=text,reply_text=AsyncMock()))

@pytest.fixture
def env(monkeypatch):
    db=sqlite3.connect(":memory:")
    db.executescript("""CREATE TABLE tg_arcade_game_users(chat_id INTEGER,game TEXT,user_id INTEGER,PRIMARY KEY(chat_id,game,user_id));
                       CREATE TABLE tg_arcade_unique_players(user_id INTEGER PRIMARY KEY)""")
    score=[]
    bot=Bot()
    chat=NS(id=-100123,type="supergroup")
    clock=NS(now=1000.0,wall=20000.0)
    monkeypatch.setattr(h,"time",NS(time=lambda:clock.wall,monotonic=lambda:clock.now))
    monkeypatch.setattr(h,"SESSIONS",{})
    monkeypatch.setattr(h,"PROMPTS",{})
    monkeypatch.setattr(h,"NOTICE_RETRY",{})
    allowed=NS(enabled=True)
    a=NS(enabled=lambda cid:allowed.enabled,uidname=lambda u:u.full_name,
         valid=AsyncMock(side_effect=lambda bot,chat,u:u.id in bot.members),
         live=NS(muted=lambda cid,uid:False),group=NS(SESSIONS={}),million=NS(SESSIONS={}),MATCHES={},
         groupchat=lambda c:c.type=="supergroup",say=AsyncMock())
    core={"GAME_LABELS":{},"db":db,"game_record":lambda *args:score.append(args),
          "game_can_manage_live":AsyncMock(return_value=False)}
    h.install(a,core)
    yield NS(db=db,bot=bot,chat=chat,ctx=NS(bot=bot),score=score,clock=clock,allowed=allowed)
    db.close()

async def start(env,players=2):
    s=await h.start_match(env.bot,env.chat,user(1))
    assert s["phase"]=="waiting"
    assert s["join_deadline"]-env.clock.now==240
    s["deck"]=[*s["deck"][:-1],("طبيعة وفضاء","بركان")]
    for uid in range(1,players+1):
        await h.launch(dm_update(uid),env.ctx,s["id"])
    if players==2:
        await h.callback(group_update(env.chat,1),env.ctx,["ax","hz",s["id"],"begin"])
    return s

async def input_text(env,s,uid,text):
    await h.prompt(s,user(uid))
    (key, binding)=next((k,v) for k,v in h.PROMPTS.items() if k[0]==uid and v[0] is s)
    up=dm_update(uid,NS(message_id=key[1]),text)
    assert await h.private_input(up,env.ctx)
    return up

def test_bank():
    assert len(WORDS)==240
    assert set(len(v.split()) for v in CATEGORIES.values())=={30}
    assert len({normalize(w) for _,w in WORDS})==240
    assert all(single_word(w) for _,w in WORDS)
    assert correct("اَلْبُرْكان","بركان")
    assert correct("ارنب","أرنب")
    assert not single_word("هو بركان") and not single_word("123") and not single_word(" volcano")
    assert leaks("ب ر ك ا ن","بركان") and leaks("البركان","بركان")
    assert not leaks("جبل يقذف الصهارة","بركان")
    assert not leaks("مطرقة للنجار","مطر")
    assert leaks("في البركان","بركان") and leaks("وبركانه","بركان")
    assert leaks("ب، ر، ك، ا، ن","بركان") and leaks("بر كان","بركان")
    assert leaks("للبركان","بركان")

@pytest.mark.asyncio
async def test_group_lobby_and_max_players(env):
    s=await start(env,4)
    assert len(s["players"])==4 and s["phase"]=="playing" and s["round"]==1
    assert await h.join(s,user(5))
    assert len(s["players"])==4
    assert "طريقة اللعب" in env.bot.sent[0]["text"]
    assert any("ضحية الجولة" in x["text"] for x in env.bot.sent if x["chat_id"]==s["cid"])
    assert "بركان" not in "\n".join(x["text"] for x in env.bot.sent+env.bot.edited if x["chat_id"]==s["cid"])
    assert env.db.execute("SELECT count(*) FROM tg_arcade_game_users").fetchone()[0]==4
    assert s["victim"] in s["players"]

@pytest.mark.asyncio
async def test_private_secret_and_hint(env):
    s=await start(env)
    victim=s["victim"];helper=next(u for u in s["players"] if u!=victim)
    for uid in (victim,helper,8):
        up=group_update(env.chat,uid)
        await h.callback(up,env.ctx,["ax","hz",s["id"],"secret"])
        reply=up.callback_query.answer.await_args.args[0]
        assert ("بركان" in reply)==(uid==helper)
    await h.prompt(s,user(victim))
    assert "بركان" not in env.bot.sent[-1]["text"]
    await h.prompt(s,user(helper))
    assert "بركان" in env.bot.sent[-1]["text"]
    await input_text(env,s,helper,"ب ر ك ا ن")
    assert s["hints"]==[]
    await input_text(env,s,helper,"جبل يقذف الصهارة")
    assert len(s["hints"])==1
    await input_text(env,s,helper,"جبل يقذف الصهارة")
    assert len(s["hints"])==1
    assert all("بركان" not in x["text"] for x in env.bot.sent+env.bot.edited if x["chat_id"]==s["cid"])

@pytest.mark.asyncio
async def test_three_attempts_mute_and_unmute(env):
    s=await start(env)
    v=s["victim"]
    await input_text(env,s,v,"هذا جبل")
    assert s["attempts"]==0
    await input_text(env,s,v,"جبل")
    await input_text(env,s,v,"جبل")
    await input_text(env,s,v,"الجبل")
    assert s["attempts"]==1
    await input_text(env,s,v,"نهر")
    assert s["attempts"]==2
    await input_text(env,s,v,"بحر")
    assert s["attempts"]==3 and s["phase"]=="between"
    assert h.active_mute(s["cid"],v)==180
    assert env.score[-1][-2:]==(-1,False)
    assert any("تم كتم الضحية" in x["text"] for x in env.bot.sent)
    env.clock.now+=4;env.clock.wall+=4
    await h.tick(env.bot);assert s["phase"]=="paused"
    env.clock.now+=175;env.clock.wall+=175
    await h.tick(env.bot);assert h.active_mute(s["cid"],v)==1
    assert not any("تم فك الكتم" in x["text"] for x in env.bot.sent)
    env.clock.now+=1;env.clock.wall+=1
    await h.tick(env.bot);assert h.active_mute(s["cid"],v)==0 and s["phase"]=="playing"
    assert s["victim"]!=v
    assert sum("تم فك الكتم" in x["text"] for x in env.bot.sent)==1
    await h.tick(env.bot)
    assert sum("تم فك الكتم" in x["text"] for x in env.bot.sent)==1
    assert env.db.execute("SELECT count(*) FROM tg_hazzer_cooldowns").fetchone()[0]==0

@pytest.mark.asyncio
async def test_correct_and_stale_replies(env):
    s=await start(env,3);v=s["victim"]
    await h.prompt(s,user(v))
    key=next(k for k in h.PROMPTS if k[0]==v)
    ref=NS(message_id=key[1],from_user=NS(id=env.bot.id),text=h.LABEL+" | الجولة 1")
    up=dm_update(v,ref,"البركان")
    assert await h.private_input(up,env.ctx)
    assert s["phase"]=="between" and h.active_mute(s["cid"],v)==0
    assert env.score[-1][-2:]==(3,True)
    assert await h.private_input(up,env.ctx)
    assert len(env.score)==1
    env.clock.now+=4
    await h.tick(env.bot)
    assert s["victim"]!=v
    assert await h.private_input(up,env.ctx)
    assert s["attempts"]==0

@pytest.mark.asyncio
async def test_expired_invite_and_timeout(env):
    s=await start(env,1)
    env.clock.now+=240
    assert await h.join(s,user(2))
    await h.tick(env.bot)
    assert s["cid"] not in h.SESSIONS
    s=await start(env)
    env.clock.now+=90
    await h.tick(env.bot)
    assert s["phase"]=="between" and not env.score
    assert not h.active_mute(s["cid"],s["victim"])

@pytest.mark.asyncio
async def test_restart_cooldown_and_guest(env):
    s=await start(env);v=s["victim"]
    h.suspend(s,v)
    h.drop(s["cid"])
    env.clock.wall+=180
    await h.tick(env.bot)
    assert any("تم فك الكتم" in m["text"] for m in env.bot.sent)
    s=await start(env)
    guest=11
    assert await h.allowed(s,user(guest),shared=True)
    assert not await h.allowed(s,user(guest))
    assert h.lookup(s["id"]) is s and h.lookup("fake") is None
    await h.launch(dm_update(guest),env.ctx,s["id"])
    assert guest in s["guests"] and guest in s["players"]
    assert h.active_mute(-100999,v)==0

@pytest.mark.asyncio
async def test_disabled_game_and_stop_rights(env):
    s=await start(env)
    up=group_update(env.chat,2)
    await h.callback(up,env.ctx,["ax","hz",s["id"],"stop"])
    assert h.current(s)
    await h.callback(group_update(env.chat,1),env.ctx,["ax","hz",s["id"],"stop"])
    assert not h.current(s)
    s=await start(env)
    env.allowed.enabled=False
    await h.tick(env.bot)
    assert s["cid"] not in h.SESSIONS

@pytest.mark.asyncio
async def test_full_match_ten_rounds_and_rotation(env):
    s=await start(env,4)
    victims=[];targets=[]
    for rnd in range(1,11):
        assert s["phase"]=="playing" and s["round"]==rnd
        victims.append(s["victim"]);targets.append(s["target"])
        await input_text(env,s,s["victim"],s["target"])
        assert s["phase"]=="between"
        env.clock.now+=4;env.clock.wall+=4
        await h.tick(env.bot)
    assert len(set(targets))==10
    assert len(set(victims[0:4]))==4 and len(set(victims[4:8]))==4
    assert s["cid"] not in h.SESSIONS and len(env.score)==10
    assert all(x[-2:]==(3,True) for x in env.score)


@pytest.mark.asyncio
async def test_three_ready_auto_start_and_fourth_late(env):
    s=await h.start_match(env.bot,env.chat,user(1))
    await h.join(s,user(2))
    await h.join(s,user(3))
    assert s["phase"]=="waiting" and "deadline" not in s
    for uid in (1,2):
        await h.launch(dm_update(uid),env.ctx,s["id"])
        assert s["phase"]=="waiting"
    env.clock.now+=80
    await h.launch(dm_update(3),env.ctx,s["id"])
    assert s["phase"]=="playing" and len(h.eligible(s))==3
    assert s["deadline"]==env.clock.now+90
    victim=s["victim"];stamp=s["round_token"]
    await h.launch(dm_update(4),env.ctx,s["id"])
    assert len(h.eligible(s))==4 and s["victim"]==victim and s["round_token"]==stamp
    assert s["deadline"]==env.clock.now+90
    assert await h.join(s,user(5))
    assert env.db.execute("SELECT count(*) FROM tg_arcade_game_users").fetchone()[0]==4

@pytest.mark.asyncio
async def test_two_ready_auto_at_invite_expiry(env):
    s=await h.start_match(env.bot,env.chat,user(1))
    for uid in (1,2):
        await h.launch(dm_update(uid),env.ctx,s["id"])
    assert s["phase"]=="waiting"
    await h.callback(group_update(env.chat,2),env.ctx,["ax","hz",s["id"],"begin"])
    assert s["phase"]=="waiting"
    env.clock.now+=240
    await h.tick(env.bot)
    assert s["phase"]=="playing" and s["deadline"]==env.clock.now+90
    assert await h.join(s,user(3))

@pytest.mark.asyncio
async def test_three_players_continue_during_mute(env):
    s=await start(env,3);v=s["victim"]
    for word in ("جبل","نهر","بحر"):
        await input_text(env,s,v,word)
    env.clock.now+=4;env.clock.wall+=4
    await h.tick(env.bot)
    assert s["phase"]=="playing" and s["victim"]!=v
    assert len(h.eligible(s))==2 and h.active_mute(s["cid"],v)>0

@pytest.mark.asyncio
async def test_round_clock_after_delivery(env,monkeypatch):
    original=env.bot.send_message
    async def slow_send(**kw):
        env.clock.now+=2
        return await original(**kw)
    monkeypatch.setattr(env.bot,"send_message",slow_send)
    s=await start(env,3)
    assert s["deadline"]-env.clock.now==90

@pytest.mark.asyncio
async def test_unready_seat_never_receives_secret(env):
    s=await start(env,3)
    await h.join(s,user(4))
    up=group_update(env.chat,4)
    await h.callback(up,env.ctx,["ax","hz",s["id"],"secret"])
    assert s["target"] not in up.callback_query.answer.await_args.args[0]
    assert 4 not in h.eligible(s)
