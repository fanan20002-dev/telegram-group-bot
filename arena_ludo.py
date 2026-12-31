"""Turn-based Ludo; one bounded room per group, private unranked practice."""
import asyncio, logging, math, secrets, time
from types import SimpleNamespace
import arcade_live as live
import arena_waiting as waiting
import arena_voice
import arena_ludo_rules as rules
GAME="ludo"; LABEL="🎲 لودو"; SESSIONS={}; CPU=-1
WATCH_CAP=20; WATCH_IDLE=90; ROOM_LIMIT=24; TURN_SECONDS=45; MATCH_LIMIT=60*60; IDLE_LIMIT=150
LOG=logging.getLogger("groupbot.ludo")
def active(A,s):return SESSIONS.get(s["cid"]) is s and A.enabled(s["cid"])
def cancel(s):
    t=s.pop("timer",None)
    if t and t is not asyncio.current_task() and not t.done():t.cancel()
def watching(s,uid):return uid in s.get("watchers",{}) and uid not in s.get("departed",())
def watch_open(s):return s["cid"]<0 and s["phase"]=="playing" and s.get("entryOpen",True) and SESSIONS.get(s["cid"]) is s
def watch_room(key):return next((s for s in SESSIONS.values() if watch_open(s) and key==s["watchKey"]),None) if isinstance(key,str) and len(key)==24 else None
def watch_code(code):return next((s for s in SESSIONS.values() if watch_open(s) and code.strip().upper()==s["invite_code"]),None) if isinstance(code,str) else None
def admit_watch(s,user,guest):
    if not watch_open(s) or user.is_bot or user.id in s["departed"]:return False
    if user.id in s["players"]:return True
    now=time.monotonic();w=s["watchers"]
    for uid,x in tuple(w.items()):
        if now-x["seen"]>WATCH_IDLE:w.pop(uid,None)
    if user.id not in w and len(w)>=WATCH_CAP:return False
    w[user.id]=dict(user=user,guest=guest,seen=now,verified=now);return True
async def watch_member(s,uid):
    x=s["watchers"].get(uid);now=time.monotonic()
    if not x:return None
    if now-x["seen"]>WATCH_IDLE or s["phase"] not in ("playing","finished"):
        s["watchers"].pop(uid,None);return None
    if now-x["verified"]>=30:
        cm=await asyncio.wait_for(s["bot"].get_chat_member(s["cid"],uid),4)
        if cm.user.id!=uid or cm.user.is_bot or not (cm.status in ("creator","administrator","member","left") or (cm.status=="restricted" and cm.is_member and cm.can_send_messages)):
            s["watchers"].pop(uid,None);raise live.Denied("المشاهدة غير متاحة لهذا الحساب.")
        x.update(user=cm.user,guest=cm.status=="left",verified=now)
    x["seen"]=now;return x["user"]
def allowed(s,uid):
    return uid not in s["departed"] and (uid in s["players"] or watching(s,uid) or (s["phase"]=="lobby" and s.get("entryOpen",True)))
def slots(size):return (0,2) if size==2 else (0,1,2) if size==3 else (0,1,2,3)
def add(s,uid,name):
    if uid in s["players"] or len(s["players"])>=s["size"]:return False
    s["players"][uid]=name;s["seats"][uid]=next(x for x in slots(s["size"]) if x not in s["seats"].values());return True
def build(A,bot,cid,user,previous=None,size=2):
    if len(SESSIONS)>=ROOM_LIMIT:raise live.Denied("صالة لودو مشغولة، جرّب بعد قليل.")
    size=size if type(size) is int and size in (2,3,4) else 2
    s=dict(id=secrets.token_hex(9),cid=cid,bot=bot,chat=SimpleNamespace(id=cid,type="supergroup"),host=user.id,players={user.id:A.uidname(user)},seats={user.id:0},size=size,mode="human" if cid<0 else None,phase="lobby",rev=1,entryOpen=True,watchKey=secrets.token_hex(12),watchers={},result=None,mid=None,shared=False,replay_from=previous,note="اختر عدد اللاعبين.")
    SESSIONS[cid]=s;live.invitation(s,GAME)
    arm_lobby(A,s);return s
