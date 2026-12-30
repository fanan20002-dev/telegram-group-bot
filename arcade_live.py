"""Telegram Mini App bridge. All room access runs on the bot's own event loop."""
import asyncio
import json
import logging
import os
import re
import secrets
import time
from urllib.parse import urlencode
import arena_voice
import arcade_usage
import arcade_season
import arena_finish as ending
import arena_colors as color
import arena_bank as bank
from collections import deque
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo

log = logging.getLogger("groupbot.arena")
ROOMS = {}
LOOP = None
BOT = None
A = None
REMATCH_WINDOW = 180
REMATCH_REPLY = 30


def bind(arcade, bot=None):
    global LOOP, A, BOT
    BOT = bot
    LOOP = asyncio.get_running_loop()
    A = arcade


class Denied(Exception):
    pass


class Expired(Denied):
    pass


CODE_ALPHABET="23456789ABCDEFGHJKLMNPQRSTUVWXYZ"

def new_invite_code():
    used={s.get("invite_code") for s in ROOMS.values()}
    while True:
        code="".join(secrets.choice(CODE_ALPHABET) for _ in range(8))
        if code not in used:return code


def invite_host(s):
    return s.get("a") if s["kind"]=="xo" else s.get("host",s.get("starter"))


def invite_seats(s):
    if s["kind"]=="question_bank":return None  # no fixed player count
    if s["kind"]=="xo":return 1-int(any(uid!=s.get("a") for uid in s.get("ready",{})))
    return max(0,s.get("size",2)-len(s.get("players",{})))


def invite_waiting(s):
    return s["phase"]==("invite" if s["kind"]=="xo" else "lobby")


def invite_open(s):
    if s["cid"]>=0 or "ended" in s or not A.enabled(s["cid"]):return False
    kind=s["kind"]; phase=s["phase"]
    left=invite_seats(s)
    if left is not None and left<1:return False
    if kind=="question_bank" and phase in bank.CHAT_PHASES:return True
    if s.get("deadline",0)<=time.monotonic():return False
    if kind=="xo":return phase=="invite"
    if kind=="color_control":return color.join_open(s)
    if phase!="lobby":return False
    if kind=="pool":return s.get("mode")=="human"
    if kind in ("carrom","hockey"):return s.get("entryOpen",True) and s.get("mode") in ("human","doubles")
    if kind=="million":return s.get("mode")=="duel"
    return kind=="question_bank"


def lookup_code(value,cid=None):
    if not isinstance(value,str):return None
    code=value.strip().upper()
    if len(code)!=8 or not all(c in CODE_ALPHABET for c in code):return None
    return next((s for s in ROOMS.values() if s.get("invite_code")==code
                 and (cid is None or s["cid"]==cid) and invite_open(s)),None)


def code_url(s):
    code=s["invite_code"]
    username=s["bot"].username
    short=os.getenv("GAME_MINI_APP_SHORT_NAME","").strip()
    if re.fullmatch(r"[A-Za-z0-9_]{3,30}",short):
        return f"https://t.me/{username}/{short}?startapp=j_{code}"
    return f"https://t.me/{username}?start=arena_j{code}"


def reservations(s):
    now=time.monotonic()
    holds=s.setdefault("code_reservations",{})
    for uid,(until,guest,auto) in tuple(holds.items()):
        if now>=until and not has_page_seat(s,uid):
            holds.pop(uid,None)
    return holds


def unseated_holds(s):
    return {uid for uid in reservations(s) if not has_page_seat(s,uid)}


def has_spare_seat(s,uid):
    left=invite_seats(s)
    held=unseated_holds(s)
    return uid in held or left is None or len(held)<left


def invite_data(s,uid):
    if not invite_open(s) or uid!=invite_host(s) and not has_page_seat(s,uid):return None
    if code_guest(s,uid) or not s.get("invite_code"):return None
    waiting=invite_waiting(s)
    left=invite_seats(s)
    return {"code":s["invite_code"],"url":code_url(s),"left":seconds(s) if waiting else 0,
            "remaining":left,"waiting":waiting,"used":left is not None and not has_spare_seat(s,uid)}


def claim_code(s,user,guest=False,auto=False):
    uid=user.id
    if (user.is_bot or uid in s.get("departed",()) or not invite_open(s)
            or muted(s["cid"],uid)):return False
    if uid==invite_host(s):return not guest
    if has_page_seat(s,uid):return not guest or bool(code_guest(s,uid))
    holds=reservations(s)
    if uid not in holds and (len(unseated_holds(s))>=512 or not has_spare_seat(s,uid)):
        return False
    ttl=time.monotonic()+45
    if invite_waiting(s) or s["kind"]=="color_control":
        ttl=min(s["deadline"],ttl)
    holds[uid]=(ttl,user if guest else None,auto or (uid in holds and holds[uid][2]))
    if s["kind"]=="color_control":s.setdefault("group_open",{})[uid]=ttl
    return True


def reservation_for(s,uid):
    hold=s.get("code_reservations",{}).get(uid)
    if hold and (time.monotonic()<hold[0] or has_page_seat(s,uid)):return hold
    return None


