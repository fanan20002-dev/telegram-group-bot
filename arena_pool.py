"""Group-scoped eight-ball rooms, authoritative turns and idempotent rewards."""
import asyncio
import arena_waiting as waiting
import logging
import math
import random
import re
import time
import uuid
from types import SimpleNamespace

import arcade_live as live
import arena_pool_physics as phys
import million_result_voice as announcer

log=logging.getLogger("groupbot.pool")
GAME="pool"
LABEL="🎱 البلياردو 8‑Ball"
CPU=-1
TURN_SECONDS=60
MAX_PAUSE=120
SESSIONS={}
SIM_GATE=asyncio.Semaphore(2)

def key():return uuid.uuid4().hex[:18]

def players(s):
    return s["players"]

def allowed(s,uid):
    return uid in players(s) or ("ended" not in s and s["phase"]=="lobby" and uid>0)

def is_live(A,s):
    return SESSIONS.get(s["cid"]) is s and A.enabled(s["cid"])

def numeric(v):
    return type(v) in (int,float) and -1e6<=v<=1e6 and math.isfinite(v)

def cancel_timer(s):
    task=s.pop("timer",None)
    if task and task is not asyncio.current_task() and not task.done():task.cancel()

def arm(A,s,delay,fn):
    cancel_timer(s)
    phase=s["phase"];rev=s["rev"]
    s["deadline"]=time.monotonic()+delay
    async def pending():
        try:
            await asyncio.sleep(delay)
            if is_live(A,s) and s["phase"]==phase and s["rev"]==rev:await fn(A,s)
        except asyncio.CancelledError:
            pass
        except Exception:
            log.exception("Pool phase failed")
            if SESSIONS.get(s["cid"]) is s:drop(A,s["cid"])
    s["timer"]=asyncio.create_task(pending())

def build(A,bot,cid,user,previous=None):
    s={"cid":cid,"bot":bot,"chat":SimpleNamespace(id=cid,type="supergroup"),"id":key(),
       "host":user.id,"players":{user.id:A.uidname(user)},"groups":{},"potTotals":{},"phase":"lobby","mode":"human" if cid<0 else None,
       "balls":phys.rack(random.randrange(2**32)),"breaking":True,"in_hand":True,"kitchen":True,
       "rev":1,"shotSeq":0,"turn":user.id,"shots":0,"mid":None,"shared":False,
       "finished":None,"note":"بانتظار اللاعب الثاني من القروب." if cid<0 else "اختر الخصم ثم ابدأ المباراة.","replay_from":previous}
    SESSIONS[cid]=s
    live.invitation(s,GAME)
    arm(A,s,waiting.duration(s,90),lobby_expired)
    return s

async def send_invite(s):
    sent=await s["bot"].send_message(chat_id=s["cid"],
        text=f"🎱 تحدي بلياردو 8‑Ball · {waiting.WAITING_TITLE}\nافتح الطاولة للانضمام خلال أربع دقائق. الفوز يضيف نقطتين إلى نقاط الألعاب والألقاب.",
        reply_markup=live.invitation_markup(s,GAME))
    s["mid"]=sent.message_id
    s["shared"]=True

async def start(A,update,context):
    chat=update.effective_chat;user=update.effective_user
    if not A.groupchat(chat) or not await A.valid(context.bot,chat,user):
        return await A.say(update,"البلياردو للأعضاء المسموح لهم داخل القروبات المفعّلة فقط.")
    if chat.id in SESSIONS:return await A.say(update,"هناك طاولة مفتوحة. استخدم دعوة البلياردو في القروب.")
    s=build(A,context.bot,chat.id,user)
    if update.callback_query:await update.callback_query.answer()
    try:await send_invite(s)
    except Exception:
        drop(A,chat.id)
        raise
    return s

def drop(A,cid):
    s=SESSIONS.pop(cid,None)
    if not s:return
    cancel_timer(s);s["phase"]="finished";s["rev"]+=1
    s["finished"]={"name":"","points":0,"winner":None,"reason":"أُوقفت اللعبة في القروب."}
    live.close(s,s["finished"]["reason"])

async def lobby_expired(A,s):
    await finish(A,s,None,"انتهت مهلة الانضمام.")

def opponent(s,uid):
    return next((other for other in players(s) if other!=uid),None)

def names(s):
    return list(s["players"].values())