def arm_lobby(A,s):
    cancel(s);s["deadline"]=time.monotonic()+waiting.duration(s,120)
    async def expiry():
        try:
            await asyncio.sleep(waiting.remaining(s))
            if active(A,s) and s["phase"]=="lobby":await finish(A,s,None,"انتهت مهلة الدعوة.")
        except asyncio.CancelledError:pass
    s["timer"]=asyncio.create_task(expiry())
async def invite(s):
    msg=await s["bot"].send_message(chat_id=s["cid"],text="🎲 تحدي لودو · بانتظار اللاعبين\nانضم خلال أربع دقائق. بعد بدء اللعب يفتح الرابط للمشاهدة والدردشة.",reply_markup=live.invitation_markup(s,GAME))
    s["mid"]=msg.message_id;s["shared"]=True
async def start(A,update,context,size=2):
    chat,user=update.effective_chat,update.effective_user
    if not A.groupchat(chat) or not await A.valid(context.bot,chat,user):return await A.say(update,"لودو متاحة للأعضاء في القروبات المفعّلة.")
    if live.muted(chat.id,user.id):return await A.say(update,"الألعاب غير متاحة لهذا الحساب.")
    if chat.id in SESSIONS:return await A.say(update,"هناك دعوة لودو مفتوحة. انضم من الرابط الموجود.")
    s=build(A,context.bot,chat.id,user,size=size)
    if update.callback_query:await update.callback_query.answer()
    try:
        await invite(s)
        if s["phase"]=="lobby":arm_lobby(A,s)
    except Exception:drop(A,chat.id);raise
    return s
def room_view(s,uid,seen=None):
    w=s.get("world");seat=s["seats"].get(uid);player=uid in s["players"]
    v=dict(kind=GAME,room=s["id"],phase=s["phase"],rev=s["rev"],member=player,host=uid==s["host"],spectator=watching(s,uid) and not player,capacity=s["size"],count=len(s["players"]),mode=s["mode"],entryOpen=s["entryOpen"],left=math.ceil(waiting.remaining(s)),invitePosted=s["shared"],note=s["note"],mySeat=seat,roster=[dict(name=s["players"][p],seat=x,mine=p==uid,cpu=p<0,forfeit=bool(w and x in w["forfeits"])) for p,x in sorted(s["seats"].items(),key=lambda a:a[1])],spectatorCount=sum(time.monotonic()-x["seen"]<20 for x in s["watchers"].values()),canReplay=bool(s["result"] and player and uid>0 and not live.code_guest(s,uid)))
    if w:
        v["board"]=dict(pieces={x:p[:] for x,p in w["pieces"].items()},turn=w["turn"],die=w["die"],lastDie=w.get("lastDie"),seq=w["seq"],event=w["event"],lastMove=w.get("lastMove"),winner=w["winner"],forfeits=w["forfeits"][:])
        v["legal"]=rules.legal(w,seat) if player else []
        v["turnLeft"]=max(0,math.ceil(s["turnBy"]-time.monotonic()))
    if s["cid"]<0 and player and not live.code_guest(s,uid) and watch_open(s):v["shareUrl"]=live.code_url(s)
    if s["phase"]=="playing" and s["cid"]<0 and (player or v["spectator"]):
        v["canChat"]=True;v["chatVersion"]=s.get("chatVersion",0)
        if seen!=v["chatVersion"]:v["chat"]=[dict(mine=p==uid,name=s["players"].get(p,s.get("chatNames",{}).get(p,"متفرج")),text=t,spectator=p not in s["players"]) for p,t in s["messages"]]
    if s["result"]:v["result"]={**s["result"],"won":seat is not None and seat==s["result"]["winner"]}
    return v
def step(s,slot,action,idx=None):
    w=s["world"]
    if action=="roll":rules.roll(w,slot)
    else:rules.move(w,slot,idx)
    s["rev"]+=1;s["turnBy"]=time.monotonic()+TURN_SECONDS;s["cpuAt"]=time.monotonic()+.7