def code_guest(s,uid):
    if uid in s.get("departed",()):return None
    hold=reservation_for(s,uid)
    return hold[1] if hold else None


def prepare_invited_user(s,user,*,guest=False):
    if not claim_code(s,user,guest,auto=True):return False
    if s["kind"]=="question_bank":s.get("bank_guests",{}).pop(user.id,None)
    if not guest:s["members"][user.id]=(time.monotonic()+20,user)
    return True


def game_path(s):
    prefix={"color_control":"colors","pool":"pool","carrom":"carrom","hockey":"hockey","question_bank":"bank"}.get(s["kind"],"arena")
    return f"/{prefix}/?"+urlencode({"room":s.get("room",s["id"])})


async def open_invite_link(uid,value):
    s=lookup_code(value)
    watching=False
    hockey=getattr(A,"hockey",None)
    if not s and hockey:
        s=hockey.watch_code(value)
        watching=s is not None
    if not s or not BOT:raise Expired("انتهت الدعوة أو اكتمل العدد.")
    try:
        cm=await asyncio.wait_for(BOT.get_chat_member(s["cid"],uid),4)
        user=cm.user
    except Exception:
        raise Denied("تعذر التحقق من دخول الجولة.")
    if user.id!=uid or user.is_bot or muted(s["cid"],uid) or not ((A.enabled(s["cid"]) and hockey.watch_open(s)) if watching else invite_open(s)):
        raise Denied("لا يمكنك الانضمام لهذه الجولة.")
    if cm.status=="left":guest=True
    elif cm.status in ("member","administrator","creator") or (cm.status=="restricted"
              and cm.is_member and cm.can_send_messages):guest=False
    else:raise Denied("لا يمكنك الانضمام لهذه الجولة.")
    if watching:
        if not hockey.admit_watch(s,user,guest):raise Expired("انتهت الدعوة أو اكتمل العدد.")
    elif not prepare_invited_user(s,user,guest=guest):raise Expired("انتهت الدعوة أو اكتمل العدد.")
    return {"path":game_path(s)}

def invitation(s, kind):
    s.update(kind=kind, members={}, ready={}, messages=deque(maxlen=60), sent={}, pages={}, departed=set(),invite_code=new_invite_code() if s.get("cid",-1)<0 else None)
    if kind=="xo" and s.get("chat") is not None:s["auto_accept_host"]=True
    ROOMS[s["id"]] = s
    return invitation_markup(s,kind)


def invitation_markup(s, kind):
    text = {"xo":"انضم إلى إكس أو","color_control":"انضم إلى سيطرة الألوان",
            "pool":"انضم إلى البلياردو","carrom":"انضم إلى الكيرم","hockey":"انضم إلى الهوكي أو شاهد المباراة",
            "question_bank":"انضم إلى بنك الأسئلة"}.get(kind,"انضم إلى مسابقة المليون")
    # For Bank and Colors this remains the same join link after play begins.
    url = code_url(s) if s.get("invite_code") else f"https://t.me/{s['bot'].username}?start=arena_{s['id']}"
    return InlineKeyboardMarkup([[InlineKeyboardButton(text, url=url)]])

def close(s, reason):
    key = s.get("room", s["id"])
    if ROOMS.get(key) is not s or "ended" in s:
        return
    arena_voice.end(s)
    s["messages"].clear()
    s["sent"].clear()
    s["ended"] = reason
    # Only a scored, two-player result may offer a rematch.
    ttl = 185 if s["kind"] in ("million","pool","carrom","hockey") and s.get("replay_until") else 75
    if s["kind"] == "xo" and s["phase"] == "finishing" and s.get("consented") and s.get("b"):
        s["rematch_until"] = time.monotonic() + REMATCH_WINDOW
        ttl = REMATCH_WINDOW + 15

    def expire():
        # The same Mini App URL may already point to a new round.
        if ROOMS.get(key) is s:
            ROOMS.pop(key, None)
    asyncio.get_running_loop().call_later(ttl, expire)


def allowed_seat(s, uid):
    if s["kind"] == "color_control":
        return color.allowed(s,uid)
    if s["kind"] == "pool":
        return A.pool.allowed(s,uid)
    if s["kind"] in ("carrom","hockey"):
        return getattr(A,s["kind"]).allowed(s,uid)
    if s["kind"] != "xo":
        return True
    return uid == s["a"] or uid == s.get("b") or (not s.get("b") and "ended" not in s)