def room_view(s,uid,seen=None):
    own=uid in players(s);state=s["phase"];other=opponent(s,uid)
    remaining=max(0,s.get("pausedLeft",0) if state=="paused" else s.get("deadline",0)-time.monotonic())
    out={"kind":GAME,"room":s["id"],"phase":state,"rev":s["rev"],"shotSeq":s["shotSeq"],
         "host":uid==s["host"],"member":own,"mode":s["mode"],"count":len(players(s)),
         "turn":s["turn"]==uid,"turnName":players(s).get(s["turn"],""),
         "myName":players(s).get(uid,""),"otherName":players(s).get(other,""),
         "group":s["groups"].get(uid),"otherGroup":s["groups"].get(other),
         "myPots":s.get("potTotals",{}).get(uid,0),"otherPots":s.get("potTotals",{}).get(other,0),
         "ballInHand":s["in_hand"],"kitchen":s["kitchen"],"breaking":s["breaking"],
         "balls":phys.frame(s["balls"]),"left":math.ceil(remaining),"leftMs":round(remaining*1000),"timerHuman":s["turn"]!=CPU,
         "autoShot":bool(state in ("simulating","rolling") and s.get("autoShot")),
         "note":s["note"],"invitePosted":s["shared"],"canReplay":bool(s["finished"] and own)}
    if own and s["mode"]=="human" and len(players(s))==2 and state not in ("lobby","finished"):
        out["chat"]=[{"mine":sender==uid,"text":msg} for sender,msg in s["messages"]]
    audio=s.get("shotAudio")
    if audio:
        age=time.monotonic()-audio["started"]
        if age<audio["duration"]+2.5:
            out["shotAudio"]={k:v for k,v in audio.items() if k!="started"}
            out["shotAudio"]["elapsed"]=round(age,3)
    if state=="rolling" and s.get("motion"):
        out["elapsed"]=max(0,round(time.monotonic()-s["rollStart"],3))
        if seen!=s["shotSeq"]:out["motion"]=s["motion"]
    if s["finished"]:
        data=s["finished"]
        out["result"]={**{k:v for k,v in data.items() if k!="winner"},
                       "won":data["winner"]==uid,"hasWinner":data["winner"] is not None}
    return out

async def finish(A,s,winner,reason):
    if SESSIONS.get(s["cid"]) is not s:return
    ranked=s["cid"]<0 and s["phase"]!="lobby" and s["mode"]=="human" and len(players(s))==2
    SESSIONS.pop(s["cid"],None)
    cancel_timer(s);s["phase"]="finished";s["rev"]+=1
    name=players(s).get(winner,"")
    points=3 if ranked and winner is not None and winner>0 else 0
    s["note"]=reason;s["finished"]={"winner":winner,"name":name,"points":points,"reason":reason}
    s["replay_until"]=time.monotonic()+180
    if ranked:
        for uid, display in players(s).items():
            if uid>0:
                A.CORE["game_record"](s["cid"],"pool:"+s["id"],uid,display,GAME,
                                      0 if winner is None else 3 if uid==winner else -1,uid==winner)
    live.close(s,reason)
    if s["mid"]:
        try:
            await s["bot"].edit_message_text(chat_id=s["cid"],message_id=s["mid"],
                text=f"🎱 انتهت مباراة البلياردو.\n{reason}"+(f"\nالفائز: {name}"+(" · ٣ نقاط" if points else "") if name else ""))
        except Exception:
            log.debug("Pool result card unavailable")

def table_reset(s):
    s.update(balls=phys.rack(random.randrange(2**32)),breaking=True,in_hand=True,kitchen=True,groups={})

def begin(A,s):
    table_reset(s);s["turn"]=s["host"];s["note"]="الكسر: وجّه الضربة، ثم اختر القوة."
    ready(A,s)

def ready(A,s,remaining=None):
    s["phase"]="ready";s["rev"]+=1;s["autoShot"]=False
    if s["turn"]==CPU:arm(A,s,1.10,computer_turn)
    else:arm(A,s,TURN_SECONDS if remaining is None else max(0,remaining),timeout_turn)


async def timeout_turn(A,s):
    if not is_live(A,s) or s["phase"]!="ready":return
    uid=s["turn"]
    if uid==CPU:
        await computer_turn(A,s)
        return
    if s["in_hand"] and not phys.pos_ok(s["balls"],*s["balls"][0],s["kitchen"]):
        s["balls"][0]=phys.free_position(s["balls"],s["kitchen"])
    angle,power,_,_=phys.computer_shot(s["balls"],s["groups"].get(uid),s["breaking"],random)
    await shoot(A,s,uid,angle,power,None,None,automatic=True)