async def worker(A,s):
    try:
        while active(A,s) and s["phase"]=="playing":
            now=time.monotonic();w=s["world"]
            if now-s["begun"]>MATCH_LIMIT:await finish(A,s,None,"انتهت مدة المباراة.");return
            if now-max(s.get("lastSeen",{0:s["begun"]}).values())>IDLE_LIMIT:await finish(A,s,None,"انتهت المباراة لعدم وجود لاعبين متصلين.");return
            if w["winner"] is not None:await finish(A,s,w["winner"],"اكتملت المباراة.");return
            slot=w["turn"];who=next(p for p,x in s["seats"].items() if x==slot)
            if (who<0 and now>=s["cpuAt"]) or now>=s["turnBy"]:
                if w["die"] is None:step(s,slot,"roll")
                else:step(s,slot,"move",rules.choice(w,slot))
                if w["winner"] is not None:await finish(A,s,w["winner"],"اكتملت المباراة.");return
            await asyncio.sleep(.4)
        if SESSIONS.get(s["cid"]) is s and not A.enabled(s["cid"]):drop(A,s["cid"])
    except asyncio.CancelledError:pass
    except Exception:LOG.exception("Ludo worker failed");drop(A,s["cid"])
def begin(A,s):
    cancel(s);now=time.monotonic();s.update(phase="playing",world=rules.new(sorted(s["seats"].values())),begun=now,lastSeen={p:now for p in s["players"] if p>0},turnBy=now+TURN_SECONDS,cpuAt=now+.7,note="ارم النرد في دورك ثم اختر قطعة مضيئة.",rev=s["rev"]+1)
    s["timer"]=asyncio.create_task(worker(A,s))
def drop(A,cid):
    s=SESSIONS.pop(cid,None)
    if not s:return
    cancel(s);s.update(phase="finished",rev=s["rev"]+1,result=dict(winner=None,name="",reason="أوقفت الإدارة الألعاب.",points=0));live.close(s,s["result"]["reason"])
async def finish(A,s,winner,reason):
    if SESSIONS.get(s["cid"]) is not s:return
    ranked=s["cid"]<0 and s["phase"]=="playing" and s["mode"]=="human"
    SESSIONS.pop(s["cid"],None);cancel(s)
    name=next((s["players"][p] for p,x in s["seats"].items() if x==winner),"")
    s.update(phase="finished",rev=s["rev"]+1,note=reason,replay_until=time.monotonic()+180,result=dict(winner=winner,name=name,reason=reason,points=3 if ranked and winner is not None else 0))
    live.close(s,reason)
    if ranked:
        owner=int(A.CORE.get("OWNER_ID",0) or 0)
        for p,x in s["seats"].items():
            if p<=0 or p==owner:continue
            pts=3 if x==winner else -1 if winner is not None or x in s["world"]["forfeits"] else 0
            A.CORE["game_record"](s["cid"],"ludo:"+s["id"],p,s["players"][p],GAME,pts,x==winner)
    if s["mid"]:
        try:await s["bot"].edit_message_text(chat_id=s["cid"],message_id=s["mid"],text="🎲 انتهت لودو. "+reason+(f"\nالفائز: {name}" if name else ""))
        except Exception:LOG.debug("Result message unavailable")
async def leave(A,s,uid,reason):
    if uid not in s["players"]:s["watchers"].pop(uid,None);return
    if s["phase"]=="lobby":
        if uid==s["host"]:await finish(A,s,None,reason)
        else:s["players"].pop(uid);s["seats"].pop(uid);s["rev"]+=1
    elif s["phase"]=="playing":
        arena_voice.end(s);rules.forfeit(s["world"],s["seats"][uid]);s["rev"]+=1
        if s["world"]["winner"] is not None:await finish(A,s,s["world"]["winner"],reason)
        else:s["turnBy"]=time.monotonic()+TURN_SECONDS