async def launch(up, ctx, key):
    s = ROOMS.get(key)
    user=up.effective_user;uid=user.id
    by_code=False
    by_watch=False
    viewer_engine=None
    if not s and key.startswith("v") and getattr(A,"carrom",None):
        s=A.carrom.watch_room(key[1:])
        by_watch=s is not None
        if by_watch:viewer_engine=A.carrom
    hockey=getattr(A,"hockey",None)
    if not s and key.startswith("v") and hockey:
        s=hockey.watch_room(key[1:])
        by_watch=s is not None
        if by_watch:viewer_engine=hockey
    if not s and key.startswith("j"):
        s=lookup_code(key[1:])
        by_code=s is not None
        if not s and hockey:
            s=hockey.watch_code(key[1:])
            by_watch=s is not None
            if by_watch:viewer_engine=hockey
    unavailable="الدعوة غير متاحة أو استُخدمت. اطلب دعوة جديدة من صاحب الجلسة."
    if (not s or s["cid"]>0 or ("ended" in s and s.get("rematch_until",0)<=time.monotonic())
            or uid in s.get("departed",()) or (not by_watch and not allowed_seat(s,uid))
            or (s["kind"]=="color_control" and not by_code and not color.opened(s,uid))):
        return await up.effective_message.reply_text(unavailable)
    is_member=await A.valid(ctx.bot,s["chat"],user)
    if by_watch:
        if user.is_bot or muted(s["cid"],uid) or not A.enabled(s["cid"]):
            return await up.effective_message.reply_text(unavailable)
        if not is_member:
            try:
                cm=await asyncio.wait_for(ctx.bot.get_chat_member(s["cid"],uid),4)
                if cm.status!="left" or cm.user.id!=uid or cm.user.is_bot:
                    return await up.effective_message.reply_text(unavailable)
            except Exception:
                return await up.effective_message.reply_text(unavailable)
        watch_lookup=viewer_engine.watch_code if key.startswith("j") else viewer_engine.watch_room
        if watch_lookup(key[1:]) is not s or not viewer_engine.admit_watch(s,user,not is_member):
            return await up.effective_message.reply_text(unavailable)
        key=s["id"]
    elif by_code:
        if is_member:
            ok=prepare_invited_user(s,user)
        else:
            try:
                cm=await asyncio.wait_for(ctx.bot.get_chat_member(s["cid"],uid),4)
                ok=(cm.status=="left" and getattr(getattr(cm,"user",None),"id",uid)==uid
                    and prepare_invited_user(s,user,guest=True))
            except Exception:
                ok=False
        if not ok:return await up.effective_message.reply_text(unavailable)
        key=s.get("room",s["id"])
    elif not is_member:
        if s["kind"]!="question_bank" or s["phase"]!="lobby" or user.is_bot or muted(s["cid"],uid):
            return await up.effective_message.reply_text(unavailable)
        try:
            cm=await asyncio.wait_for(ctx.bot.get_chat_member(s["cid"],uid),4)
            if cm.status!="left" or cm.user.id!=uid or s["phase"]!="lobby" or "ended" in s:
                return await up.effective_message.reply_text(unavailable)
        except Exception:
            return await up.effective_message.reply_text(unavailable)
        s.setdefault("bank_guests",{})[uid]=(time.monotonic()+30,user)
    if s["kind"]=="question_bank":
        if is_member:s.get("bank_guests",{}).pop(uid,None)
        if uid not in s["players"] and not bank.can_join(s,uid):
            return await up.effective_message.reply_text(unavailable)
    if is_member:s["members"][uid] = (time.monotonic() + (6 if s["kind"]=="color_control" else 20), user)
    base = arena_voice.ORIGIN
    title = {"xo":"إكس أو","color_control":"سيطرة الألوان","pool":"البلياردو 8‑Ball","carrom":"الكيرم","hockey":"الهوكي الهوائي","question_bank":bank.LABEL}.get(s["kind"],"مسابقة المليون")
    prefix = {"color_control":"colors","pool":"pool","carrom":"carrom","hockey":"hockey","question_bank":"bank"}.get(s["kind"],"arena")
    button = InlineKeyboardButton("فتح " + title, web_app=WebAppInfo(url=f"{base}/{prefix}/?room={key}"))
    await up.effective_message.reply_text("🎮 " + title + " · افتح الصفحة للمشاركة في الجولة.",
                                          reply_markup=InlineKeyboardMarkup([[button]]))


def muted(cid, uid):
    db = A.db()
    return (db.execute("SELECT 1 FROM group_mutes WHERE chat_id=? AND user_id=?", (cid, uid)).fetchone()
            or db.execute("SELECT 1 FROM automatic_mutes WHERE chat_id=? AND user_id=? AND status='active' AND muted_until>?",
                          (cid, uid, A.CORE["now"]())).fetchone()
            or db.execute("SELECT 1 FROM tg_arcade_v4_mutes WHERE chat_id=? AND user_id=? AND expires_at>?",
                          (cid, uid, int(time.time()))).fetchone())


