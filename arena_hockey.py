"""Air hockey: one bounded simulation per room, two/four players and live viewers."""
import asyncio
import logging
import math
import secrets
import time
from types import SimpleNamespace

import arcade_live as live
import arena_waiting as waiting
import arena_hockey_physics as phys

GAME="hockey"
LABEL="🏒 الهوكي الهوائي"
CPU=-1
SESSIONS={}
WATCH_CAP=16
WATCH_IDLE=90
ROOM_LIMIT=8
MATCH_LIMIT=15*60
IDLE=45
LOG=logging.getLogger("groupbot.hockey")


def is_live(A,s):
    return SESSIONS.get(s["cid"]) is s and A.enabled(s["cid"])


def cancel_timer(s):
    timer=s.pop("timer",None)
    if timer and timer is not asyncio.current_task() and not timer.done():
        timer.cancel()


def watching(s,uid):
    return uid in s.get("watchers",{}) and uid not in s.get("departed",())


def watch_open(s):
    return (s["cid"]<0 and s["phase"]=="playing" and "ended" not in s
            and s.get("entryOpen",True) and SESSIONS.get(s["cid"]) is s)


def watch_room(key):
    if not isinstance(key,str) or len(key)!=24:return None
    return next((s for s in SESSIONS.values() if watch_open(s) and secrets.compare_digest(s["watchKey"],key)),None)


def watch_code(code):
    if not isinstance(code,str):return None
    code=code.strip().upper()
    if len(code)!=8 or not all(c in live.CODE_ALPHABET for c in code):return None
    return next((s for s in SESSIONS.values() if watch_open(s) and secrets.compare_digest(s["invite_code"],code)),None)


def admit_watch(s,user,guest):
    if not watch_open(s) or user.is_bot or user.id in s.get("departed",()):return False
    if user.id in s["players"]:return True
    entries=s["watchers"];now=time.monotonic()
    for uid,item in tuple(entries.items()):
        if now-item["seen"]>WATCH_IDLE:entries.pop(uid,None)
    if user.id not in entries and len(entries)>=WATCH_CAP:return False
    entries[user.id]=dict(user=user,guest=guest,verified=now,seen=now)
    return True


async def watch_member(s,uid):
    item=s.get("watchers",{}).get(uid)
    if not item:return None
    now=time.monotonic()
    if (now-item["seen"]>WATCH_IDLE or s["phase"] not in ("playing","finished")):
        s["watchers"].pop(uid,None)
        return None
    if now-item["verified"]>=30:
        status=await asyncio.wait_for(s["bot"].get_chat_member(s["cid"],uid),4)
        allowed=status.status in ("creator","administrator","member","left") or (
            status.status=="restricted" and status.is_member and status.can_send_messages)
        if status.user.id!=uid or status.user.is_bot or not allowed:
            s["watchers"].pop(uid,None)
            raise live.Denied("المشاهدة غير متاحة لهذا الحساب.")
        item.update(user=status.user,guest=status.status=="left",verified=now)
    item["seen"]=now
    return item["user"]


def allowed(s,uid):
    return uid in s["players"] or watching(s,uid) or (uid>0 and uid not in s.get("departed",()) and
             "ended" not in s and s["phase"]=="lobby" and s.get("entryOpen",True))


def build(A,bot,cid,user,previous=None):
    if len(SESSIONS)>=ROOM_LIMIT:raise live.Denied("صالة الهوكي مشغولة. جرّب بعد قليل.")
    s=dict(id=secrets.token_hex(9),cid=cid,bot=bot,chat=SimpleNamespace(id=cid,type="supergroup"),
           host=user.id,players={user.id:A.uidname(user)},seats={user.id:0},mode="human" if cid<0 else None,
           size=2,phase="lobby",rev=1,shared=False,mid=None,entryOpen=True,watchKey=secrets.token_hex(12),
           watchers={},result=None,note="اختر طريقة اللعب.",replay_from=previous,level=4)
    SESSIONS[cid]=s
    live.invitation(s,GAME)
    s["deadline"]=time.monotonic()+waiting.duration(s,120)
    async def expire():
        try:
            await asyncio.sleep(waiting.remaining(s))
            if is_live(A,s) and s["phase"]=="lobby":await finish(A,s,None,"انتهت مهلة الانضمام.")
        except asyncio.CancelledError:pass
    s["timer"]=asyncio.create_task(expire())
    return s


