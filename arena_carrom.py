"""Server-authoritative Carrom: 2-player, doubles and practice rooms."""
import asyncio
import arena_waiting as waiting
import logging
import math
import random
import secrets
import time
from types import SimpleNamespace

import arcade_live as live
import arena_carrom_physics as phys

GAME = "carrom"
LABEL = "🎯 الكيرم"
CPU = -1
TURN = 60
BOARD_LIMIT = 8
TARGET = 25
ROOM_WAIT = 120
PAUSE_LIMIT = 120
SESSIONS = {}
WATCH_CAP = 120
WATCH_IDLE = 120
SIM_GATE = asyncio.Semaphore(2)
LOG = logging.getLogger("groupbot.carrom")


def is_live(A, s):
    return SESSIONS.get(s["cid"]) is s and A.enabled(s["cid"])


def cancel_timer(s):
    timer = s.pop("timer", None)
    if timer and timer is not asyncio.current_task() and not timer.done():
        timer.cancel()


def arm(A, s, delay, fn):
    cancel_timer(s)
    stamp = s["rev"]
    s["deadline"] = time.monotonic() + delay

    async def run():
        try:
            await asyncio.sleep(delay)
            if is_live(A, s) and s["rev"] == stamp:
                await fn(A, s)
        except asyncio.CancelledError:
            pass
        except Exception:
            LOG.exception("Carrom room worker failed")
            drop(A, s["cid"])

    s["timer"] = asyncio.create_task(run())


def watching(s,uid):
    return uid in s.get("watchers",{}) and uid not in s.get("departed",())


def watch_room(key):
    if not isinstance(key,str) or len(key)!=24:
        return None
    return next((s for s in SESSIONS.values() if s["cid"]<0 and s["mode"] is not None and s.get("entryOpen",True)
                 and secrets.compare_digest(s["watchKey"],key)),None)


def admit_watch(s,user,guest):
    if user.id in s.get("departed",()) or user.is_bot or (not s.get("entryOpen",True) and user.id not in s["players"] and not watching(s,user.id)):
        return False
    entries=s["watchers"]
    now=time.monotonic()
    for uid,item in tuple(entries.items()):
        if uid not in s["players"] and now-item["seen"]>WATCH_IDLE:
            entries.pop(uid,None)
    if user.id not in entries and len(entries)>=WATCH_CAP and user.id not in s["players"]:
        return False
    entries[user.id]=dict(user=user,guest=guest,verified=now,seen=now)
    return True


async def watch_member(s,uid):
    item=s.get("watchers",{}).get(uid)
    if not item:
        return None
    now=time.monotonic()
    if now-item["seen"]>WATCH_IDLE and uid not in s["players"]:
        s["watchers"].pop(uid,None)
        return None
    if now-item["verified"]>=40:
        status=await asyncio.wait_for(s["bot"].get_chat_member(s["cid"],uid),4)
        allowed=status.status in ("creator","administrator","member","left") or (
            status.status=="restricted" and status.is_member and status.can_send_messages)
        if status.user.id!=uid or status.user.is_bot or not allowed:
            s["watchers"].pop(uid,None)
            raise live.Denied("المشاهدة غير متاحة لهذا الحساب.")
        item.update(user=status.user,guest=status.status=="left",verified=now)
    item["seen"]=now
    return item["user"]


def allowed(s, uid):
    return uid in s["players"] or ("ended" not in s and (watching(s,uid) or
           uid > 0 and s["phase"] == "lobby" and s.get("entryOpen",True) and uid not in s.get("departed", ())))

def build(A, bot, cid, user, previous=None):
    s = dict(id=secrets.token_hex(9), cid=cid, bot=bot, chat=SimpleNamespace(id=cid,type="supergroup"),
             host=user.id, players={user.id:A.uidname(user)}, seats={user.id:0},
             mode="human" if cid<0 else None, size=2, rev=1, shotSeq=0, phase="lobby", turn=user.id, boardNo=1,
             totals=[0,0], whiteTeam=0, balls={}, pending=None, owner=None, debts=(0,0), result=None,
             shared=False, mid=None, entryOpen=True, watchKey=secrets.token_hex(12), watchers={}, note="بانتظار اكتمال المقاعد." if cid<0 else "اختر فردي، زوجي، أو تمرين ضد الكمبيوتر.", replay_from=previous)
    SESSIONS[cid]=s
    live.invitation(s,GAME)
    arm(A,s,waiting.duration(s,ROOM_WAIT),lobby_expired)
    return s