async def member(s, uid, *, fresh=False):
    if not allowed_seat(s, uid):
        raise Denied("هذه المواجهة خاصة باللاعبين فقط.")
    guest=code_guest(s,uid)
    if guest:return guest
    if s["kind"] in ("carrom","hockey"):
        viewer=await getattr(A,s["kind"]).watch_member(s,uid)
        if viewer:return viewer
    if s["kind"]=="question_bank" and uid in s.get("bank_guests",{}):
        expires,user=s["bank_guests"][uid]
        if time.monotonic()<expires:return user
        cm=await asyncio.wait_for(s["bot"].get_chat_member(chat_id=s["cid"],user_id=uid),4)
        if cm.user.id==uid and not cm.user.is_bot and cm.status=="left":
            s["bank_guests"][uid]=(time.monotonic()+30,cm.user)
            return cm.user
        s["bank_guests"].pop(uid,None)
        # Newly joined members now go through the normal membership check.
        if cm.status not in ("member","administrator","creator","restricted"):
            raise Denied("حسابك غير مسموح له بدخول هذه المسابقة.")
    cached = s["members"].get(uid)
    if not fresh and cached and time.monotonic() < cached[0]:
        return cached[1]
    cm = await asyncio.wait_for(s["bot"].get_chat_member(chat_id=s["cid"], user_id=uid), 4)
    if cm.user.id != uid or cm.user.is_bot or not (
        cm.status in ("creator", "administrator", "member") or
        (cm.status == "restricted" and cm.is_member and cm.can_send_messages)
    ):
        if uid in (s.get("a"), s.get("b")) or uid in s.get("players",{}):
            arena_voice.end(s)
        raise Denied("اللعب للأعضاء المسموح لهم بالمشاركة في القروب.")
    s["members"][uid] = (time.monotonic() + (6 if s["kind"]=="color_control" else 30), cm.user)
    return cm.user


def seconds(s):
    return max(0, round(s.get("deadline", 0) - time.monotonic(), 2))


def rematch(s, uid, action, body):
    """Resolve the two votes on the bot loop without yielding the group slot."""
    now, cid = time.monotonic(), s["cid"]
    offer = s.get("offer")
    if offer and (now >= offer["until"] or now - offer["seen"] > 12 or cid in A.MATCHES):
        s.pop("offer")
        s["reply"] = "missed"
        offer = None
    if now >= s["rematch_until"] or cid in A.MATCHES:
        return s
    if action == "state" and offer and uid == offer["sender"]:
        offer["seen"] = now
    if not action.startswith("rematch"):
        return s
    if body.get("stamp") != s["id"]:
        return s
    if action == "rematch" and not offer:
        s.pop("reply", None)
        s["offer"] = dict(id=A.nonce(), sender=uid, seen=now, until=min(now + REMATCH_REPLY, s["rematch_until"]))
        return s
    if not offer or body.get("offer") != offer["id"]:
        return s
    sender = uid == offer["sender"]
    if (action == "rematch_cancel" and sender) or (action == "rematch_decline" and not sender):
        s.pop("offer")
        s["reply"] = "cancelled" if sender else "declined"
    elif action == "rematch_accept" and not sender:
        players = (s["a"], s["b"])
        if any(muted(cid, player) or code_guest(s,player) for player in players):
            s.pop("offer")
            raise Denied("تعذرت مشاركة أحد اللاعبين.")
        # A fresh match ID keeps the score ledger independent. Do not copy
        # messages, microphone consent, voice tickets, moves or old timers.
        key = s.get("room", s["id"])
        new = {field:s[field] for field in ("bot","cid","chat","message_id","kind","a","b")}
        new.update(room=key, id=A.nonce(), names={p:s["names"][p] for p in players},
                   members={p:s["members"][p] for p in players}, ready={p:now for p in players},
                   points={p:0 for p in players}, sent={}, messages=deque(maxlen=60),
                   pages={p:s.get("pages",{}).get(p) for p in players},departed=set(),invite_code=new_invite_code(),
                   phase="board", slots=[""]*9, turn=s["a"], seq=0, deadline=now+180, consented=True)
        ROOMS[key] = A.MATCHES[cid] = new
        A.arm(new, 180)
        return new
    return s


def xo_view(s, uid):
    if not allowed_seat(s, uid):
        raise Denied("هذه المواجهة خاصة باللاعبين فقط.")
    phase = "finished" if "ended" in s else s["phase"]
    data = dict(kind="xo", phase=phase, stamp=s["id"], left=seconds(s), host=uid == s["a"],
                x=s["names"][s["a"]], ready=uid in s["ready"], count=len(s["ready"]))
    if phase == "finished":
        data.update(result=s["ended"], points=s["points"].get(uid, 0))
        if s.get("announcement") and s.get("consented") and uid in (s["a"], s.get("b")):
            data["announcement"] = s["announcement"]
        if "rematch_until" in s:
            now = time.monotonic()
            data["left"] = max(0, s["rematch_until"] - now)
            if not data["left"]:
                data["rematch"] = "expired"
            elif s["cid"] in A.MATCHES:
                data["rematch"] = "busy"
            elif s.get("offer"):
                offer = s["offer"]
                data.update(rematch="waiting" if uid == offer["sender"] else "incoming",
                            offer=offer["id"], left=max(0, offer["until"] - now))
            else:
                data["rematch"] = s.get("reply","available")
    if s.get("b") and phase in ("board", "finished"):
        data.update(o=s["names"][s["b"]], me="X" if uid == s["a"] else "O",
                    cells=s["slots"][:], turn="X" if s["turn"] == s["a"] else "O",
                    line=s.get("line", []), seq=s["seq"])
        if phase == "board":
            data["chat"] = [{"mine":sender == uid, "text":text} for sender,text in s["messages"]]
    return data


