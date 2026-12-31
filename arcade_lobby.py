"""Group-bound game lounge; existing invitations and owner controls remain authoritative."""
import arena_farm as farm
import seal_group
import hazzer
import arcade_usage
import arcade_season
import asyncio
import farm_economy
import hashlib
import hmac
import logging
import os
import random
import re
import time
import uuid
from types import SimpleNamespace

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo

CARDS = ("🌙", "⭐", "🌴", "🎯", "🎲", "💎")
GAMES = {}
FARM_MEMBERS = {}
SEAL_MEMBERS = {}
SEAL_ACTIONS = {"seal_create","seal_state","seal_move","seal_leave","seal_chat","seal_board"}
TTL = 900
ROUND_SECONDS = 60


def link_key(cid, token, purpose="arcade-lobby"):
    tag = hmac.new(token.encode(), f"{purpose}:v1:{cid}".encode(), hashlib.sha256)
    return f"{abs(cid)}_{tag.hexdigest()[:32]}"


def group_id(key, token, purpose="arcade-lobby"):
    if not token or not isinstance(key, str) or not re.fullmatch(r"[1-9][0-9]{0,15}_[0-9a-f]{32}", key):
        return None
    cid = -int(key.split("_", 1)[0])
    return cid if hmac.compare_digest(key, link_key(cid, token, purpose)) else None


def farm_share_group(value,token):
    if isinstance(value,str) and value.startswith("f_"):
        return group_id(value[2:],token,"farm-share")


def farm_membership(member):
    return member.status in ("creator","administrator","member") or (
        member.status=="restricted" and member.is_member and member.can_send_messages)


def menu_url(bot, cid, token):
    return f"https://t.me/{bot.username}?start=lounge_{link_key(cid, token)}"


def farm_url(bot,cid,token):
    username=getattr(bot,"username",None)
    if not isinstance(username,str) or not re.fullmatch(r"[A-Za-z0-9_]{4,64}",username):return None
    # This identifies the group, never a player or a farm. Each opener is verified.
    key=link_key(cid,token,"farm-share")
    short=os.environ.get("FARM_MINI_APP_SHORT_NAME","")
    if re.fullmatch(r"[A-Za-z0-9_]{3,64}",short):
        return f"https://t.me/{username}/{short}?startapp=f_{key}"
    return f"https://t.me/{username}?start=lounge_f_{key}"


def install(db):
    import arena_bank as bank
    bank.install(db)
    db.execute("""CREATE TABLE IF NOT EXISTS tg_arcade_memory_best(
        chat_id INTEGER NOT NULL,user_id INTEGER NOT NULL,moves INTEGER NOT NULL,
        PRIMARY KEY(chat_id,user_id))""")
    db.commit()
    farm.install(db)


def drop(cid):
    seal_group.drop(cid)
    for key in tuple(SEAL_MEMBERS):
        if key[0] == cid: del SEAL_MEMBERS[key]
    for key in tuple(FARM_MEMBERS):
        if key[0] == cid: del FARM_MEMBERS[key]
    for key in tuple(GAMES):
        if key[0] == cid:
            del GAMES[key]