async def invite(s):
    sent=await s["bot"].send_message(chat_id=s["cid"],
        text=f"🎯 تحدي الكيرم · {waiting.WAITING_TITLE}\nافتح اللوح للانضمام خلال أربع دقائق. اللعب فردي أو زوجي.",
        reply_markup=live.invitation_markup(s,GAME))
    s["mid"]=sent.message_id
    s["shared"]=True


async def start(A,update,context):
    chat,user=update.effective_chat,update.effective_user
    if not A.groupchat(chat) or not await A.valid(context.bot,chat,user):
        return await A.say(update,"الكيرم متاح للأعضاء المسموح لهم داخل القروبات المفعّلة.")
    if chat.id in SESSIONS:
        return await A.say(update,"هناك لوح كيرم مفتوح. انضم من الدعوة الموجودة في القروب.")
    s=build(A,context.bot,chat.id,user)
    if update.callback_query:
        await update.callback_query.answer()
    try:
        await invite(s)
    except Exception:
        drop(A,chat.id)
        raise
    return s


def seats(s):
    return sorted(s["players"],key=s["seats"].__getitem__)


def team(s,uid):
    n=s["seats"].get(uid)
    return None if n is None else (n%2 if s["size"]==4 else int(n==2))


def colour(s,uid):
    value=team(s,uid)
    return None if value is None else value ^ s["whiteTeam"]


def add_player(s,user_id,name):
    options=list(range(4)) if s["size"]==4 else [0,2]
    taken=set(s["seats"].values())
    slot=next((i for i in options if i not in taken),None)
    if slot is None or user_id in s["players"]:
        return False
    s["players"][user_id]=name
    s["seats"][user_id]=slot
    return True


def room_view(s,uid,seen=None):
    state=s["phase"]
    left=max(0,s.get("pauseLeft",0) if state=="paused" else s.get("deadline",0)-time.monotonic())
    side=s["seats"].get(uid,0)
    board=s["balls"]
    begin_offset=phys.free_offset(board,side) if state=="ready" and s["turn"]==uid else None
    view=dict(kind=GAME,room=s["id"],phase=state,rev=s["rev"],shotSeq=s["shotSeq"],
        host=uid==s["host"],member=uid in s["players"],mode=s["mode"],capacity=s["size"],
        count=len(s["players"]),turn=s["turn"]==uid,turnName=s["players"].get(s["turn"],""),
        side=side,team=colour(s,uid),offset=begin_offset,boardNo=s["boardNo"],
        roster=[dict(name=s["players"][p],side=s["seats"][p],team=colour(s,p),mine=p==uid,turn=p==s["turn"]) for p in seats(s)],
        pots=[9-sum(phys.team_of(n)==c for n in board) if board else 0 for c in (0,1)],
        totals=[s["totals"][s["whiteTeam"]^c] for c in (0,1)],
        queen="covered" if s["owner"] is not None else "pending" if s["pending"] is not None else "board",
        queenTeam=s["owner"] if s["owner"] is not None else s["pending"],
        balls=phys.frame(board),left=math.ceil(left),leftMs=round(left*1000),
        timerHuman=s["turn"]!=CPU,note=s["note"],invitePosted=s["shared"],
        canReplay=bool(s["result"] and uid in s["players"] and uid>0 and not s["watchers"].get(uid,{}).get("guest")))
    viewer=watching(s,uid) and uid not in s["players"]
    view["spectator"]=viewer
    view["entryOpen"]=s.get("entryOpen",True)
    view["spectatorCount"]=sum(w not in s["players"] and time.monotonic()-entry["seen"]<30
                               for w,entry in s["watchers"].items())
    if s["cid"]<0 and uid in s["players"] and uid>0 and s["mode"] and s.get("entryOpen",True) and "ended" not in s:
        view["shareUrl"]=f"https://t.me/{s['bot'].username}?start=arena_v{s['watchKey']}"
    if (viewer or uid in s["players"]) and state not in ("lobby","finished") and (s["mode"]!="computer" or viewer or view["spectatorCount"]):
        view["chat"]=[dict(mine=sender==uid,name=s["players"].get(sender,s.get("chatNames",{}).get(sender,"متفرّج")),
                           text=text,spectator=sender not in s["players"])
                      for sender,text in s["messages"]]
    if state=="rolling" and s.get("motion"):
        view["elapsed"]=max(0,round(time.monotonic()-s["rollingAt"],3))
        if seen!=s["shotSeq"]:
            view["motion"]=s["motion"]
    if s.get("shotAudio"):
        audio=s["shotAudio"]
        elapsed=time.monotonic()-audio["start"]
        if elapsed<audio["duration"]+2.5:
            view["shotAudio"]={k:v for k,v in audio.items() if k!="start"}
            view["shotAudio"]["elapsed"]=round(elapsed,3)
    if s["result"]:
        result=s["result"]
        view["result"]={**{k:v for k,v in result.items() if k!="team"},
                        "won":result["team"] is not None and team(s,uid)==result["team"],
                        "hasWinner":result["team"] is not None}
    return view