def store_chat(s, uid, text):
    if not isinstance(text,str):
        raise Denied("اكتب من حرف إلى ٣٠٠ حرف.")
    text=text.strip()
    if not 1<=len(text)<=300:
        raise Denied("اكتب من حرف إلى ٣٠٠ حرف.")
    now=time.monotonic()
    if now-s["sent"].get(uid,-10)<.65:
        raise Denied("انتظر لحظة قبل إرسال رسالة أخرى.")
    s["sent"][uid]=now
    s["messages"].append((uid,text))


async def xo(s, user, action, body):
    uid, cid = user.id, s["cid"]
    now = time.monotonic()
    if "room" in s and action != "state" and body.get("stamp") != s["id"]:
        # A delayed move, resignation or chat from a previous round.
        action = "state"
    if "ended" in s:
        if "rematch_until" in s:
            s = rematch(s, uid, action, body)
            if "ended" not in s:
                return dict(xo_view(s, uid), voice={"phase":"idle"})
        return xo_view(s, uid)
    if A.MATCHES.get(cid) is not s:
        raise Denied("انتهت المهلة، انتظر النتيجة.")
    if not seconds(s):
        return xo_view(s, uid)  # The timer will publish the result on the next poll.
    if s["phase"] == "invite":
        # A lobby acceptance expires if the page has gone away. Only the
        # inviter and one distinct accepting member can acquire seats.
        for player, last in list(s["ready"].items()):
            if now - last > 18:
                del s["ready"][player]
        if action == "cancel" and uid == s["a"]:
            await A.finish(s, "ألغى صاحب الدعوة المواجهة.")
        elif action == "withdraw":
            s["ready"].pop(uid, None)
        elif action == "accept":
            if uid != s["a"] and any(k not in (uid,s["a"]) for k in s["ready"]):
                raise Denied("سبقك لاعب آخر إلى المقعد.")
            s["ready"][uid] = now
            s["names"][uid] = A.uidname(user)
        elif action != "state":
            raise Denied("لم يوافق اللاعبان بعد.")
        if uid in s["ready"]:
            s["ready"][uid] = now
        if "ended" not in s and len(s["ready"]) == 2 and s["a"] in s["ready"]:
            rival = next(k for k in s["ready"] if k != s["a"])
            if any(muted(cid,k) for k in (s["a"],rival)):
                raise Denied("تعذرت مشاركة أحد اللاعبين.")
            s.update(phase="board", b=rival, slots=[""]*9, turn=s["a"], seq=0,
                     deadline=now+180, consented=True)
            A.arm(s, 180)
            return dict(xo_view(s,uid), voice={"phase":"idle"})
        return xo_view(s, uid)
    if s["phase"] != "board" or uid not in (s["a"],s["b"]):
        raise Denied("المباراة غير متاحة.")
    if action == "move":
        pos = body.get("cell")
        if uid != s["turn"] or body.get("seq") != s["seq"]:
            raise Denied("انتظر دورك أو حدّث اللوحة.")
        if type(pos) is not int or not 0 <= pos < 9 or s["slots"][pos]:
            raise Denied("اختر خانة فارغة.")
        symbol = "X" if uid == s["a"] else "O"
        s["slots"][pos] = symbol
        s["seq"] += 1
        s["line"] = next((line for line in A.XO_LINES if all(s["slots"][i] == symbol for i in line)), [])
        if s["line"] or all(s["slots"]):
            await A.board_finish(s, "اكتملت المواجهة.", uid if s["line"] else None)
        else:
            s["turn"] = A.other(s, uid)
            s["deadline"] = now + 180
            A.arm(s, 180)
    elif action == "resign":
        await A.board_finish(s, "انسحب أحد اللاعبين من المباراة.", A.other(s, uid))
    elif action == "chat":
        store_chat(s,uid,body.get("text"))
    elif action != "state" and not action.startswith("voice_"):
        raise Denied("تغيّرت حالة المباراة.")
    data = xo_view(s, uid)
    if data["phase"] == "board":
        try:
            data["voice"] = arena_voice.update(s, uid, action, body)
        except ValueError:
            raise Denied("تغيّرت حالة المكالمة. انتظر لحظة ثم حاول مجددًا.")
    return data


def valid_page(value):
    return isinstance(value,str) and re.fullmatch(r"[a-z0-9-]{16,64}",value) is not None


def has_page_seat(s,uid):
    if s["kind"]=="xo":
        return uid in (s.get("a"),s.get("b")) or uid in s.get("ready",{})
    return uid in s.get("players",{}) or uid in (s.get("host"),s.get("starter"))


