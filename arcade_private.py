"""Individual-only lounge. The signed Telegram UID is the entire private namespace."""
import asyncio
import time
from types import SimpleNamespace
from urllib.parse import urljoin

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo

FARM_ACTIONS = frozenset({"state","away","buy","sell","buy_yard"})
# This guard complements per-game phase/revision checks. None of these verbs
# may invite, open group modes, alter group scores, or seat a second person.
ROOM_ACTIONS = {
    "pool": {"state","close_page","computer","cancel","replay","announce","pause","resume","place","shoot","resign"},
    "hockey": {"state","sync","close_page","computer","cancel","replay","resign","practice_finish"},
    "carrom": {"state","close_page","computer","cancel","replay","pause","resume","shoot","resign"},
    "color_control": {"state","close_page","claim","leave"},
    "question_bank": {"state","close_page","bank_start_computer","bank_stop","bank_answer","bank_prompt","bank_announcement","bank_photo"},
    "million": {"state","close_page","join","computer","stop","resign","million_replay","quiz_prompt_audio","quiz_ready","quiz_result_audio",
                "cashout","keep_playing","half","0","1","2","3"},
}
LAST = {}


def scope(cid):
    return type(cid) is int and cid > 0


def viewer(uid):
    return SimpleNamespace(id=uid, is_bot=False, first_name="أنت", full_name="أنت", username=None)


def guard(s, uid, action, denied):
    if uid != s["cid"] or uid != s.get("host", s.get("starter")) or action not in ROOM_ACTIONS.get(s["kind"], ()):
        raise denied("هذه جلسة فردية خاصة بصاحبها. الجولات الجماعية تبدأ من قروب مفعّل فقط.")
    return viewer(uid)


def button(base):
    return InlineKeyboardButton("الألعاب التفاعلية", web_app=WebAppInfo(urljoin(base, "/lounge/?mode=solo")))


async def entry(update, context, admin_markup=None):
    import member_services
    rows = [[button(member_services.hub_button().web_app.url)], *(admin_markup.inline_keyboard if admin_markup else ())]
    return await update.effective_message.reply_text(
        "🎮 الألعاب التفاعلية\nالخاص للعب الفردي أو ضد الكمبيوتر. للعب الجماعي، أرسل الأمر /games داخل قروب يكون فيه بوت «مدار القروبات» مشرفًا.",
        reply_markup=InlineKeyboardMarkup(rows))


async def dispatch(A, bot, uid, body, denied):
    action = body.get("action")
    if not scope(uid) or not isinstance(action,str):raise denied("أعد فتح الألعاب من خاص البوت.")
    user=viewer(uid); cid=uid
    if action in ("state","memory_start","memory_flip","memory_close"):
        if not A.live.valid_page(body.get("page")):raise denied("أعد فتح الصالة من خاص البوت.")
        return A.lounge.play(A.db(),cid,uid,action,body)
    if action=="xo_practice":
        if not A.live.valid_page(body.get("page")):raise denied("أعد فتح الصالة من خاص البوت.")
        import bank_narrator
        bank_narrator.warm()
        return {"xoPractice":True}
    if action=="xo_practice_audio":
        import arena_finish as ending
        outcome=body.get("outcome")
        if not A.live.valid_page(body.get("page")) or not isinstance(outcome,str) or outcome not in ending.PRACTICE_PHRASES:
            raise denied("هذا الإعلان غير متاح.")
        return {"wav":await asyncio.to_thread(ending.xo_wav,ending.PRACTICE_PHRASES[outcome])}
    if action=="seal_practice":return {"sealPractice":True}
    if action=="farm_open":return {"farm":True}
    if action.startswith("farm_"):
        import arena_farm as farm
        import farm_economy
        move=action[5:]
        if move not in FARM_ACTIONS | farm.BARN | farm.WORK_ACTIONS:
            raise denied("هذه مزرعة فردية. سوق اللاعبين والتحويلات متاحة داخل القروبات فقط.")
        try:
            result=farm.dispatch(A.db(),cid,user,A.uidname(user),move,body,
                is_bot_owner=A.CORE["is_owner"](uid),guest=True)
            if "farmState" in result:result["farmState"]["privateSolo"]=True
            return result
        except farm_economy.FarmError as exc:raise denied(str(exc)) from exc
    if action not in ("pool","carrom","hockey","color_control","question_bank","million"):
        raise denied("اللعب الجماعي يبدأ من قروب مفعّل فقط.")
    if action=="color_control" and (type(body.get("size")) is not int or body["size"]!=1):
        raise denied("المتاح في الخاص هو اللعب الفردي فقط.")
    now=time.monotonic()
    if now-LAST.get(uid,-100.)<.6:
        raise denied("انتظر لحظة قبل فتح لعبة أخرى.")
    if len(LAST)>=5000:
        for k,stamp in list(LAST.items()):
            if now-stamp>60:LAST.pop(k,None)
        if len(LAST)>=5000 and uid not in LAST:raise denied("الصالة مشغولة. جرّب بعد قليل.")
    LAST[uid]=now
    chat=SimpleNamespace(id=cid,type="private")
    if action=="question_bank":
        room=A.live.bank.create(A,bot,chat,user)
        return {"arena":room,"game":"bank","practice":True}
    if action=="color_control":
        room=await A.live.color.create(A,bot,cid,user,1,denied)
        return {"arena":room,"game":"colors","practice":True}
    if action=="million":
        room=A.million.SESSIONS.get(cid)
        if not room:room=A.million.private_room(chat,bot,user)
        return {"arena":room["id"],"practice":True}
    engine=getattr(A,action)
    room=engine.SESSIONS.get(cid)
    if not room:room=engine.build(A,bot,cid,user)
    return {"arena":room["id"],"game":action,"practice":True}