def begin(A,s):
    cancel_timer(s)
    order=seats(s)
    s["turn"]=order[(s["boardNo"]-1)%len(order)]
    s["whiteTeam"]=team(s,s["turn"])
    s["balls"]=phys.rack(secrets.randbits(32))
    s["owner"]=s["pending"]=None
    s["debts"]=(0,0)
    s["note"]="جهّز المضرب على الخط ثم صوّب وسدّد."
    ready(A,s)


def ready(A,s,remaining=None):
    s["phase"]="ready"
    s["rev"]+=1
    if s["turn"]==CPU:
        arm(A,s,.45,computer_turn)
    else:
        arm(A,s,TURN if remaining is None else remaining,timeout)


def advance(s):
    order=seats(s)
    s["turn"]=order[(order.index(s["turn"])+1)%len(order)]


async def timeout(A,s):
    if s["pending"] is not None:
        phys.restore_piece(s["balls"],19)
        s["pending"]=None
    advance(s)
    s["note"]="انتهى الوقت، انتقل الدور."
    ready(A,s)


async def computer_turn(A,s):
    if phys.free_offset(s["balls"],s["seats"][CPU]) is None:
        await timeout(A,s)
        return
    offset,angle,power=await asyncio.to_thread(phys.computer_shot,s["balls"],s["seats"][CPU],colour(s,CPU),secrets.randbits(32))
    if is_live(A,s) and s["phase"]=="ready" and s["turn"]==CPU:
        if offset is None:
            await timeout(A,s)
        else:
            await shoot(A,s,CPU,offset,angle,power)


def number(v,lo,hi):
    return type(v) in (int,float) and math.isfinite(v) and lo<=v<=hi


async def shoot(A,s,uid,offset,angle,power):
    if s["phase"]!="ready" or uid!=s["turn"]:
        raise live.Denied("التسديد متاح للاعب صاحب الدور فقط.")
    if uid!=CPU and time.monotonic()>=s["deadline"]:
        await timeout(A,s)
        return
    side=s["seats"][uid]
    if not (number(offset,-1,1) and number(angle,-2*math.pi,2*math.pi) and number(power,phys.MIN_POWER,1)):
        raise live.Denied("حدّد مكان المضرب واتجاه الضربة وقوتها.")
    if not phys.valid_placement(s["balls"],side,offset):
        raise live.Denied("حرّك المضرب إلى مكان فاضٍ على الخط.")
    before={n:list(xy) for n,xy in s["balls"].items()}
    remaining=max(1,s["deadline"]-time.monotonic())
    cancel_timer(s)
    s.update(phase="simulating",rev=s["rev"]+1)
    try:
        async with SIM_GATE:
            shot=await asyncio.to_thread(phys.simulate,before,side,offset,angle,power)
    except Exception:
        if is_live(A,s) and s["phase"]=="simulating":
            ready(A,s,remaining)
        raise
    if not is_live(A,s) or s["phase"]!="simulating":
        return
    c=colour(s,uid)
    try:
        result=phys.resolve(before,shot,c,queen_pending=s["pending"],queen_owner=s["owner"],debts=s["debts"])
    except Exception:
        if is_live(A,s) and s["phase"]=="simulating":
            ready(A,s,remaining)
        raise
    new_seq=s["shotSeq"]+1
    t=time.monotonic()
    pot_count=sum(n!=0 for n,_ in shot["potted"])
    s.update(phase="rolling",rev=s["rev"]+1,shotSeq=new_seq,rollingAt=t,resolved=result,
             motion={k:shot[k] for k in ("frames","events","duration")},
             shotAudio=dict(seq=new_seq,start=t,duration=shot["duration"],power=power,potted=pot_count))
    arm(A,s,shot["duration"]+.15,settle)


