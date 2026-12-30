"""Two- or three-player Color Control, on the existing private arena bridge."""
import asyncio
import arena_waiting as waiting
from collections import Counter, deque
import logging
import re
import random
import time
import uuid

import arena_voice
import arena_color_voice as voice

log = logging.getLogger("groupbot.colors")
SIDE = 8
CELLS = SIDE * SIDE
ROUND = 30
LOBBY = waiting.GROUP_WAIT_SECONDS
BASES = {2:(0,63),3:(0,7,59)}
ACTIVE = {}


def adjacent(i):
    r,c=divmod(i,SIDE)
    return tuple(y*SIDE+x for y,x in ((r-1,c),(r+1,c),(r,c-1),(r,c+1)) if 0<=x<SIDE and 0<=y<SIDE)


NEIGHBORS=tuple(adjacent(i) for i in range(CELLS))


def join_open(room):
    return (not room["solo"] and len(room["players"])<room["size"]
            and (room["phase"]=="lobby" or room["phase"]=="playing" and room["size"]==3)
            and time.monotonic()<room["deadline"])


def allowed(room, uid):
    return uid in room["players"] or (uid not in room.get("departed",()) and join_open(room))


def opened(room,uid):
    return uid in room["players"] or room.get("group_open",{}).get(uid,0)>time.monotonic()


async def enter_from_group(A,up,ctx,key):
    room=A.live.ROOMS.get(key)
    q,chat,user=up.callback_query,up.effective_chat,up.effective_user
    if (not room or room.get("kind")!="color_control" or not A.groupchat(chat) or not user or chat.id!=room["cid"]
            or room["phase"]=="finished" or (time.monotonic()>=room["deadline"])
            or not allowed(room,user.id) or not await A.valid(ctx.bot,chat,user)):
        return await q.answer("انضم من رسالة الدعوة في القروب نفسه. قد تكون الدعوة انتهت أو المقاعد اكتملت.",show_alert=True)
    if A.live.ROOMS.get(key) is not room or room["phase"]=="finished" or (time.monotonic()>=room["deadline"]) or not allowed(room,user.id):
        return await q.answer("الدعوة غير متاحة الآن.",show_alert=True)
    passes=room["group_open"]
    now=time.monotonic()
    for uid,expiry in tuple(passes.items()):
        if expiry<=now:passes.pop(uid,None)
    if len(passes)>=128 and user.id not in passes:
        passes.pop(next(iter(passes)))
    passes[user.id]=now+65
    await q.answer(url=f"https://t.me/{ctx.bot.username}?start=arena_{key}", cache_time=0)


def invite_text(room):
    if room["phase"]=="playing":
        return "🎨 سيطرة الألوان · بقي مقعد واحد\nانضم قبل انتهاء الجولة الحالية من القروب نفسه."
    return f"🎨 سيطرة الألوان · {waiting.WAITING_TITLE}\nدعوة من {room['names'][room['host']]}. " + (
        f"العدد: {room['size']} · الجولة ٣٠ ثانية. انضم خلال أربع دقائق من القروب نفسه.")


async def share(A,room,user,denied):
    now=time.monotonic()
    if (ACTIVE.get(room["cid"]) is not room or not join_open(room) or user.id not in room["players"]):
        raise denied("المشاركة متاحة للاعبين قبل اكتمال المقاعد.")
    if now-room["shared_at"]<12:
        raise denied("الدعوة موجودة بالقروب. انتظر قليلًا قبل إعادة نشرها.")
    room["shared_at"]=now
    await room["bot"].send_message(chat_id=room["cid"],text=invite_text(room),
                                   reply_markup=A.live.invitation_markup(room,"color_control"))
    return dict(view(room,user.id),shared=True)


def arm(A, room, delay):
    if room.get("timer"):
        room["timer"].cancel()
    room["timer"] = asyncio.get_running_loop().call_later(delay, timed, A, room)