async def pause_expired(A,s):
    await finish(A,s,None,"انتهت مهلة الإيقاف المؤقت بلا نقاط.")

async def computer_turn(A,s):
    if s["in_hand"]:
        s["balls"][0]=phys.free_position(s["balls"],s["kitchen"])
    angle,power,ball,pocket=phys.computer_shot(s["balls"],s["groups"].get(CPU),s["breaking"],random)
    await shoot(A,s,CPU,angle,power,ball,pocket)

async def shoot(A,s,uid,angle,power,ball,pocket,automatic=False):
    if s["phase"]!="ready" or uid!=s["turn"]:
        raise live.Denied("انتظر دورك.")
    if not automatic and time.monotonic()>=s.get("deadline",0) and uid!=CPU:
        await timeout_turn(A,s)
        return
    if not numeric(angle) or not numeric(power) or not -math.pi*2<=angle<=math.pi*2 or not phys.MIN_POWER<=power<=1:
        raise live.Denied("وجّه العصا واختر قوة الضربة.")
    if (ball is None)!=(pocket is None) or (ball is not None and
       (type(ball) is not int or ball not in s["balls"] or ball==0 or type(pocket) is not int or not 0<=pocket<6)):
        raise live.Denied("اختر كرة موجودة وأحد الجيوب، أو اتركها ضربة أمان.")
    if s["in_hand"] and not phys.pos_ok(s["balls"],*s["balls"][0],s["kitchen"]):
        raise live.Denied("ضع البيضاء في مكان خالٍ قبل التسديد.")
    before={n:xy[:] for n,xy in s["balls"].items()}
    breaking=s["breaking"]
    cancel_timer(s);s["phase"]="simulating";s["rev"]+=1;s["autoShot"]=automatic
    try:
        async with SIM_GATE:
            shot=await asyncio.to_thread(phys.simulate,before,angle,power)
    except Exception:
        if is_live(A,s) and s["phase"]=="simulating":ready(A,s)
        raise
    if not is_live(A,s) or s["phase"]!="simulating":return
    result=phys.turn_rules(before,shot,s["groups"].get(uid),breaking,ball,pocket)
    if automatic and result["win"] is None:
        result["keep"]=False
        result["note"]="انتهت الـ٦٠ ثانية: ضربة تلقائية ثم انتقل الدور للمنافس."+((" "+result["note"]) if result["foul"] else "")
    s["shots"]+=1;s["shotSeq"]+=1;s["rev"]+=1
    scored={n for n,_ in shot["potted"] if n and not result["rerack"] and not (n==8 and result["spot8"])}
    s["shotResult"]=(uid,breaking,result,shot["balls"])
    s["pendingPots"]=len(scored)
    s["motion"]={"frames":shot["frames"],"duration":shot["duration"],
                 "events":shot["events"],"applause":sorted(scored)}
    s["phase"]="rolling";s["rollStart"]=time.monotonic()
    s["shotAudio"]={"seq":s["shotSeq"],"started":s["rollStart"],"duration":shot["duration"],
                    "power":power,"potted":len(scored)}
    arm(A,s,shot["duration"]+.23,settle)

async def settle(A,s):
    uid,breaking,result,balls=s.pop("shotResult")
    scored=s.pop("pendingPots",0)
    if scored:
        totals=s.setdefault("potTotals",{});totals[uid]=totals.get(uid,0)+scored
    s.pop("motion",None);s["balls"]=balls
    if result["spot8"]:phys.spot_eight(balls)
    if result["win"] is not None:
        winner=uid if result["win"] else opponent(s,uid)
        await finish(A,s,winner,result["note"]);return
    other=opponent(s,uid)
    s["turn"]=uid if result["keep"] else other
    if result["rerack"]:
        table_reset(s)
    else:
        if result["group"]:
            s["groups"][uid]=result["group"]
            s["groups"][other]="solids" if result["group"]=="stripes" else "stripes"
        s["breaking"]=False
        s["kitchen"]=bool(breaking and result["foul"])
        s["in_hand"]=result["foul"]
        if s["in_hand"]:s["balls"][0]=phys.free_position(s["balls"],s["kitchen"])
    s["note"]=result["note"];ready(A,s)

