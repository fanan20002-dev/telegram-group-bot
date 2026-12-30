import asyncio
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch
import arcade_group as group
import arcade_extra as extra

class Bot:
    def __init__(self, links=True):
        self.sent=[]
        self.links=links
        self.edit_message_text=AsyncMock()
        self.edit_message_caption=AsyncMock()
    async def send_message(self, **kw):
        self.sent.append(kw)
        return NS(message_id=len(self.sent),link=f"https://t.me/c/7/{len(self.sent)}" if self.links else None)

def update(chat,uid,data="",mid=0):
    user=NS(id=uid,is_bot=False,full_name=f"لاعب {uid}")
    q=NS(answer=AsyncMock(),message=NS(message_id=mid),edit_message_text=AsyncMock())
    return NS(effective_chat=chat,effective_user=user,callback_query=q)

async def scenario():
    app=NS(valid=AsyncMock(side_effect=lambda bot, chat, user:user.id!=6), enabled=lambda x:True,
        groupchat=lambda c:True, million=NS(SESSIONS={}), uidname=lambda u:u.full_name, label=lambda k:k,
        say=AsyncMock(), group=group)
    group.A=extra.A=app
    chat=NS(id=-1007,type="supergroup")
    bot=Bot()
    ctx=NS(bot=bot)
    await group.start(update(chat,1),ctx,"quiz")
    s=group.SESSIONS[chat.id]
    assert s["phase"]=="waiting" and 239<s["deadline"]-group.time.monotonic()<=240
    assert all(m["chat_id"]==chat.id for m in bot.sent)
    assert "أربع دقائق" in bot.sent[0]["text"] and "أربع دقائق" in bot.sent[1]["text"]
    assert bot.sent[1]["reply_markup"].inline_keyboard[0][0].url=="https://t.me/c/7/1"
    parts=["ax","g",s["token"],"join"]
    for uid,mid in ((1,s["mid"]),(6,s["mid"]),(5,999)):
        await group.callback(update(chat,uid,mid=mid),ctx,parts)
        assert s["phase"]=="waiting"
    with patch.object(group,"show_question",new_callable=AsyncMock) as show:
        await group.callback(update(chat,5,mid=s["mid"]),ctx,parts)
        await group.callback(update(chat,2,mid=s["mid"]),ctx,parts)
        show.assert_awaited_once_with(s)
        assert s["phase"]=="starting" and chat.id not in group.TIMERS
    group.drop(chat.id)
    await group.start(update(chat,1),ctx,"quiz")
    s=group.SESSIONS[chat.id]
    item=NS(kind="choice",prompt="ما العاصمة؟",answer="الرياض",wrong=["جدة"],visual=None)
    with patch.object(group,"draw_question",return_value=item):
        await group.callback(update(chat,2,mid=s["mid"]),ctx,["ax","g",s["token"],"join"])
    assert s["phase"]=="open" and 59<s["deadline"]-group.time.monotonic()<=60
    assert item.prompt in bot.sent[-1]["text"]
    group.drop(chat.id)
    await group.start(update(chat,1),ctx,"riddle")
    s=group.SESSIONS[chat.id]
    s["deadline"]=group.time.monotonic()-1
    await group.callback(update(chat,2,mid=s["mid"]),ctx,["ax","g",s["token"],"join"])
    assert s["phase"]=="waiting"
    await group.waiting_finish(s)
    assert chat.id not in group.SESSIONS
    await group.start(update(chat,1),ctx,"dice")
    s=group.SESSIONS[chat.id]
    assert s["phase"]=="waiting" and 239<s["deadline"]-group.time.monotonic()<=240
    await group.callback(update(chat,2,mid=s["mid"]),ctx,["ax","g",s["token"],"join"])
    assert s["phase"]=="native" and 29<s["deadline"]-group.time.monotonic()<=30
    assert not s["rolls"]
    await group.callback(update(chat,2,mid=s["mid"]),ctx,["ax","g",s["token"],"roll"])
    assert len(s["rolls"])==1
    s["deadline"]=group.time.monotonic()-1
    await group.callback(update(chat,3,mid=s["mid"]),ctx,["ax","g",s["token"],"roll"])
    assert len(s["rolls"])==1
    group.drop(chat.id)
    await extra.snake_start(update(chat,1),ctx)
    s=extra.SNAKES[(chat.id,0)]
    assert s["waiting"] and 239<s["deadline"]-group.time.monotonic()<=240
    move=["ax","n",s["id"],"0","r"]
    await extra.snake_callback(update(chat,2,mid=s["mid"]),ctx,move)
    assert s["step"]==0
    join=["ax","n",s["id"],"wait","join"]
    await extra.snake_callback(update(chat,1,mid=s["mid"]),ctx,join)
    assert s["waiting"]
    await extra.snake_callback(update(chat,2,mid=s["mid"]),ctx,join)
    assert not s["waiting"]
    await extra.snake_callback(update(chat,2,mid=s["mid"]),ctx,["ax","n",s["id"],"stop","end"])
    assert (chat.id,0) in extra.SNAKES
    await extra.snake_callback(update(chat,1,mid=s["mid"]),ctx,["ax","n",s["id"],"stop","end"])
    assert (chat.id,0) not in extra.SNAKES
    await extra.baloot_start(update(chat,1),ctx)
    m=extra.BALLOTS[chat.id]
    deadline=m["join_deadline"]
    assert 239<deadline-group.time.monotonic()<=240
    timer=extra.BALLOT_TIMERS[chat.id]
    for uid in (2,3,4):
        await extra.baloot_callback(update(chat,uid,mid=m["mid"]),ctx,extra.baloot_key(m,"join").split(":"))
        if uid<4:assert extra.BALLOT_TIMERS[chat.id] is timer and m["join_deadline"]==deadline
    assert m["phase"]=="bid" and m["players"]==[1,2,3,4]
    extra.baloot_remove(m)
    basic=Bot(links=False)
    await group.start(update(chat,1),NS(bot=basic),"quiz")
    assert len(basic.sent)==1 and basic.sent[0]["reply_markup"].inline_keyboard
    group.drop(chat.id)

def test_legacy_join_wait():
    asyncio.run(scenario())

if __name__=="__main__":
    test_legacy_join_wait()
    print("PASS waiting/authorization/expiry: group quizzes, Snake, dice, Baloot, basic groups")


def test_group_wait_does_not_change_private_duration():
    import arena_waiting
    assert arena_waiting.duration({"cid": -100}, 60) == 240
    assert arena_waiting.duration({"cid": 100}, 60) == 60