def timed(A,room):
    if ACTIVE.get(room["slot"]) is not room:
        return
    if not A.enabled(room["cid"]):
        finish(A,room,"أوقف المالك الألعاب في هذا القروب.",False)
    elif room["phase"]=="playing":
        finish(A,room,"انتهت الجولة.",True)
    else:
        finish(A,room,"انتهت الدعوة قبل اكتمال الجولة.",False)


def record_points(A,room,uid,points):
    if room["cid"]>=0 or room["solo"] or uid<=0:
        return
    try:
        A.CORE["game_record"](room["cid"],room["id"],uid,room["names"][uid],"color_control",points,points==3)
    except Exception:
        log.exception("Unable to record Color Control score")


def finish(A,room,reason,score):
    cid=room["cid"]
    if ACTIVE.get(room["slot"]) is not room or room["phase"]=="finished":
        return
    ACTIVE.pop(room["slot"],None)
    if room.get("timer"):
        room["timer"].cancel()
    if room.get("bot_timer"):
        room["bot_timer"].cancel()
    room["phase"]="finished"
    if score:
        totals = counts(room)
        eligible={uid:color for uid,color in room["players"].items() if uid not in room.get("departed",())}
        colors=set(eligible.values()) if not room["solo"] else set(totals)
        highest=max((totals[color] for color in colors),default=0)
        room["winners"]=[color for color in colors if totals[color]==highest]
        for uid,color in eligible.items():
            top=color in room["winners"]
            record_points(A,room,uid,3 if top and len(room["winners"])==1 else 0 if top else -1)
    A.live.close(room,reason)


def window_left(A,room,uid,reason):
    if room["phase"]=="lobby":
        if uid==room["host"]:
            finish(A,room,"أغلق المضيف النافذة؛ أُلغيت الدعوة.",False)
        else:
            arena_voice.end(room)
            for field in ("players","names","sent","group_open"):room[field].pop(uid,None)
            room["messages"].clear()
    elif room["phase"]=="playing":
        record_points(A,room,uid,-1)
        arena_voice.end(room)
        remaining=set(room["players"])-room.get("departed",set())
        if room["solo"] or len(remaining)<2:
            finish(A,room,reason,not room["solo"] and bool(remaining))


def drop(A,cid):
    for room in tuple(ACTIVE.values()):
        if room["cid"]==cid:
            finish(A,room,"أوقف المالك الألعاب في هذا القروب.",False)


def bot_tick(A,room):
    if ACTIVE.get(room["slot"]) is not room or room["phase"]!="playing":
        return
    now=time.monotonic()
    if now>=room["deadline"] or not A.enabled(room["cid"]):
        timed(A,room)
        return
    board=room["board"]
    candidates=[i for i,color in enumerate(board) if color!=2 and i not in BASES[2]
                and any(board[j]==2 for j in NEIGHBORS[i])]
    if candidates:
        # A moderate pace and a slight preference for contested cells.
        move=max(candidates,key=lambda i:random.random()+(.28 if board[i]==1 else 0))
        board[move]=2;room["seq"]+=1
        update_near(room,now)
    room["bot_timer"]=asyncio.get_running_loop().call_later(.54,bot_tick,A,room)