async def replay(A,s,user):
    if user.id not in s["players"] or live.code_guest(s,user.id) or not s["result"] or time.monotonic()>=s.get("replay_until",0):raise live.Denied("الإعادة متاحة بعد انتهاء المباراة.")
    n=SESSIONS.get(s["cid"])
    if not n:
        n=build(A,s["bot"],s["cid"],user,s["id"],s["size"])
        if n["cid"]<0:
            try:
                await invite(n)
                if n["phase"]=="lobby":arm_lobby(A,n)
            except Exception:drop(A,n["cid"]);raise
    if n.get("replay_from")!=s["id"]:raise live.Denied("هناك مباراة أخرى مفتوحة.")
    return {"go":n["id"],"state":room_view(n,user.id)}
async def play(A,s,user,action,body):
    uid=user.id;player=uid in s["players"]
    if player and s["phase"]=="playing" and s["seats"][uid] not in s["world"]["forfeits"]:s["lastSeen"][uid]=time.monotonic()
    if s["phase"]=="lobby" and waiting.remaining(s)<=0:await finish(A,s,None,"انتهت مهلة الدعوة.")
    if action=="replay":return await replay(A,s,user)
    if action=="state":return room_view(s,uid,body.get("chatSeen"))
    if not active(A,s):raise live.Denied("انتهت المباراة.")
    if action=="set_entry":
        if uid!=s["host"] or type(body.get("open")) is not bool:raise live.Denied("التحكم بالدخول لصاحب الدعوة.")
        s["entryOpen"]=body["open"];s["rev"]+=1;return room_view(s,uid)
    if action=="chat":
        if s["phase"]!="playing" or s["cid"]>=0 or not(player or watching(s,uid)):raise live.Denied("الدردشة للمشاركين والمتفرجين داخل المباراة.")
        live.store_chat(s,uid,body.get("text"));s["chatVersion"]=s.get("chatVersion",0)+1
        if not player:
            names=s.setdefault("chatNames",{});names[uid]=A.uidname(user)
            active_names={p for p,_ in s["messages"]};s["chatNames"]={p:n for p,n in names.items() if p in active_names}
        if len(s["sent"])>WATCH_CAP*3:s["sent"]={p:t for p,t in s["sent"].items() if p in s["players"] or p in s["watchers"]}
        return room_view(s,uid)
    if s["phase"]=="lobby":
        if action=="join":
            if s["cid"]>=0 or s["mode"]!="human" or not s["entryOpen"] or not add(s,uid,A.uidname(user)):raise live.Denied("لا يوجد مقعد متاح.")
            if len(s["players"])==s["size"]:begin(A,s)
            else:s["rev"]+=1
        elif uid!=s["host"]:raise live.Denied("الاختيار لصاحب الدعوة.")
        elif body.get("rev")!=s["rev"]:return room_view(s,uid)
        elif action in ("human","computer"):
            size=body.get("size",2)
            if type(size) is not int or size not in (2,3,4) or len(s["players"])!=1 or (action=="human" and s["cid"]>=0):raise live.Denied("اختيار عدد اللاعبين غير متاح.")
            s.update(mode=action,size=size,rev=s["rev"]+1)
            if action=="computer":
                for i in range(size-1):add(s,CPU-i,"الكمبيوتر "+str(i+1))
                begin(A,s)
        elif action=="cancel":await finish(A,s,None,"ألغيت المباراة.")
        else:raise live.Denied("اختر عدد اللاعبين.")
        return room_view(s,uid)
    if not player or s["seats"][uid] in s["world"]["forfeits"]:raise live.Denied("المشاهد لا يتحكم باللعبة.")
    if action=="resign":await leave(A,s,uid,"انسحب أحد اللاعبين.");return room_view(s,uid)
    if action not in ("roll","move"):raise live.Denied("إجراء غير متاح.")
    if body.get("rev")!=s["rev"]:return room_view(s,uid)
    slot=s["seats"][uid]
    try:step(s,slot,action,body.get("piece"))
    except ValueError:raise live.Denied("انتظر دورك أو اختر قطعة متاحة.") from None
    if s["world"]["winner"] is not None:await finish(A,s,s["world"]["winner"],"اكتملت المباراة.")
    return room_view(s,uid)