async def leave_game(s,uid):
    """Only a verified seat can retire itself. Preserve each game's outcome rules."""
    if "ended" in s or s.get("phase") in ("finished","finishing") or not has_page_seat(s,uid):
        return
    retired=s.setdefault("departed",set())
    if uid in retired:return
    retired.add(uid)
    kind=s["kind"];reason="أُغلقت نافذة اللعب فغادر أحد اللاعبين."
    if kind=="xo":
        if s["phase"]=="board" and uid in (s.get("a"),s.get("b")):
            await A.board_finish(s,reason,A.other(s,uid))
        elif uid==s.get("a"):
            await A.finish(s,"أغلق صاحب الدعوة النافذة؛ أُلغيت المواجهة.")
        else:s["ready"].pop(uid,None)
    elif kind=="color_control":
        color.window_left(A,s,uid,reason)
    elif kind=="question_bank":
        bank.leave(s,uid)
    elif kind in ("carrom","hockey"):
        await getattr(A,kind).leave(A,s,uid,reason)
    elif kind=="pool":
        winner=A.pool.opponent(s,uid) if s["phase"]!="lobby" else None
        await A.pool.finish(A,s,winner,reason)
    elif kind=="million":
        if s["phase"]!="lobby" and uid in s["players"] and len(s["players"])==2:
            await A.million.finish(s,reason,resigned=uid)
        elif uid==s.get("starter"):
            await A.million.finish(s,"أغلق منشئ المسابقة النافذة.",cancelled=True)
        elif uid in s["players"]:
            A.million.remove_lobby_player(s,uid)


async def new_from_lounge(kind,cid,uid,size=None):
    # An explicit new-game request can retire an old seat even if iOS killed
    # the document before delivering its final keepalive.
    if kind=="color_control" and (type(size) is not int or size not in (1,2,3)):return
    room=(A.MATCHES.get(cid) if kind=="xo" else
          A.million.SESSIONS.get(cid) if kind=="million" else
          A.pool.SESSIONS.get(cid) if kind=="pool" else
          A.carrom.SESSIONS.get(cid) if kind=="carrom" else
          A.hockey.SESSIONS.get(cid) if kind=="hockey" else
          color.ACTIVE.get((cid,uid) if size==1 else cid) if kind=="color_control" else None)
    if room and room.get("pages",{}).get(uid) and has_page_seat(room,uid):
        await leave_game(room,uid)


async def page_access(s,uid,action,body):
    if uid in s.get("departed",()):
        if action=="close_page":return {"closed":True}
        raise Expired("غادرت هذه الجولة. افتح /games لبدء جولة جديدة.")
    pages=s.setdefault("pages",{})
    page=body.get("page")
    existing=pages.get(uid)
    # iOS can recreate the WebView while players are opening a shared
    # invite or entering fullscreen. In this lobby only, keep the existing
    # seats until explicit leave/cancel or the original invitation deadline.
    color_lobby = s["kind"] == "color_control" and s.get("phase") == "lobby"
    if action=="close_page":
        if not color_lobby and existing and existing==page and body.get("closeMatch")==s["id"]:
            await leave_game(s,uid)
        return {"closed":True}
    if "ended" in s or s.get("phase") in ("finished","finishing"):
        if action.startswith("rematch") and valid_page(page) and has_page_seat(s,uid):pages[uid]=page
        return None
    if not has_page_seat(s,uid) and action not in ("join","accept"):
        return None
    if (action in ("join","accept") and uid!=invite_host(s)
            and not has_page_seat(s,uid) and not has_spare_seat(s,uid)):
        raise Denied("المقاعد المتبقية محجوزة مؤقتًا لأصحاب روابط الدعوة.")
    if not valid_page(page):
        raise Denied("حدّث واجهة اللعبة بإعادة فتحها من /games.")
    if existing and existing!=page and has_page_seat(s,uid):
        if s["kind"] == "color_control" and page in s.get("replaced_color_pages",{}).get(uid,()):
            raise Expired("هذه نافذة قديمة. تابع من النافذة الجديدة.")
        if color_lobby:
            if action != "state":
                raise Denied("حدّث صفحة الدعوة الحالية قبل اللعب.")
            gone = s.setdefault("replaced_color_pages",{}).setdefault(uid,deque(maxlen=8))
            gone.append(existing)
        else:
            await leave_game(s,uid)
            raise Expired("أُغلقت نافذة الجولة السابقة. ابدأ جولة جديدة من /games.")
    if has_page_seat(s,uid) or action in ("join","accept"):
        # A waiting spectator can claim a page only when attempting a seat.
        if has_page_seat(s,uid) or len(pages)<128 or uid in pages:pages[uid]=page
    return None


def competitive_board(s,uid):
    if (s.get("cid",0)>=0 or s.get("kind") not in arcade_usage.ROOM_GAMES
            or not A.enabled(s["cid"]) or not has_page_seat(s,uid)
            or code_guest(s,uid) or s.get("solo") or s.get("mode")=="computer"):
        return False
    if s["kind"]=="question_bank" and bank.COMPUTER_ID in s.get("players",{}):
        return False
    return True


def season_board(s,uid):
    owner=int(A.CORE.get("OWNER_ID",0) or 0)
    return arcade_season.board(A.db(),s["cid"],s["kind"],uid,A.extra.title,excluded=owner)


async def dispatch(uid,body):
    data=await dispatch_round(uid,body)
    if not isinstance(data,dict):return data
    if data.get("kind")=="hockey" and data.get("phase")=="playing" and "roster" not in data:return data
    if data.get("go") and isinstance(data.get("state"),dict):
        room=ROOMS.get(data["go"])
        if room:
            data["state"]["invite"]=invite_data(room,uid)
            data["state"]["groupLeaderboard"]=competitive_board(room,uid)
            if room["cid"]>0:data["state"]["privateSolo"]=True
    elif data.get("phase"):
        room=ROOMS.get(body.get("room"))
        if room:
            data["invite"]=invite_data(room,uid)
            data["groupLeaderboard"]=competitive_board(room,uid)
            if room["cid"]>0:data["privateSolo"]=True
            if code_guest(room,uid):
                data.pop("rematch",None)
                data["canReplay"]=False
    return data