async def create(A, bot, cid, user, size, denied):
    if type(size) is not int or size not in (1,2,3):
        raise denied("اختر اللعب الفردي أو لاعبين أو ثلاثة.")
    solo=size==1;slot=(cid,user.id) if solo else cid
    if not A.enabled(cid):
        raise denied("الألعاب متوقفة في هذا القروب.")
    if solo and slot in ACTIVE:
        return ACTIVE[slot]["id"]
    if slot in ACTIVE:
        raise denied("توجد دعوة أو جولة لسيطرة الألوان في هذا القروب. انضم من الدعوة أو انتظر نهايتها.")
    if len(ACTIVE)>=500:
        raise denied("توجد جولات كثيرة الآن. جرّب بعد قليل.")
    from types import SimpleNamespace
    from telegram.constants import ChatType
    room=dict(id=uuid.uuid4().hex[:20],cid=cid,bot=bot,chat=SimpleNamespace(id=cid,type=ChatType.SUPERGROUP),
              kind="color_control",size=size,solo=solo,slot=slot,host=user.id,players={user.id:1},names={user.id:A.uidname(user)},
              phase="lobby",deadline=time.monotonic()+LOBBY,board=[0]*CELLS,turns={},seq=0,
              messages=deque(maxlen=46),sent={},members={},near=0,winners=[],timer=None,group_open={},shared_at=time.monotonic())
    ACTIVE[slot]=room
    if solo:
        A.live.invitation(room,"color_control")
        room["phase"]="playing";room["deadline"]=time.monotonic()+ROUND
        for color,base in enumerate(BASES[2],1):room["board"][base]=color
        arm(A,room,ROUND)
        room["bot_timer"]=asyncio.get_running_loop().call_later(.54,bot_tick,A,room)
        return room["id"]
    try:
        keyboard=A.live.invitation(room,"color_control")
        sent=await bot.send_message(chat_id=cid,text=invite_text(room),reply_markup=keyboard)
        room["inviteMessage"]=getattr(sent,"message_id",None)
        if not A.enabled(cid) or ACTIVE.get(slot) is not room:
            raise denied("الألعاب متوقفة في هذا القروب.")
        arm(A,room,waiting.remaining(room))
    except BaseException:
        if ACTIVE.get(slot) is room:
            drop(A,cid)
        raise
    return room["id"]


def counts(room):
    total=Counter(room["board"])
    return {k:total[k] for k in ((1,2) if room["solo"] else room["players"].values())}


def update_near(room, now):
    if room["near"] or room["phase"]!="playing":
        return
    lead=sorted(counts(room).items(), key=lambda x:x[1],reverse=True)
    first,n = lead[0]
    if n>=35 or (room["deadline"]-now<=7 and n-lead[1][1]>=3):
        room["near"]=first


def view(room, uid, call=None):
    seats = room["players"]
    total = counts(room)
    names=[dict(color=color,name=room["names"][pid],score=total[color],left=pid in room.get("departed",())) for pid,color in seats.items()]
    if room["solo"]:names.append(dict(color=2,name="البوت",score=total[2]))
    output=dict(phase=room["phase"], size=room["size"], solo=room["solo"], host=uid==room["host"], mine=seats.get(uid,0),
                players=names,
                left=max(0,round(room["deadline"]-time.monotonic(),2)), near=room["near"], bases=BASES[max(2,room["size"])],
                seq=room["seq"], result=room.get("ended"), winners=room["winners"],
                canShare=uid in seats and join_open(room), canJoin=uid not in seats and join_open(room))
    if uid in seats:
        output["board"]=room["board"][:]
        if len(seats)>=2 and room["phase"] in ("lobby","playing"):
            output["chat"]=[dict(color=seats[sender],name=room["names"][sender],text=text,mine=sender==uid)
                            for sender,text in room["messages"] if sender in seats]
        if call:
            output["voice"]=call
    return output


def sync_invite(A,room):
    mid=room.get("inviteMessage")
    if type(mid) is not int or room["size"]!=3 or room["phase"]!="playing":
        return
    previous=room.get("inviteEdit")
    async def edit():
        if previous:
            await previous
        if room["phase"]!="playing":return
        free=join_open(room)
        text=invite_text(room) if free else "🎨 سيطرة الألوان · الجولة جارية واكتملت المقاعد"
        try:
            await room["bot"].edit_message_text(chat_id=room["cid"],message_id=mid,text=text,
                reply_markup=A.live.invitation_markup(room,"color_control") if free else None)
        except Exception:
            log.debug("Color Control invitation could not be updated")
    room["inviteEdit"]=asyncio.create_task(edit())


