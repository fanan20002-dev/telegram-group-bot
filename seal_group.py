"""Two-player, group-only Seal rounds; identity comes from lounge dispatch."""
import math
import re
import secrets
import time
import unicodedata
from collections import deque

from arena_waiting import GROUP_WAIT_SECONDS

ROOMS = {}
CAP = 400
RETAIN_SECONDS = 300
MAX_PLAY_SECONDS = 600
INTERMISSION_SECONDS = 2.5
MATCH_PHASES = ("playing", "intermission")
RESUMABLE_PHASES = ("lobby", *MATCH_PHASES)
ID = re.compile(r"[a-f0-9]{24}")
DIRECTIONS = ("up", "down", "left", "right")


def clean(text, limit):
    return " ".join("".join(c for c in str(text or "") if unicodedata.category(c) not in ("Cc", "Cf", "Cs") or c.isspace()).split())[:limit]


def get(room):
    return ROOMS.get(room) if isinstance(room, str) and ID.fullmatch(room) else None


def close(room, now, *, winner=None, reason=None, phase="closed"):
    room.update(phase=phase, winner=winner, reason=reason, expiry=now+RETAIN_SECONDS)


def tick(room, now):
    if room["phase"] == "lobby" and now >= room["deadline"]:
        close(room, now, reason="expired")
    elif room["phase"] == "intermission":
        if now >= room["deadline"]:
            import seal_match
            board = seal_match.next_stage(room["board"], now=now)
            room.update(phase="playing", board=board, stage=board["stage"],
                        deadline=now+MAX_PLAY_SECONDS)
    elif room["phase"] == "playing":
        import seal_match
        deadline = room["deadline"]
        seal_match.tick(room["board"], min(now,deadline))
        board = room["board"]
        winner, status = board.get("winner"), board["status"]
        if status == "cleared" and board["stage"] < seal_match.STAGES:
            room.update(phase="intermission", deadline=now+INTERMISSION_SECONDS)
        elif winner in ("runner","hunter"):
            close(room, now, phase="finished", winner=winner, reason=status)
        elif now >= deadline:
            close(room, now, phase="finished", winner="hunter", reason="time")


def sweep(now):
    for key, room in tuple(ROOMS.items()):
        if room["phase"] in ("lobby", "intermission") and now >= room["deadline"]+RETAIN_SECONDS:
            # An abandoned invitation or transition has no match result.
            ROOMS.pop(key,None)
        elif room["phase"]=="playing" and now >= room["deadline"]+RETAIN_SECONDS:
            # Save genuine completed outcomes before removing abandoned state.
            tick(room,now)
            record(room["owner_api"],room)
            ROOMS.pop(key,None)
        elif room.get("expiry", math.inf) <= now:
            ROOMS.pop(key,None)


def drop(cid):
    for key, room in tuple(ROOMS.items()):
        if room["cid"]==cid:
            ROOMS.pop(key,None)


def invite_url(bot, room):
    username=getattr(bot,"username",None)
    if isinstance(username,str) and re.fullmatch(r"[A-Za-z0-9_]{4,64}",username):
        return f"https://t.me/{username}?start=lounge_seal_{room['id']}"
    return None


def can_open(room, uid, now=None):
    now=time.monotonic() if now is None else now
    return (room["phase"]=="lobby" and now < room["deadline"]
            or uid in room["players"] and room["phase"] in MATCH_PHASES
               and now < room["deadline"]+RETAIN_SECONDS)


def record(A, room):
    if room["phase"]!="finished" or room.get("saved"):
        return
    for uid, player in room["players"].items():
        won=player["role"]==room["winner"]
        A.CORE["game_record"](room["cid"], "seal:"+room["id"], uid, player["name"], "seal", 3 if won else -1, won)
    room["saved"]=True


def player(A,user,role):
    return {"role":role,"name":clean(A.uidname(user),80) or "لاعب"}


