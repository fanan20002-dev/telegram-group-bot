"""Telegram Mini App bridge. All room access runs on the bot's own event loop."""
import asyncio
import json
import logging
import time
import arena_voice
import arena_finish as ending
import arena_colors as color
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


def invitation(s, kind):
    s.update(kind=kind, members={}, ready={}, messages=deque(maxlen=60), sent={})
    ROOMS[s["id"]] = s
    return invitation_markup(s,kind)


def invitation_markup(s, kind):
    if kind == "color_control":
        return InlineKeyboardMarkup([[InlineKeyboardButton("انضم إلى سيطرة الألوان",callback_data=f"ax:colorjoin:{s['id']}")]])
    url = f"https://t.me/{s['bot'].username}?start=arena_{s['id']}"
    text = {"xo":"الانتقال إلى إكس أو","color_control":"انضم إلى سيطرة الألوان","pool":"دخول طاولة البلياردو"}.get(kind,"دخول مسابقة المليون")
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
    ttl = 185 if s["kind"] in ("million","pool") and s.get("replay_until") else 75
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
    if s["kind"] != "xo":
        return True
    return uid == s["a"] or uid == s.get("b") or (not s.get("b") and "ended" not in s)


async def launch(up, ctx, key):
    s = ROOMS.get(key)
    uid = up.effective_user.id
    if (not s or ("ended" in s and s.get("rematch_until", 0) <= time.monotonic())
            or not allowed_seat(s, uid) or (s["kind"]=="color_control" and not color.opened(s,uid))
            or not await A.valid(ctx.bot, s["chat"], up.effective_user)):
        return await up.effective_message.reply_text("الغرفة غير متاحة لك أو انتهت. افتح مركز الألعاب في القروب.")
    s["members"][uid] = (time.monotonic() + (6 if s["kind"]=="color_control" else 20), up.effective_user)
    base = arena_voice.ORIGIN
    title = {"xo":"إكس أو","color_control":"سيطرة الألوان","pool":"البلياردو 8‑Ball"}.get(s["kind"],"مسابقة المليون")
    prefix = {"color_control":"colors","pool":"pool"}.get(s["kind"],"arena")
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
        if any(muted(cid, player) for player in players):
            s.pop("offer")
            raise Denied("تعذرت مشاركة أحد اللاعبين.")
        # A fresh match ID keeps the score ledger independent. Do not copy
        # messages, microphone consent, voice tickets, moves or old timers.
        key = s.get("room", s["id"])
        new = {field:s[field] for field in ("bot","cid","chat","message_id","kind","a","b")}
        new.update(room=key, id=A.nonce(), names={p:s["names"][p] for p in players},
                   members={p:s["members"][p] for p in players}, ready={p:now for p in players},
                   points={p:0 for p in players}, sent={}, messages=deque(maxlen=60),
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


async def dispatch(uid, body):
    key, action = body.get("room"), body.get("action")
    if not isinstance(key,str) or not isinstance(action,str):
        raise Denied("طلب غير صالح.")
    s = ROOMS.get(key)
    if not s:
        raise Expired("انتهت صلاحية هذه الغرفة. اكتب /games في القروب لبدء جولة جديدة.")
    if not A.enabled(s["cid"]):
        arena_voice.end(s)
        raise Denied("الألعاب متوقفة حاليًا في هذا القروب.")
    if s["kind"]=="color_control" and not color.opened(s,uid):
        raise Denied("ابدأ من زر الانضمام في القروب نفسه.")
    user = await member(s, uid, fresh=s["kind"]=="color_control" and action in ("join","share","voice_invite","voice_accept"))
    # Recheck after the Telegram await; another player may have filled a seat.
    if ROOMS.get(key) is not s and key in ROOMS and "rematch_until" in s:
        return await dispatch(uid, dict(body, action="state"))
    if ROOMS.get(key) is not s or not allowed_seat(s,uid) or not A.enabled(s["cid"]) or muted(s["cid"],uid):
        if uid in (s.get("a"), s.get("b")) or uid in s.get("players",{}):
            arena_voice.end(s)
        raise Denied("لا يمكنك دخول هذه الجولة.")
    if s["kind"] == "color_control":
        if not color.opened(s,uid):
            raise Denied("ابدأ من زر الانضمام في القروب نفسه.")
        if action=="share":
            return await color.share(A,s,user,Denied)
        return color.play(A,s,user,action,body,Denied)
    if s["kind"]=="pool":
        return await A.pool.play(A,s,user,action,body)
    if action == "finish_audio":
        if (s["kind"] != "xo" or "ended" not in s or not s.get("consented")
                or not s.get("announcement") or body.get("stamp") != s["id"]
                or uid not in (s["a"], s.get("b"))):
            raise Denied("هذا الإعلان غير متاح.")
        if "finish_wav" not in s:
            if "finish_job" not in s:
                s["finish_job"] = asyncio.create_task(asyncio.to_thread(ending.speech_wav, s["announcement"]["speech"]))
            wav = await asyncio.shield(s["finish_job"])
            s.pop("finish_job", None)
            if wav is not None:
                s["finish_wav"] = wav
        if ROOMS.get(key) is not s or not A.enabled(s["cid"]):
            raise Denied("انتهت صلاحية هذا الإعلان.")
        return {"wav": s.get("finish_wav")}
    if s["kind"] == "xo":
        return await xo(s,user,action,body)
    if action=="chat":return A.million.chat(s,uid,body.get("stamp"),body.get("text"))
    return await A.million.play(s,user,action,body.get("stamp"))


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
    request = A.lounge.dispatch(A, BOT, uid, body, token, Denied) if lounge else dispatch(uid,body)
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