def begin(A,room,now):
    room["phase"]="playing"
    room["deadline"]=now+ROUND
    for color in room["players"].values():
        room["board"][BASES[room["size"]][color-1]]=color
    arm(A,room,ROUND)
    sync_invite(A,room)


def play(A,room,user,action,body,denied):
    now=time.monotonic()
    uid=user.id
    seats=room["players"]
    if room["phase"]!="finished" and now>=room["deadline"]:
        timed(A,room)
    if room["phase"]=="finished":
        if uid not in seats:
            raise denied("انتهت الدعوة.")
        return view(room,uid)
    if action=="join":
        if uid not in seats:
            if not join_open(room) or not opened(room,uid) or uid in room.get("departed",()):
                raise denied("الانضمام من دعوة القروب قبل اكتمال المقاعد.")
            color=next(i for i in range(1,room["size"]+1) if i not in seats.values())
            seats[uid]=color
            room["names"][uid]=A.uidname(user)
            if room["phase"]=="lobby" and room["cid"]<0 and len(seats)>=2:
                begin(A,room,now)
            elif room["phase"]=="playing":
                room["board"][BASES[room["size"]][color-1]]=color
                room["seq"]+=1
                sync_invite(A,room)
    elif action=="state" and uid not in seats:
        return view(room,uid)
    elif uid not in seats:
        raise denied("اضغط انضمام قبل المشاركة.")
    elif action=="leave":
        if room["phase"]!="lobby":
            raise denied("الجولة جارية.")
        if uid==room["host"]:
            finish(A,room,"ألغى المضيف الدعوة.",False)
            return view(room,uid)
        arena_voice.end(room)
        seats.pop(uid,None); room["names"].pop(uid,None); room["sent"].pop(uid,None);room["group_open"].pop(uid,None)
        room["messages"].clear()
        return view(room,uid)
    elif action=="start":
        if uid!=room["host"]:
            raise denied("هذا الزر متاح للمضيف فقط.")
        if room["phase"]=="playing":
            return view(room,uid)
        if room["phase"]!="lobby" or len(seats)<2:
            raise denied("تبدأ الجولة بعد انضمام لاعب آخر.")
        begin(A,room,now)
    elif action=="claim":
        cell=body.get("cell"); color=seats[uid]; board=room["board"]
        if room["phase"]!="playing":
            raise denied("الجولة لم تبدأ.")
        if type(cell) is not int or not 0<=cell<CELLS or cell in BASES[max(2,room["size"])]:
            raise denied("اختر مربعًا بجوار لونك. مربعات البداية محمية.")
        if board[cell]==color or not any(board[i]==color for i in NEIGHBORS[cell]):
            raise denied("وسّع لونك إلى مربع ملاصق.")
        if now-room["turns"].get(uid,-10)<.19:
            raise denied("انتظر لحظة قبل التلوين التالي.")
        board[cell]=color
        room["turns"][uid]=now
        room["seq"]+=1
    elif action=="chat":
        text=body.get("text")
        if len(seats)<2 or not isinstance(text,str) or not 1<=len(text.strip())<=220:
            raise denied("الرسالة من حرف إلى ٢٢٠ حرفًا، بعد انضمام لاعب آخر.")
        if now-room["sent"].get(uid,-10)<.65:
            raise denied("انتظر لحظة قبل إرسال رسالة أخرى.")
        room["sent"][uid]=now
        text=re.sub(r"[\u202a-\u202e\u2066-\u2069]","",text.strip())
        if text:
            room["messages"].append((uid,text))
    elif action!="state" and not action.startswith("voice_"):
        raise denied("تغيّرت حالة الجولة.")
    update_near(room,now)
    if room["solo"]:
        if action.startswith("voice_"):
            raise denied("المكالمة متاحة داخل جولات اللاعبين فقط.")
        return view(room,uid)
    try:
        call=voice.update(room,uid,action,body)
    except ValueError:
        raise denied("تغيّرت حالة المكالمة. تأكّد من اكتمال اللاعبين وحاول مرة ثانية.")
    return view(room,uid,call)