async def dispatch_round(uid, body):
    key, action = body.get("room"), body.get("action")
    if not isinstance(key,str) or not isinstance(action,str):
        raise Denied("طلب غير صالح.")
    s = ROOMS.get(key)
    if not s:
        raise Expired("انتهت صلاحية هذه الغرفة. اكتب /games في القروب لبدء جولة جديدة.")
    if action=="leaderboard":
        if not competitive_board(s,uid):
            raise Denied("هذا الترتيب متاح للاعبي القروب فقط.")
        await member(s,uid,fresh=True)
        return season_board(s,uid)
    if s["cid"]>0:
        from arcade_private import guard
        user=guard(s,uid,action,Denied)
        life=await page_access(s,uid,action,body)
        if life is not None:return life
        kind=s["kind"]
        if kind=="color_control":return color.play(A,s,user,action,body,Denied)
        if kind=="pool":return await A.pool.play(A,s,user,action,body)
        if kind in ("carrom","hockey"):return await getattr(A,kind).play(A,s,user,action,body)
        if kind=="question_bank":return await bank.play(A,s,user,action,body,Denied)
        return await A.million.play(s,user,action,body.get("stamp"))
    if not A.enabled(s["cid"]):
        arena_voice.end(s)
        raise Denied("الألعاب متوقفة حاليًا في هذا القروب.")
    if s["kind"]=="color_control" and not color.opened(s,uid):
        raise Denied("ابدأ من زر الانضمام في القروب نفسه.")
    user = await member(s, uid, fresh=(s["kind"]=="color_control" and action in ("join","share","voice_invite","voice_accept"))
                        or (s["kind"]=="question_bank" and action=="join" and s["phase"]!="lobby")
                        or (s["kind"] in ("carrom","hockey") and action in ("voice_invite","voice_accept")))
    # Recheck after the Telegram await; another player may have filled a seat.
    if ROOMS.get(key) is not s and key in ROOMS and "rematch_until" in s:
        return await dispatch(uid, dict(body, action="state"))
    if ROOMS.get(key) is not s or not allowed_seat(s,uid) or not A.enabled(s["cid"]) or muted(s["cid"],uid):
        if uid in (s.get("a"), s.get("b")) or uid in s.get("players",{}):
            arena_voice.end(s)
        raise Denied("لا يمكنك دخول هذه الجولة.")
    if code_guest(s,uid) and (action in ("replay","million_replay","share","invite") or action.startswith("rematch")):
        raise Denied("الدعوة الخاصة تفتح هذه الجولة فقط. اطلب دعوة جديدة.")
    if action=="state":
        hold=reservation_for(s,uid)
        if invite_open(s) and hold and hold[2] and not has_page_seat(s,uid):
            action="accept" if s["kind"]=="xo" else "join"
            body=dict(body,stamp=s.get("stamp",s["id"]))
        elif s["kind"]=="xo" and s["phase"]=="invite" and uid==s["a"] and s.get("auto_accept_host"):
            action="accept"
            body=dict(body,stamp=s["id"])
        elif (s["kind"]=="carrom" and s["phase"]=="lobby" and A.carrom.watching(s,uid)
              and not has_page_seat(s,uid) and invite_open(s) and has_spare_seat(s,uid)):
            action="join"
    life=await page_access(s,uid,action,body)
    if life is not None:return life
    if s["kind"] == "color_control":
        if not color.opened(s,uid):
            raise Denied("ابدأ من زر الانضمام في القروب نفسه.")
        if action=="share":
            return await color.share(A,s,user,Denied)
        return color.play(A,s,user,action,body,Denied)
    if s["kind"]=="pool":
        return await A.pool.play(A,s,user,action,body)
    if s["kind"]=="carrom":
        import arena_carrom_voice as carrom_voice
        if action.startswith("voice_"):
            voice=carrom_voice.update(A,s,uid,action,body)
            view=A.carrom.room_view(s,uid,body.get("seen"))
        else:
            view=await A.carrom.play(A,s,user,action,body)
            voice=carrom_voice.update(A,s,uid,"state",body) if not view.get("go") else None
        if voice is not None:
            view["voice"]=voice
        return view
    if s["kind"]=="hockey":
        import arena_carrom_voice as seated_voice
        if action.startswith("voice_"):
            voice=seated_voice.update(A,s,uid,action,body,engine=A.hockey)
            view=A.hockey.room_view(s,uid)
        else:
            view=await A.hockey.play(A,s,user,action,body)
            voice=(seated_voice.update(A,s,uid,"state",body,engine=A.hockey)
                   if not view.get("go") and (action!="sync" or body.get("detail") is True) else None)
        if voice is not None:view["voice"]=voice
        return view
    if s["kind"]=="question_bank":
        return await bank.play(A,s,user,action,body,Denied)
    if action == "finish_audio":
        if (s["kind"] != "xo" or "ended" not in s or not s.get("consented")
                or not s.get("announcement") or body.get("stamp") != s["id"]
                or uid not in (s["a"], s.get("b"))):
            raise Denied("هذا الإعلان غير متاح.")
        if "finish_wav" not in s and time.monotonic()>=s.get("finish_retry",0):
            if "finish_job" not in s:
                fallback = "اللاعب إكس" if s["announcement"]["outcome"]=="win" and s["points"].get(s["a"])==3 else "اللاعب أو"
                s["finish_job"] = asyncio.create_task(asyncio.to_thread(ending.xo_result_wav, s["announcement"], fallback))
            wav = await asyncio.shield(s["finish_job"])
            s.pop("finish_job", None)
            if wav is not None:
                s["finish_wav"] = wav
            else:
                s["finish_retry"] = time.monotonic()+2
        if ROOMS.get(key) is not s or not A.enabled(s["cid"]):
            raise Denied("انتهت صلاحية هذا الإعلان.")
        return {"wav": s.get("finish_wav")}
    if s["kind"] == "xo":
        return await xo(s,user,action,body)
    if action=="chat":return A.million.chat(s,uid,body.get("stamp"),body.get("text"))
    return await A.million.play(s,user,action,body.get("stamp"))