async def launch(A, up, ctx, key, token, base):
    if isinstance(key,str) and key.startswith("seal_"):
        room=seal_group.get(key[5:])
        user,msg=up.effective_user,up.effective_message
        if room and user and not user.is_bot and seal_group.can_open(room,user.id):
            cid=room["cid"]
            try:
                cm=await asyncio.wait_for(ctx.bot.get_chat_member(chat_id=cid,user_id=user.id),4)
                if (cm.user.id==user.id and not cm.user.is_bot and farm_membership(cm) and A.enabled(cid)
                        and not A.live.muted(cid,user.id) and seal_group.can_open(room,user.id)
                        and seal_group.get(key[5:]) is room):
                    url=f"{base}/seal/?group={link_key(cid,token)}&room={room['id']}"
                    markup=InlineKeyboardMarkup([[InlineKeyboardButton("🦭 افتح تحدي الفقمة",web_app=WebAppInfo(url=url))]])
                    return await msg.reply_text("افتح التحدي للانضمام. الدعوة لأعضاء القروب فقط.",reply_markup=markup)
            except Exception:
                pass
        return await msg.reply_text("الدعوة غير متاحة. قد تكون انتهت المهلة أو اكتمل عدد اللاعبين.")
    farm_only=isinstance(key,str) and key.startswith("f_")
    cid=farm_share_group(key,token) if farm_only else group_id(key,token)
    msg=up.effective_message
    user=up.effective_user
    if cid is not None and user and not user.is_bot:
        check=getattr(A,"CORE",{}).get("game_ensure_bot_admin")
        if check:await check(ctx.bot,cid)
    if cid is not None and user and not user.is_bot and A.enabled(cid):
        try:
            if farm_only:
                member=await ctx.bot.get_chat_member(chat_id=cid,user_id=user.id)
                if member.user.id==user.id and not member.user.is_bot and (farm_membership(member) or member.status=="left") and A.enabled(cid) and not A.live.muted(cid,user.id):
                    markup=InlineKeyboardMarkup([[InlineKeyboardButton("🌾 افتح مزرعتي",web_app=WebAppInfo(url=f"{base}/farm/?group={key}"))]])
                    return await msg.reply_text("الرابط يفتح مزرعتك أنت بحسابك، ولا يضيفك للقروب.",reply_markup=markup)
            elif await A.valid(ctx.bot,await ctx.bot.get_chat(cid),user) and A.enabled(cid):
                markup = InlineKeyboardMarkup([[InlineKeyboardButton("▶️ افتح الألعاب", web_app=WebAppInfo(url=f"{base}/lounge/?group={key}"))]])
                if hasattr(msg, "reply_photo"):
                    try:
                        return await msg.reply_photo(photo=A.group.banner(), reply_markup=markup)
                    except Exception:
                        pass
                return await msg.reply_text("اختر اللعبة بعد فتح الصالة.", reply_markup=markup)
        except Exception:
            pass
    if farm_only:
        return await msg.reply_text("رابط مزرعتي غير متاح الآن. قد يكون الرابط غير صالح أو الألعاب متوقفة.")
    await msg.reply_text("صالة الألعاب متاحة لأعضاء القروب المفعّل فقط. افتح /games من داخل قروبك.")


def play(db, cid, uid, action, body):
    key = (cid, uid)
    now = time.monotonic()
    page=body.get("page")
    current=GAMES.get(key)
    if action=="memory_close":
        if current and current.get("page")==page and current["round"]==body.get("round"):
            GAMES.pop(key,None)
        return {"memory":None}
    if action == "memory_start":
        if current and current.get("page")==page and now - current["started"] < 1:
            return view(current, now, best(db, cid, uid))
        for k, game in tuple(GAMES.items()):
            if now - game["at"] >= TTL:
                del GAMES[k]
        if len(GAMES) >= 5000 and key not in GAMES:
            GAMES.pop(next(iter(GAMES)))
        deck = list(CARDS * 2)
        random.shuffle(deck)
        GAMES[key] = dict(deck=deck, won=set(), open=[], moves=0, cover=0, at=now,
                          revision=0, started=now, deadline=now+ROUND_SECONDS,
                          round=uuid.uuid4().hex[:12], finished=None,page=page)
    g = GAMES.get(key)
    if not g or now - g["at"] >= TTL:
        GAMES.pop(key, None)
        return {"memory": None}
    if g.get("page")!=page:return {"memory":None}
    expired = g["finished"] is None and now >= g["deadline"]
    if expired or g["cover"] and now >= g["cover"]:
        g["open"].clear()
        g["cover"] = 0
    feedback = None
    if action == "memory_flip" and not expired and g["finished"] is None:
        index = body.get("cell")
        if type(index) is not int or not 0 <= index < len(g["deck"]):
            return view(g, now, best(db, cid, uid))
        if (body.get("round", g["round"]) != g["round"] or body.get("revision") != g["revision"]
                or g["cover"] or index in g["won"] or index in g["open"]):
            return view(g, now, best(db, cid, uid))
        g["at"] = now
        g["revision"] += 1
        g["open"].append(index)
        if len(g["open"]) == 2:
            a, b = g["open"]
            g["moves"] += 1
            if g["deck"][a] == g["deck"][b]:
                feedback = "correct"
                g["won"].update(g["open"])
                g["open"].clear()
                if len(g["won"]) == len(g["deck"]):
                    g["finished"] = now
                    db.execute("""INSERT INTO tg_arcade_memory_best VALUES (?,?,?)
                        ON CONFLICT(chat_id,user_id) DO UPDATE SET moves=min(moves,excluded.moves)""",
                               (cid, uid, g["moves"]))
                    db.commit()
            else:
                feedback = "wrong"
                g["cover"] = now + .85
    payload = view(g, now, best(db, cid, uid))
    if feedback:
        payload["feedback"] = feedback
    return payload