async def invite(s):
    sent=await s["bot"].send_message(chat_id=s["cid"],
        text="🏒 تحدي الهوكي الهوائي · بانتظار اللاعبين\nانضم خلال أربع دقائق. بعد بدء المباراة يفتح الرابط نفسه للمشاهدة المباشرة.",
        reply_markup=live.invitation_markup(s,GAME))
    s["mid"]=sent.message_id
    s["shared"]=True


async def start(A,update,context):
    chat,user=update.effective_chat,update.effective_user
    if not A.groupchat(chat) or not await A.valid(context.bot,chat,user):
        return await A.say(update,"الهوكي متاح للأعضاء المسموح لهم داخل القروبات المفعّلة.")
    if chat.id in SESSIONS:
        return await A.say(update,"هناك مباراة هوكي مفتوحة. انضم من الدعوة الموجودة في القروب.")
    s=build(A,context.bot,chat.id,user)
    if update.callback_query:await update.callback_query.answer()
    try:await invite(s)
    except Exception:drop(A,chat.id);raise
    return s


def team(s,uid):
    slot=s["seats"].get(uid)
    return phys.side(slot) if slot is not None else None


def add_player(s,uid,name):
    if uid in s["players"] or len(s["players"])>=s["size"]:return False
    slot=next(i for i in range(s["size"]) if i not in s["seats"].values())
    s["players"][uid]=name
    s["seats"][uid]=slot
    return True


def room_view(s,uid,*,compact=False):
    spectator=watching(s,uid) and uid not in s["players"]
    view=dict(kind=GAME,room=s["id"],phase=s["phase"],rev=s["rev"],member=uid in s["players"],
              spectator=spectator,host=uid==s["host"])
    if s.get("world"):
        view["frame"]=phys.compact(s["world"])
        view["tick"]=s["tick"]
        if s.get("localPractice"):view["localPractice"]=True
        if uid in s["players"]:view["inputAck"]=s.get("inputAck",{}).get(uid,0)
    if compact and s["phase"]=="playing":return view
    view.update(mode=s["mode"],capacity=s["size"],count=len(s["players"]),level=s["level"],
        roster=[dict(name=s["players"][p],side=slot,team=team(s,p),mine=p==uid)
                for p,slot in sorted(s["seats"].items(),key=lambda pair:pair[1])],
        left=math.ceil(waiting.remaining(s)),note=s["note"],entryOpen=s["entryOpen"],invitePosted=s["shared"],
        spectatorCount=sum(time.monotonic()-w["seen"]<15 for w in s["watchers"].values()),
        canReplay=bool(s["result"] and uid>0 and uid in s["players"] and not live.code_guest(s,uid)))
    if s["cid"]<0 and uid in s["players"] and not live.code_guest(s,uid) and watch_open(s):
        view["shareUrl"]=live.code_url(s)
    if s["phase"]=="playing" and (spectator or uid in s["players"]) and s["cid"]<0:
        view["chat"]=[dict(mine=p==uid,name=s["players"].get(p,s.get("chatNames",{}).get(p,"متفرّج")),
                           text=t,spectator=p not in s["players"]) for p,t in s["messages"]]
    if s["result"]:
        result=s["result"];view["result"]={**result,"won":result["team"] is not None and team(s,uid)==result["team"]}
    return view


async def simulation(A,s):
    last=time.monotonic();carry=0.;check=0.
    try:
        while SESSIONS.get(s["cid"]) is s and s["phase"]=="playing":
            now=time.monotonic()
            if now>=check:
                if not A.enabled(s["cid"]):drop(A,s["cid"]);return
                check=now+1.
            if now-s["begun"]>MATCH_LIMIT:
                await finish(A,s,None,"انتهت مدة المباراة.");return
            stale=[uid for uid,t in s["lastSeen"].items() if uid>0 and now-t>IDLE]
            if stale:
                winner=None if len({team(s,p) for p in stale})>1 else 1-team(s,stale[0])
                await finish(A,s,winner,"انقطع اتصال أحد اللاعبين.");return
            carry=min(.08,carry+max(0.,now-last));last=now
            if s.get("localPractice"):
                # Private practice has no group points, voice, spectators or
                # multiplayer authority. Keep only the authenticated lease.
                carry=0.
                await asyncio.sleep(1./2)
                continue
            if s["mode"]=="computer":phys.computer(s["world"],s["level"])
            while carry>=phys.DT:
                point=phys.step(s["world"]);carry-=phys.DT;s["tick"]+=1
                if point is not None and s["world"]["score"][point]>=phys.TARGET:
                    await finish(A,s,point,"اكتملت المباراة.");return
            await asyncio.sleep(1/60)
        if SESSIONS.get(s["cid"]) is s and not A.enabled(s["cid"]):drop(A,s["cid"])
    except asyncio.CancelledError:pass
    except Exception:
        LOG.exception("Air hockey room worker failed");drop(A,s["cid"])