def compact_motion_view(view):
    """Lossless frame deltas for clients that explicitly support them.
    Keep legacy frames and server-authoritative scoring intact.
    """
    motion=view.get("motion")
    if not isinstance(motion,dict) or not motion.get("frames"):
        return view
    previous={}
    deltas=[]
    for frame in motion["frames"]:
        current={row[0]:row for row in frame}
        delta=[row for row in frame if previous.get(row[0])!=row]
        delta.extend([n] for n in previous if n not in current)
        deltas.append(delta)
        previous=current
    return {**view,"motion":{**motion,"frames":deltas,"encoding":"delta1"}}


async def dispatch_with_counts(uid,body,token,lounge):
    if lounge:
        if body.get("group")=="private":
            from arcade_private import dispatch as practice
            data=await practice(A,BOT,uid,body,Denied)
            arcade_usage.add_lounge(A.db(),uid,uid,body.get("action"),data)
            return data
        data=await A.lounge.dispatch(A,BOT,uid,body,token,Denied)
        # Dispatch has already checked Telegram identity, group and access.
        key=body.get("group")
        cid=A.lounge.group_id(key,token)
        if cid is None and isinstance(data.get("farmState"),dict):
            cid=A.lounge.farm_share_group(key,token)
        arcade_usage.add_lounge(A.db(),cid,uid,body.get("action"),data)
        if cid is not None and body.get("action")=="state" and isinstance(data,dict):
            # Reuse the farm-only invite without opening a yard or changing its counter.
            data["farmShare"]=A.lounge.farm_url(BOT,cid,token)
        return data
    data=await dispatch(uid,body)
    if isinstance(data,dict):
        if data.get("go") and isinstance(data.get("state"),dict):
            arcade_usage.add_room(A.db(),ROOMS.get(data["go"]),data["state"])
        elif data.get("phase") and not (data.get("kind")=="hockey" and data.get("phase")=="playing" and "roster" not in data):
            arcade_usage.add_room(A.db(),ROOMS.get(body.get("room")),data)
            if data.get("kind") in ("carrom","pool") and body.get("motionEncoding")=="delta1":
                data=compact_motion_view(data)
    return data


def handle(handler, token, web, *, lounge=False):
    """HTTP workers submit to the same event loop as game timers and scoring."""
    uid = web.verify_init_data(handler.headers.get("X-Telegram-Init-Data",""),token)
    if not uid:
        return web.response(handler,401,{"error":"أعد فتح اللعبة من زر البوت في تيليجرام."})
    try:
        size = int(handler.headers.get("Content-Length",0))
        if not 1 <= size <= 4096 or handler.headers.get_content_type() != "application/json":
            raise ValueError
        body = json.loads(handler.rfile.read(size).decode())
        if not isinstance(body,dict):
            raise ValueError
        json.dumps(body,ensure_ascii=False).encode()
    except (ValueError, UnicodeError, RecursionError):
        return web.response(handler,400,{"error":"طلب غير صالح."})
    if not LOOP or not LOOP.is_running():
        return web.response(handler,503,{"error":"انتظر بدء الخدمة."})
    request = (open_invite_link(uid,body.get("code"))
               if not lounge and body.get("action")=="invite_link"
               else dispatch_with_counts(uid,body,token,lounge))
    job = asyncio.run_coroutine_threadsafe(request, LOOP)
    try:
        result = job.result(timeout=12)
    except Expired as error:
        return web.response(handler,410,{"error":str(error)})
    except Denied as error:
        return web.response(handler,403,{"error":str(error)})
    except Exception as error:
        # Never include the request, room key, Telegram identity or chat in logs.
        log.warning("Arena request unavailable (%s)", type(error).__name__)
        return web.response(handler,503,{"error":"تعذّر تحديث الجولة، نعيد الاتصال."})
    return web.response(handler,200,result)