def best(db, cid, uid):
    row = db.execute("SELECT moves FROM tg_arcade_memory_best WHERE chat_id=? AND user_id=?", (cid, uid)).fetchone()
    return row[0] if row else None


def view(g, now, record):
    complete = g["finished"] is not None
    clock = g["finished"] if complete else now
    left = max(0, round((g["deadline"]-clock)*1000))
    return {"memory": dict(cells=[card if i in g["won"] or i in g["open"] else "" for i, card in enumerate(g["deck"])],
                           solved=sorted(g["won"]), moves=g["moves"], best=record, revision=g["revision"],
                           round=g["round"], left_ms=left, expired=not complete and now>=g["deadline"],
                           wait=max(0, round((g["cover"] - now)*1000)), complete=complete)}


async def dispatch(A, bot, uid, body, token, denied):
    action=body.get("action")
    sealing=isinstance(action,str) and action in SEAL_ACTIONS
    farming=isinstance(action,str) and action.startswith("farm_")
    shared=farm_share_group(body.get("group"),token) if farming else None
    cid=shared if shared is not None else group_id(body.get("group"),token)
    guest=False
    if cid is None or not A.enabled(cid) or not (farming or sealing or action in ("state","memory_start","memory_flip","memory_close","join_code","xo","million","color_control","pool","carrom","ludo","question_bank","hazzer")):
        raise denied("صالة الألعاب غير متاحة. افتحها من قروب مفعّل.")
    # A signed group URL alone never authorizes a player. Cache only a recent
    # Telegram membership check for the farm's periodic reads; controls and mutes
    # are still checked again immediately before each sync transaction.
    cached=FARM_MEMBERS.get((cid,uid)) if farming and action!="farm_leaderboard" else None
    if sealing and action in ("seal_state","seal_move"):
        cached=SEAL_MEMBERS.get((cid,uid))
    if cached and time.monotonic()<cached[0]:
        user=cached[1];allowed=True
    else:
        try:
            member=await bot.get_chat_member(chat_id=cid,user_id=uid)
            user=member.user
            allowed=farm_membership(member)
            guest=shared is not None and member.status=="left"
        except Exception:
            raise denied("تعذّر تأكيد عضويتك في القروب.")
        if sealing and allowed and user and user.id==uid and not user.is_bot:
            if len(SEAL_MEMBERS)>=1200:SEAL_MEMBERS.pop(next(iter(SEAL_MEMBERS)))
            SEAL_MEMBERS[(cid,uid)]=(time.monotonic()+8,user)
        if farming and allowed and user and user.id==uid and not user.is_bot:
            if len(FARM_MEMBERS)>=2400:FARM_MEMBERS.pop(next(iter(FARM_MEMBERS)))
            FARM_MEMBERS[(cid,uid)]=(time.monotonic()+18,user)
    if not (allowed or guest) or not user or user.is_bot or user.id != uid or not A.enabled(cid) or A.live.muted(cid, uid):
        raise denied("الألعاب متوقفة أو غير متاحة لك في هذا القروب.")
    if sealing:
        if action=="seal_board":
            return {"sealLeaderboard":arcade_season.board(A.db(),cid,"seal",uid,A.extra.title,
                excluded=int(A.CORE.get("OWNER_ID",0) or 0))}
        data=seal_group.dispatch(A,bot,cid,user,action,body,denied)
        current=seal_group.get(data.get("sealRoom") or body.get("room"))
        if current and current["phase"]=="playing" and not current.get("counted"):
            arcade_usage.record(A.db(),cid,"seal",current["players"])
            current["counted"]=True
        if action=="seal_create" and current and current["phase"]=="lobby" and not current.get("announced"):
            url=seal_group.invite_url(bot,current)
            if url:
                current["announced"]=True
                try:
                    await asyncio.wait_for(bot.send_message(
                        chat_id=cid,
                        text="🦭 هروب الفقمة | بانتظار لاعب\nانضم كمطارد خلال أربع دقائق. تبدأ الجولة فور انضمامك.",
                        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("انضم للجولة",url=url)]])), 3)
                except Exception:
                    # The host still has an authenticated share link in the lobby.
                    pass
        return data
    if farming:
        if action=="farm_open":return {"farm":True}
        try:
            result=farm.dispatch(A.db(),cid,user,A.uidname(user),action[5:],body,
                                 is_bot_owner=A.CORE["is_owner"](user.id),guest=guest,
                                 owner_id=A.CORE.get("OWNER_ID"))
            if isinstance(result.get("farmState"),dict):
                result["farmState"]["shareUrl"]=farm_url(bot,cid,token)
            return result
        except farm_economy.FarmError as exc:raise denied(str(exc)) from exc
    if action in ("memory_start","memory_flip","memory_close") and not A.live.valid_page(body.get("page")):
        raise denied("أعد فتح صالة الألعاب من القروب.")
    if action=="join_code":
        room=A.live.lookup_code(body.get("code"),cid)
        if not room and getattr(A,"ludo",None):
            room=A.ludo.watch_code(body.get("code"))
            if room and room["cid"]==cid and A.ludo.admit_watch(room,user,False):
                return {"arena":room["id"],"game":"ludo","joinedByCode":True}
            room=None
        if not room or not A.live.claim_code(room,user,auto=True):
            raise denied("الكود غير صحيح أو استُخدم أو انتهت الجولة.")
        game="colors" if room["kind"]=="color_control" else room["kind"] if room["kind"] in ("pool","carrom","ludo") else "bank" if room["kind"]=="question_bank" else "arena"
        return {"arena":room.get("room",room["id"]),"game":game,"joinedByCode":True}
    if action in ("xo","million","pool","carrom","ludo","color_control"):
        await A.live.new_from_lounge(action,cid,uid,body.get("size"))
    if action == "hazzer":
        try:
            room=await hazzer.start_match(bot,SimpleNamespace(id=cid,type="supergroup"),user)
        except ValueError as exc:raise denied(str(exc)) from exc
        return {"hazzerInvite":hazzer.share(room)}
    if action == "question_bank":
        chat=SimpleNamespace(id=cid,type="supergroup")
        key=A.live.bank.create(A,bot,chat,user)
        try:
            await A.live.bank.announce(A.live.ROOMS[key])
        except Exception as exc:
            logging.getLogger("groupbot.lounge").warning("Could not post bank invitation (%s)",type(exc).__name__)
        return {"arena":key,"game":"bank"}
    if action == "color_control":
        arena = await A.live.color.create(A,bot,cid,user,body.get("size"),denied)
        return {"arena":arena,"game":"colors","practice":body.get("size")==1}
    if action in ("xo", "million", "pool","carrom","ludo"):
        # Reuse existing session checks, consent, invitations and scoring.
        async def feedback(text, **kwargs):
            raise denied(text)
        chat = SimpleNamespace(id=cid, type="supergroup")
        up = SimpleNamespace(effective_chat=chat, effective_user=user, callback_query=None,
                             effective_message=SimpleNamespace(reply_text=feedback))
        if action == "xo":
            await A.multi_start(up, SimpleNamespace(bot=bot), action)
            room = A.MATCHES.get(cid)
            if not room or room.get("a") != uid:
                raise denied("لم تُفتح الدعوة.")
        elif action in ("pool","carrom","ludo"):
            room=await A.ludo.start(A,up,SimpleNamespace(bot=bot),size=body.get("size",2)) if action=="ludo" else await getattr(A,action).start(A,up,SimpleNamespace(bot=bot))
            if not room or not A.enabled(cid):raise denied("لم تُفتح طاولة اللعب.")
            return {"arena":room["id"],"game":action}
        else:
            await A.million.start(up, SimpleNamespace(bot=bot))
            room = A.million.SESSIONS.get(cid)
            if not room or room.get("starter") != uid:
                raise denied("لم تُفتح الدعوة.")
        if not A.enabled(cid):
            raise denied("أوقف المالك الألعاب في القروب.")
        return {"arena": room["id"]}
    return play(A.db(), cid, uid, action, body)