def begin(A,s,local_practice=False):
    cancel_timer(s)
    now=time.monotonic()
    s.update(phase="playing",rev=s["rev"]+1,world=phys.new(s["size"]),tick=0,begun=now,
             lastSeen={p:now for p in s["players"] if p>0},lastControl={},inputAck={},
             localPractice=bool(local_practice and s["cid"]>0 and s["mode"]=="computer"),
             note="حرّك المضرب بإصبعك داخل منطقتك.")
    s["timer"]=asyncio.create_task(simulation(A,s))


def drop(A,cid):
    s=SESSIONS.pop(cid,None)
    if not s:return
    cancel_timer(s)
    s.update(phase="finished",rev=s["rev"]+1,result=dict(team=None,name="",reason="أوقفت الإدارة الألعاب.",points=0))
    live.close(s,s["result"]["reason"])


async def finish(A,s,winner,reason):
    if SESSIONS.get(s["cid"]) is not s:return
    ranked=s["cid"]<0 and s["phase"]=="playing" and s["mode"]!="computer" and len(s["players"])==s["size"]
    SESSIONS.pop(s["cid"],None);cancel_timer(s)
    winners=[p for p in s["players"] if team(s,p)==winner]
    name=" و".join(s["players"][p] for p in winners)
    points=3 if ranked and winner is not None else 0
    s.update(phase="finished",rev=s["rev"]+1,note=reason,replay_until=time.monotonic()+180,
             result=dict(team=winner,name=name,reason=reason,points=points))
    live.close(s,reason)
    if ranked:
        owner=int(A.CORE.get("OWNER_ID",0) or 0)
        for p in s["players"]:
            if p>0 and p!=owner:
                A.CORE["game_record"](s["cid"],"hockey:"+s["id"],p,s["players"][p],GAME,
                                     0 if winner is None else 3 if p in winners else -1,p in winners)
    if s["mid"]:
        try:await s["bot"].edit_message_text(chat_id=s["cid"],message_id=s["mid"],
                text="🏒 انتهت مباراة الهوكي. "+reason+(f"\nالفائز: {name}" if name else ""))
        except Exception:LOG.debug("Hockey result card unavailable")


async def leave(A,s,uid,reason):
    if watching(s,uid) and uid not in s["players"]:
        s["watchers"].pop(uid,None);return
    if uid not in s["players"]:return
    if s["phase"]=="lobby" and uid!=s["host"]:
        s["players"].pop(uid);s["seats"].pop(uid);s["rev"]+=1
    else:await finish(A,s,1-team(s,uid) if s["phase"]=="playing" else None,reason)


async def replay(A,s,user):
    if user.id not in s["players"] or live.code_guest(s,user.id) or not s["result"] or time.monotonic()>=s.get("replay_until",0):
        raise live.Denied("الإعادة متاحة للاعبين بعد انتهاء المباراة.")
    new=SESSIONS.get(s["cid"])
    if not new:
        new=build(A,s["bot"],s["cid"],user,s["id"])
        if new["cid"]<0:
            try:await invite(new)
            except Exception:drop(A,new["cid"]);raise
    if new.get("replay_from")!=s["id"]:raise live.Denied("توجد مباراة هوكي أخرى مفتوحة.")
    return {"go":new["id"],"state":room_view(new,user.id)}


