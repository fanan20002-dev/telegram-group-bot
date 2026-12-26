"""Telegram Mini App bridge. All room access runs on the bot's own event loop."""
import asyncio
import json
import logging
import time
import arena_voice
from collections import deque
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo

log = logging.getLogger("groupbot.arena")
ROOMS = {}
LOOP = None
A = None


def bind(arcade):
    global LOOP, A
    LOOP = asyncio.get_running_loop()
    A = arcade


class Denied(Exception):
    pass


class Expired(Denied):
    pass


def invitation(s, kind):
    s.update(kind=kind, members={}, ready={}, messages=deque(maxlen=60), sent={})
    ROOMS[s["id"]] = s
    url = f"https://t.me/{s['bot'].username}?start=arena_{s['id']}"
    text = "الانتقال إلى إكس أو" if kind == "xo" else "دخول مسابقة المليون"
    return InlineKeyboardMarkup([[InlineKeyboardButton(text, url=url)]])


def close(s, reason):
    if ROOMS.get(s["id"]) is not s or "ended" in s:
        return
    arena_voice.end(s)
    s["messages"].clear()
    s["sent"].clear()
    s["ended"] = reason
    # Briefly retain the scoreboard, never the conversation.
    asyncio.get_running_loop().call_later(75, ROOMS.pop, s["id"], None)


def allowed_seat(s, uid):
    if s["kind"] != "xo":
        return True
    return uid == s["a"] or uid == s.get("b") or (not s.get("b") and "ended" not in s)


async def launch(up, ctx, key):
    s = ROOMS.get(key)
    uid = up.effective_user.id
    if not s or "ended" in s or not allowed_seat(s, uid) or not await A.valid(ctx.bot, s["chat"], up.effective_user):
        return await up.effective_message.reply_text("الغرفة غير متاحة لك أو انتهت. افتح مركز الألعاب في القروب.")
    s["members"][uid] = (time.monotonic() + 20, up.effective_user)
    base = arena_voice.ORIGIN
    title = "إكس أو" if s["kind"] == "xo" else "مسابقة المليون"
    button = InlineKeyboardButton("فتح " + title, web_app=WebAppInfo(url=f"{base}/arena/?room={key}"))
    await up.effective_message.reply_text("🎮 " + title + " · افتح الصفحة للمشاركة في الجولة.",
                                          reply_markup=InlineKeyboardMarkup([[button]]))


def muted(cid, uid):
    db = A.db()
    return (db.execute("SELECT 1 FROM group_mutes WHERE chat_id=? AND user_id=?", (cid, uid)).fetchone()
            or db.execute("SELECT 1 FROM automatic_mutes WHERE chat_id=? AND user_id=? AND status='active' AND muted_until>?",
                          (cid, uid, A.CORE["now"]())).fetchone()
            or db.execute("SELECT 1 FROM tg_arcade_v4_mutes WHERE chat_id=? AND user_id=? AND expires_at>?",
                          (cid, uid, int(time.time()))).fetchone())


async def member(s, uid):
    if not allowed_seat(s, uid):
        raise Denied("هذه المواجهة خاصة باللاعبين فقط.")
    cached = s["members"].get(uid)
    if cached and time.monotonic() < cached[0]:
        return cached[1]
    cm = await asyncio.wait_for(s["bot"].get_chat_member(chat_id=s["cid"], user_id=uid), 4)
    if cm.user.id != uid or cm.user.is_bot or not (
        cm.status in ("creator", "administrator", "member") or
        (cm.status == "restricted" and cm.is_member and cm.can_send_messages)
    ):
        if uid in (s.get("a"), s.get("b")):
            arena_voice.end(s)
        raise Denied("اللعب للأعضاء المسموح لهم بالمشاركة في القروب.")
    s["members"][uid] = (time.monotonic() + 30, cm.user)
    return cm.user


def seconds(s):
    return max(0, round(s.get("deadline", 0) - time.monotonic(), 2))


def xo_view(s, uid):
    if not allowed_seat(s, uid):
        raise Denied("هذه المواجهة خاصة باللاعبين فقط.")
    phase = "finished" if "ended" in s else s["phase"]
    data = dict(kind="xo", phase=phase, left=seconds(s), host=uid == s["a"],
                x=s["names"][s["a"]], ready=uid in s["ready"], count=len(s["ready"]))
    if phase == "finished":
        data.update(result=s["ended"], points=s["points"].get(uid, 0))
    if s.get("b") and phase in ("board", "finished"):
        data.update(o=s["names"][s["b"]], me="X" if uid == s["a"] else "O",
                    cells=s["slots"][:], turn="X" if s["turn"] == s["a"] else "O",
                    line=s.get("line", []), seq=s["seq"])
        if phase == "board":
            data["chat"] = [{"mine":sender == uid, "text":text} for sender,text in s["messages"]]
    return data


async def xo(s, user, action, body):
    uid, cid = user.id, s["cid"]
    now = time.monotonic()
    if "ended" in s:
        return xo_view(s, uid)
    if A.MATCHES.get(cid) is not s or not seconds(s):
        raise Denied("انتهت المهلة، انتظر النتيجة.")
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
        text = body.get("text")
        if not isinstance(text,str) or not 1 <= len(text.strip()) <= 300:
            raise Denied("اكتب من حرف إلى ٣٠٠ حرف.")
        if now - s["sent"].get(uid, -10) < .65:
            raise Denied("انتظر لحظة قبل إرسال رسالة أخرى.")
        s["sent"][uid] = now
        s["messages"].append((uid, text.strip()))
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
    user = await member(s, uid)
    # Recheck after the Telegram await; another player may have filled a seat.
    if ROOMS.get(key) is not s or not allowed_seat(s,uid) or not A.enabled(s["cid"]) or muted(s["cid"],uid):
        if uid in (s.get("a"), s.get("b")):
            arena_voice.end(s)
        raise Denied("لا يمكنك دخول هذه الجولة.")
    if s["kind"] == "xo":
        return await xo(s,user,action,body)
    return await A.million.play(s,user,action,body.get("stamp"))


def handle(handler, token, web):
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
    job = asyncio.run_coroutine_threadsafe(dispatch(uid,body), LOOP)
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