async def settle(A,s):
    result=s.pop("resolved")
    s.pop("motion",None)
    s.update(balls=result["balls"],pending=result["queen_pending"],owner=result["queen_owner"],
             debts=result["debts"],note=result["note"])
    if result["winner"] is not None:
        win=result["winner"]^s["whiteTeam"]
        awarded=result["points"]
        if s["totals"][win]>=22 and result["queen_owner"]==result["winner"]:
            # Queen's bonus is no longer awarded to a team already on 22 or more.
            award_used=bool(result.get("queen_bonus_applied",True))
            if award_used:
                awarded=max(0,awarded-3)
        s["totals"][win]+=awarded
        # A 25-point game or eight boards (extra board when tied) mirrors regular play.
        if max(s["totals"])>=TARGET or (s["boardNo"]>=BOARD_LIMIT and s["totals"][0]!=s["totals"][1]):
            champion=0 if s["totals"][0]>s["totals"][1] else 1
            await finish(A,s,champion,"اكتملت المباراة.")
            return
        s.update(phase="between",rev=s["rev"]+1,note=f"انتهت الجولة. نقاطها: {awarded}. الجولة التالية تبدأ الآن.")
        arm(A,s,2,next_board)
        return
    if not result["keep"]:
        advance(s)
    ready(A,s)


async def next_board(A,s):
    s["boardNo"]+=1
    begin(A,s)


async def lobby_expired(A,s):
    await finish(A,s,None,"انتهت مهلة الانضمام.")


async def pause_expired(A,s):
    await finish(A,s,None,"انتهت مهلة الإيقاف المؤقت.")


def drop(A,cid):
    s=SESSIONS.pop(cid,None)
    if not s:
        return
    cancel_timer(s)
    s.update(phase="finished",rev=s["rev"]+1,result=dict(team=None,name="",reason="أوقفت الإدارة الألعاب.",points=0))
    live.close(s,s["result"]["reason"])


async def finish(A,s,winner_team,reason):
    if SESSIONS.get(s["cid"]) is not s:
        return
    ranked=s["cid"]<0 and s["phase"]!="lobby" and s["mode"]!="computer" and len(s["players"])==s["size"]
    SESSIONS.pop(s["cid"],None)
    cancel_timer(s)
    winners=[p for p in seats(s) if team(s,p)==winner_team]
    name=" و".join(s["players"][p] for p in winners)
    points=(3 if ranked else 2) if s["mode"]!="computer" and any(p>0 for p in winners) else 0
    s.update(phase="finished",rev=s["rev"]+1,note=reason,replay_until=time.monotonic()+180,
             result=dict(team=winner_team,name=name,reason=reason,points=points))
    if ranked:
        for p in seats(s):
            if p>0:
                A.CORE["game_record"](s["cid"],"carrom:"+s["id"],p,s["players"][p],GAME,
                                      0 if winner_team is None else 3 if p in winners else -1,p in winners)
    live.close(s,reason)
    if s["mid"]:
        try:
            await s["bot"].edit_message_text(chat_id=s["cid"],message_id=s["mid"],
                text="🎯 انتهت مباراة الكيرم. "+reason+(f"\nالفائز: {name}" if name else ""))
        except Exception:
            LOG.debug("Carrom result card was unavailable")


async def leave(A,s,uid,reason):
    if uid not in s["players"]:
        return
    if s["phase"]=="lobby" and uid!=s["host"]:
        s["players"].pop(uid)
        s["seats"].pop(uid)
        s["rev"]+=1
        arm(A,s,waiting.remaining(s) if s["cid"]<0 else ROOM_WAIT,lobby_expired)
    else:
        win=1-team(s,uid) if s["phase"]!="lobby" else None
        await finish(A,s,win,reason)


async def replay(A,s,user):
    if user.id not in s["players"] or not s["result"] or time.monotonic()>=s.get("replay_until",0):
        raise live.Denied("الإعادة متاحة للاعبي المباراة بعد انتهائها.")
    new=SESSIONS.get(s["cid"])
    made=False
    if not new:
        new=build(A,s["bot"],s["cid"],user,s["id"])
        made=True
    if new.get("replay_from")!=s["id"]:
        raise live.Denied("يوجد لوح كيرم آخر مفتوح.")
    if made and new["cid"]<0:
        try:
            await invite(new)
        except Exception:
            drop(A,new["cid"])
            raise
    return {"go":new["id"],"state":room_view(new,user.id)}