async def play(A,s,user,action,body):
    uid=user.id
    if s["phase"]=="lobby" and waiting.remaining(s)<=0:
        await finish(A,s,None,"انتهت مهلة الانضمام.")
    if action=="replay":return await replay(A,s,user)
    if action=="state" or (action=="sync" and s["phase"]=="finished") or (action=="practice_finish" and s["phase"]=="finished" and s.get("localPractice") and uid==s["host"]):
        if s["phase"]=="playing" and uid in s["players"]:s["lastSeen"][uid]=time.monotonic()
        return room_view(s,uid)
    if not is_live(A,s):raise live.Denied("انتهت المباراة.")
    if action=="set_entry":
        if uid!=s["host"] or type(body.get("open")) is not bool:raise live.Denied("فتح وقفل الدخول لصاحب المباراة.")
        s["entryOpen"]=body["open"];return room_view(s,uid)
    if action=="chat":
        if s["phase"]!="playing" or s["cid"]>=0 or not (uid in s["players"] or watching(s,uid)):
            raise live.Denied("الدردشة للمشاركين والمتفرجين داخل المباراة فقط.")
        live.store_chat(s,uid,body.get("text"))
        if len(s["sent"])>WATCH_CAP*4:
            active=set(s["players"])|set(s["watchers"]);s["sent"]={p:t for p,t in s["sent"].items() if p in active}
        if uid not in s["players"]:
            names=s.setdefault("chatNames",{});names[uid]=A.uidname(user)
            if len(names)>WATCH_CAP*2:
                senders={p for p,_ in s["messages"]};s["chatNames"]={p:n for p,n in names.items() if p in senders}
        return room_view(s,uid)
    if s["phase"]=="lobby":
        if action=="join":
            if not s["entryOpen"] or s["mode"] not in ("human","doubles") or not add_player(s,uid,A.uidname(user)):
                raise live.Denied("لا يوجد مقعد متاح.")
            if len(s["players"])==s["size"]:begin(A,s)
            else:s["rev"]+=1
        elif uid!=s["host"]:raise live.Denied("صاحب الدعوة يختار طريقة اللعب.")
        elif body.get("rev")!=s["rev"]:return room_view(s,uid)
        elif action in ("human","doubles","computer"):
            if len(s["players"])!=1:raise live.Denied("لا يمكن تغيير الطريقة بعد انضمام لاعب.")
            s["mode"]=action;s["size"]=4 if action=="doubles" else 2;s["rev"]+=1
            if action=="computer":
                level=body.get("level",4)
                s["level"]=level if type(level) is int and 1<=level<=5 else 4
                add_player(s,CPU,"الكمبيوتر");begin(A,s,body.get("localPractice") is True)
        elif action=="cancel":await finish(A,s,None,"ألغيت المباراة.")
        else:raise live.Denied("اختر طريقة اللعب.")
        return room_view(s,uid)
    if s["phase"]!="playing":return room_view(s,uid)
    if action=="practice_finish":
        # Only an explicitly negotiated private CPU practice can report its
        # unranked local result. Group/guest/spectator scores stay server-owned.
        score=body.get("score")
        if (not s.get("localPractice") or s["cid"]<=0 or uid!=s["host"] or
            not isinstance(score,list) or len(score)!=2 or any(type(n) is not int or not 0<=n<=phys.TARGET for n in score)
            or score.count(phys.TARGET)!=1):
            raise live.Denied("نتيجة التدريب الفردي غير صالحة.")
        s["world"]["score"]=score[:]
        await finish(A,s,score.index(phys.TARGET),"اكتملت المباراة.")
        return room_view(s,uid)
    if action=="sync":
        if uid in s["players"]:
            now=time.monotonic();s["lastSeen"][uid]=now
            if s.get("localPractice"):
                # The local game only needs a heartbeat; no per-frame traffic.
                return room_view(s,uid,compact=body.get("detail") is not True)
            if any(k in body for k in ("x","y","inputSeq")):
                seq=body.get("inputSeq")
                if (not phys.finite(body.get("x")) or not phys.finite(body.get("y")) or
                    ("inputSeq" in body and (type(seq) is not int or not 0<seq<2**53))):
                    raise live.Denied("حركة غير صالحة.")
                ack=s["inputAck"].get(uid,0)
                # Old clients remain compatible until a numbered command is received.
                # A delayed/aborted request must never undo a newer movement.
                newer=(seq is None and ack==0) or (seq is not None and seq>ack)
                if newer and now-s["lastControl"].get(uid,-10)>=.035:
                    phys.control(s["world"],s["seats"][uid],body["x"],body["y"])
                    s["lastControl"][uid]=now
                    if seq is not None:s["inputAck"][uid]=seq
                # If throttled, leave the ack unchanged: the client retries the newest target.
        elif any(k in body for k in ("x","y","inputSeq")):raise live.Denied("المشاهد لا يتحكم بالمضرب.")
        return room_view(s,uid,compact=body.get("detail") is not True)
    if uid not in s["players"]:raise live.Denied("المشاهد لا يتحكم بالمضرب.")
    if action=="resign":await leave(A,s,uid,"انسحب أحد اللاعبين.")
    else:raise live.Denied("هذا الإجراء غير متاح.")
    return room_view(s,uid)