async def replay(A,s,user):
    if user.id not in players(s) or not s["finished"] or not A.enabled(s["cid"]):
        raise live.Denied("الإعادة للاعبي المباراة داخل القروب فقط.")
    cur=SESSIONS.get(s["cid"])
    if cur is None:cur=build(A,s["bot"],s["cid"],user,s["id"])
    elif cur.get("replay_from")!=s["id"]:
        raise live.Denied("توجد مباراة أخرى مفتوحة في القروب.")
    if user.id not in players(cur) and cur["phase"]=="lobby" and cur["mode"]=="human":
        players(cur)[user.id]=A.uidname(user);begin(A,cur)
    elif user.id not in players(cur) and cur["phase"]!="lobby":
        raise live.Denied("بدأت مباراة الإعادة بالفعل.")
    return {"go":cur["id"],"state":room_view(cur,user.id)}

async def play(A,s,user,action,body):
    uid=user.id;own=uid in players(s)
    if s["phase"]=="lobby" and waiting.expired(s):
        await lobby_expired(A,s)
        return room_view(s,uid,body.get("seen"))
    if action=="state":return room_view(s,uid,body.get("seen"))
    if action=="replay":return await replay(A,s,user)
    if action=="announce" and s["finished"] and own and s["finished"]["winner"] is not None:
        result=s["finished"]
        name=" ".join(re.sub(r"[^\w\s\u0600-\u06ff]"," ",result["name"]).split())[:25]
        phrase=f"مبروك يا {name}. فزت في البلياردو." if result["winner"]>0 else "انتهت المباراة. الكمبيوتر فاز."
        return {"audio":await asyncio.to_thread(announcer.audio,phrase)}
    if not is_live(A,s):raise live.Denied("انتهت المباراة.")
    if action=="chat":
        if not own or s["mode"]!="human" or len(players(s))!=2 or s["phase"]=="lobby":
            raise live.Denied("المحادثة خاصة باللاعبين الحقيقيين.")
        live.store_chat(s,uid,body.get("text"))
        return room_view(s,uid,body.get("seen"))
    if type(body.get("rev")) is not int or body["rev"]!=s["rev"]:
        return room_view(s,uid,body.get("seen"))
    if s["phase"]=="lobby":
        if action in ("computer","human","cancel","invite") and uid!=s["host"]:
            raise live.Denied("صاحب الطاولة هو من يختار طريقة اللعب.")
        if action=="computer":
            players(s)[CPU]="الكمبيوتر";s["mode"]="computer";begin(A,s)
        elif action=="human":
            s["mode"]="human";s["note"]="بانتظار اللاعب الثاني من القروب."
            s["rev"]+=1;arm(A,s,waiting.remaining(s) if s["cid"]<0 else 90,lobby_expired)
        elif action=="join" and s["mode"]=="human" and not own and len(players(s))==1:
            players(s)[uid]=A.uidname(user);begin(A,s)
        elif action=="invite" and not s["shared"]:
            s["shared"]=True
            try:await send_invite(s)
            except Exception:s["shared"]=False;raise
        elif action=="cancel":
            await finish(A,s,None,"ألغى صاحب الطاولة الدعوة.")
        return room_view(s,uid,body.get("seen"))
    if not own:raise live.Denied("هذه الطاولة خاصة باللاعبين.")
    if action in ("pause","place") and s["phase"]=="ready" and s["turn"]!=CPU and time.monotonic()>=s["deadline"]:
        await timeout_turn(A,s)
        return room_view(s,uid,body.get("seen"))
    if action=="resign" and s["phase"] in ("ready","paused"):
        await finish(A,s,opponent(s,uid),"انسحب أحد اللاعبين.")
    elif action=="pause" and s["phase"]=="ready":
        s["pausedLeft"]=max(0,s["deadline"]-time.monotonic())
        s["phase"]="paused";s["rev"]+=1;s["note"]="المباراة متوقفة مؤقتًا."
        arm(A,s,MAX_PAUSE,pause_expired)
    elif action=="resume" and s["phase"]=="paused":
        s["note"]="استؤنفت المباراة.";ready(A,s,s.pop("pausedLeft",None))
    elif action=="place" and s["phase"]=="ready" and uid==s["turn"] and s["in_hand"]:
        x,y=body.get("x"),body.get("y")
        if not numeric(x) or not numeric(y) or not phys.pos_ok(s["balls"],x,y,s["kitchen"]):
            raise live.Denied("اختر مكانًا خاليًا للبيضاء، وخلف الخط عند الكسر.")
        remaining=max(.2,s["deadline"]-time.monotonic())
        s["balls"][0]=[x,y];s["rev"]+=1;arm(A,s,remaining,timeout_turn)
    elif action=="shoot":
        await shoot(A,s,uid,body.get("angle"),body.get("power"),body.get("ball"),body.get("pocket"))
    return room_view(s,uid,body.get("seen"))