async def play(A,s,user,action,body):
    uid=user.id
    if s["phase"]=="lobby" and waiting.expired(s):
        await lobby_expired(A,s)
        return room_view(s,uid,body.get("seen"))
    if action=="state":
        return room_view(s,uid,body.get("seen"))
    if action=="replay":
        if s.get("watchers",{}).get(uid,{}).get("guest"):
            raise live.Denied("رابط الضيف يتيح هذه المباراة فقط. لا يفتح مباراة جديدة.")
        return await replay(A,s,user)
    if not is_live(A,s):
        raise live.Denied("انتهت المباراة.")
    if action=="set_entry":
        if uid!=s["host"] or uid not in s["players"] or type(body.get("open")) is not bool:
            raise live.Denied("فتح وقفل الدخول من صلاحيات صاحب المباراة فقط.")
        # Room metadata is independent from the revision used by turn timers.
        s["entryOpen"]=body["open"]
        return room_view(s,uid,body.get("seen"))
    if action=="chat":
        spectator=watching(s,uid) and uid not in s["players"]
        if ((not spectator and uid not in s["players"]) or s["phase"] in ("lobby","finished")
                or (s["mode"]=="computer" and not spectator and not s["watchers"])):
            raise live.Denied("الدردشة متاحة للاعبين والمتفرجين داخل المباراة فقط.")
        live.store_chat(s,uid,body.get("text"))
        if spectator:
            names=s.setdefault("chatNames",{})
            names[uid]=A.uidname(user)
            if len(names)>WATCH_CAP*2:
                active={sender for sender,_ in s["messages"]}
                s["chatNames"]={key:name for key,name in names.items() if key in active}
        return room_view(s,uid,body.get("seen"))
    if s["phase"]=="lobby":
        if action in ("human","doubles","computer","cancel","invite") and uid!=s["host"]:
            raise live.Denied("صاحب الدعوة هو من يختار طريقة اللعب.")
        if action=="join":
            if not s.get("entryOpen",True) or s["mode"] not in ("human","doubles") or not add_player(s,uid,A.uidname(user)):
                if watching(s,uid):
                    return room_view(s,uid,body.get("seen"))
                raise live.Denied("لا يوجد مقعد متاح في هذا اللوح.")
            if len(s["players"])==s["size"]:
                begin(A,s)
            else:
                s["rev"]+=1
                arm(A,s,waiting.remaining(s) if s["cid"]<0 else ROOM_WAIT,lobby_expired)
        elif type(body.get("rev")) is not int or body["rev"]!=s["rev"]:
            return room_view(s,uid,body.get("seen"))
        elif action in ("human","doubles","computer"):
            if len(s["players"])!=1:
                raise live.Denied("لا يمكن تغيير نوع المباراة بعد انضمام اللاعبين.")
            s["mode"],s["size"]=action,4 if action=="doubles" else 2
            if action=="computer":
                add_player(s,CPU,"الكمبيوتر")
                begin(A,s)
            else:
                s["note"]="بانتظار اكتمال المقاعد."
                s["rev"]+=1
                arm(A,s,waiting.remaining(s) if s["cid"]<0 else ROOM_WAIT,lobby_expired)
        elif action=="invite" and not s["shared"]:
            await invite(s)
        elif action=="cancel":
            await finish(A,s,None,"أُلغي اللوح.")
        return room_view(s,uid,body.get("seen"))
    if uid not in s["players"]:
        if action=="join" and watching(s,uid):
            return room_view(s,uid,body.get("seen"))
        raise live.Denied("المتفرج لا يستطيع التحكم باللوح.")
    if type(body.get("rev")) is not int or body["rev"]!=s["rev"]:
        return room_view(s,uid,body.get("seen"))
    if action=="resign":
        await leave(A,s,uid,"انسحب أحد اللاعبين.")
    elif action=="pause" and s["phase"]=="ready":
        s.update(phase="paused",pauseLeft=max(0,s["deadline"]-time.monotonic()),rev=s["rev"]+1,note="إيقاف مؤقت.")
        arm(A,s,PAUSE_LIMIT,pause_expired)
    elif action=="resume" and s["phase"]=="paused":
        s["note"]="استُؤنفت المباراة."
        ready(A,s,s.pop("pauseLeft",TURN))
    elif action=="shoot":
        await shoot(A,s,uid,body.get("offset"),body.get("angle"),body.get("power"))
    return room_view(s,uid,body.get("seen"))