def view(bot, room, uid, now):
    import seal_match
    phase=room["phase"]
    left=math.ceil(max(0,room["deadline"]-now)) if phase in RESUMABLE_PHASES else 0
    url=invite_url(bot,room) if phase=="lobby" and room["host"]==uid else None
    invite={"url":url,"left":left,"remaining":1,"waiting":True} if url else None
    return dict(room=room["id"], phase=phase, role=room["players"][uid]["role"],host=room["host"]==uid,
                players=[dict(p,mine=k==uid) for k,p in room["players"].items()],left=left,stage=room["stage"],invite=invite,
                chat=[dict(id=i,name=room["players"][k]["name"],text=t,mine=k==uid) for i,k,t in room["chat"]],
                board=seal_match.view(room["board"]) if room.get("board") else None,winner=room.get("winner"),reason=room.get("reason"))


def dispatch(A,bot,cid,user,action,body,denied):
    uid,now=user.id,time.monotonic()
    if action=="seal_create":
        sweep(now)
        for room in ROOMS.values():
            if room["cid"]==cid and uid in room["players"] and room["phase"] in RESUMABLE_PHASES:
                tick(room,now)
                record(A,room)
                if room["phase"] in RESUMABLE_PHASES:
                    return {"sealRoom":room["id"]}
        if len(ROOMS)>=CAP:
            raise denied("المتاهة مشغولة الآن. جرّب مجددًا بعد قليل.")
        stage=body.get("stage",1)
        if type(stage) is not int or not 1<=stage<=30:raise denied("اختر مرحلة من ١ إلى ٣٠.")
        key=secrets.token_hex(12)
        ROOMS[key]=dict(id=key,cid=cid,host=uid,players={uid:player(A,user,"runner")},
                       owner_api=A,stage=stage,phase="lobby",deadline=now+GROUP_WAIT_SECONDS,chat=deque(maxlen=40),sent={},seq=0)
        return {"sealRoom":key}
    room=get(body.get("room"))
    if (not room or room["cid"]!=cid or
            (room["phase"]=="intermission" and now >= room["deadline"]+RETAIN_SECONDS)):
        raise denied("جلسة المتاهة غير متاحة لهذا القروب.")
    # Only a verified group member with the invitation can fill the second seat.
    if uid not in room["players"]:
        if action!="seal_state" or room["phase"]!="lobby" or now>=room["deadline"]:
            raise denied("انتهت مهلة الانضمام أو اكتمل عدد اللاعبين.")
        import seal_match
        board=seal_match.create(stage=room["stage"],now=now)
        room["players"][uid]=player(A,user,"hunter")
        room.update(phase="playing",board=board,deadline=now+MAX_PLAY_SECONDS)
    tick(room,now)
    if action=="seal_leave":
        if room["phase"]=="lobby":
            close(room,now,reason="cancelled")
        elif room["phase"] in MATCH_PHASES:
            winner="hunter" if room["players"][uid]["role"]=="runner" else "runner"
            close(room,now,phase="finished",winner=winner,reason="withdrawal")
    elif action=="seal_move" and room["phase"]=="playing":
        import seal_match
        direction=body.get("direction")
        if "direction" not in body or direction is not None and direction not in DIRECTIONS:
            raise denied("اتجاه غير صالح.")
        seal_match.input_direction(room["board"],room["players"][uid]["role"],direction,now)
        tick(room,now)
    elif action=="seal_chat":
        if room["phase"] not in MATCH_PHASES:
            raise denied("المحادثة متاحة للاعبين أثناء الجولة فقط.")
        raw=body.get("text")
        if not isinstance(raw,str) or not 1<=len(raw)<=300 or not (message:=clean(raw,300)):
            raise denied("اكتب من حرف إلى ٣٠٠ حرف.")
        if now-room["sent"].get(uid,-10)<.65:
            raise denied("انتظر لحظة قبل إرسال رسالة أخرى.")
        room["sent"][uid]=now
        room["seq"]+=1
        room["chat"].append((room["seq"],uid,message))
    record(A,room)
    return {"sealState":view(bot,room,uid,now)}
