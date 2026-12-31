"""Persistent individual stages, consent-based multiplayer and visual games."""
import asyncio, json, random, time, uuid, re, logging
import arena_waiting as waiting
from datetime import timedelta,datetime,timezone
import chess
from telegram import InlineKeyboardMarkup,InlineKeyboardButton,ChatPermissions
from telegram.constants import ChatType
from telegram.error import BadRequest
from arcade_banks import BANKS, CHAIR_QUESTIONS, image_bytes as base_image_bytes, q as bank_question
import arcade_extra as extra
import arcade_group as group
import arcade_moderation as moderation
import arcade_million as million
import arcade_live as live
import arena_pool as pool
import arena_carrom as carrom
import arena_ludo as ludo
import arcade_lobby as lounge
import arcade_usage
import hazzer
import arcade_logo_bank as logos
BANKS["logos"]=logos.build(bank_question)
for _i,_cat in enumerate(("companies","clubs","cars","symbols","people","fiction")):
    BANKS["logo_"+_cat]=BANKS["logos"][_i*200:(_i+1)*200]
def image_bytes(spec):return logos.render(spec) if spec[0]=="identify" else base_image_bytes(spec)

log=logging.getLogger("groupbot.arcade")
CORE={}
MATCHES={}
MATCH_TIMERS={}
ENTRY_LAST={}
OLD_START=None
OLD_CMD=None
OLD_SET=None
EXTRA_LABELS={"image":"🖼️ تحديات الصور","poetry":"📜 الشعر والقصائد","duel":"⚔️ تحدي المتسابقين","chair":"🪑 كرسي الاعتراف","chess":"♟️ الشطرنج"}
BOARD_GAMES={"chess","xo"}
MULTI={"duel","chair",*BOARD_GAMES}
BANK_KINDS=set(BANKS)
CHAIR_SAFE={x.strip():i for i,x in enumerate(CHAIR_QUESTIONS)}
XO_LINES=((0,1,2),(3,4,5),(6,7,8),(0,3,6),(1,4,7),(2,5,8),(0,4,8),(2,4,6))

def db():return CORE["db"]
def uidname(user):return CORE["game_name"](user)
def label(kind):return "🔍 "+logos.TITLES[kind[5:]] if kind.startswith("logo_") else CORE["GAME_LABELS"][kind]
def day():return CORE["game_day"]().isoformat()
def btn(text,data):return InlineKeyboardButton(text,callback_data=data)
def kb(rows):return InlineKeyboardMarkup(rows)
def nonce():return uuid.uuid4().hex[:16]
def groupchat(chat):return bool(chat and chat.type in (ChatType.GROUP,ChatType.SUPERGROUP))
async def valid(bot,chat,user):return await CORE["game_valid_player"](bot,chat,user)
def enabled(cid):return (type(cid) is int and cid>0) or CORE["game_enabled"](cid)
async def say(update,text,**kw):
    q=update.callback_query
    if q:
        await q.answer(text[:185],show_alert=True)
    elif update.effective_message:await update.effective_message.reply_text(text,**kw)
def _ids(up):
    return up.effective_chat.id,up.effective_user.id

def install(g):
    global CORE,OLD_START,OLD_CMD,OLD_SET
    CORE=g
    OLD_START=g["game_start_round"];OLD_CMD=g["game_command"];OLD_SET=g["game_set_state"]
    g["GAME_LABELS"].update(EXTRA_LABELS)
    g["game_start_round"]=start_round
    g["game_command"]=command
    g["game_set_state"]=set_state
    # Additive, versioned SQLite schema. Existing arcade and moderation tables are unchanged.
    db().executescript("""
    CREATE TABLE IF NOT EXISTS tg_arcade_v3_progress(
        chat_id INTEGER NOT NULL,user_id INTEGER NOT NULL,kind TEXT NOT NULL,
        remaining TEXT NOT NULL, stage INTEGER NOT NULL DEFAULT 0, cycle INTEGER NOT NULL DEFAULT 1,
        correct INTEGER NOT NULL DEFAULT 0, token TEXT NOT NULL, message_id INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY(chat_id,user_id,kind)
    );
    CREATE TABLE IF NOT EXISTS tg_arcade_v3_answers(
        chat_id INTEGER NOT NULL,user_id INTEGER NOT NULL,kind TEXT NOT NULL,token TEXT NOT NULL,
        question_index INTEGER NOT NULL, correct INTEGER NOT NULL, selection INTEGER,
        stage INTEGER NOT NULL, score INTEGER NOT NULL, played_at TEXT NOT NULL,
        PRIMARY KEY(chat_id,user_id,kind,token)
    );
    CREATE TABLE IF NOT EXISTS tg_arcade_v3_match_results(
        chat_id INTEGER NOT NULL, match_id TEXT NOT NULL,kind TEXT NOT NULL,player_a INTEGER NOT NULL,
        player_b INTEGER NOT NULL,result TEXT NOT NULL,points_a INTEGER NOT NULL,points_b INTEGER NOT NULL,
        completed_at TEXT NOT NULL,PRIMARY KEY(chat_id,match_id)
    );
    """)
    db().execute("""CREATE TABLE IF NOT EXISTS tg_arcade_v4_mutes(
        chat_id INTEGER NOT NULL,user_id INTEGER NOT NULL,expires_at INTEGER NOT NULL,
        game TEXT NOT NULL,PRIMARY KEY(chat_id,user_id))""")
    db().commit()
    extra.install(__import__(__name__),g)
    group.install(__import__(__name__),g)
    lounge.install(db())
    moderation.install(g)
    million.install(__import__(__name__),g)
    arcade_usage.install(db())
    hazzer.install(__import__(__name__),g)
    g["GAME_LABELS"][pool.GAME]=pool.LABEL
    g["GAME_LABELS"][carrom.GAME]=carrom.LABEL
    g["GAME_LABELS"][ludo.GAME]=ludo.LABEL
    g["GAME_LABELS"].pop("hockey",None)

def set_state(cid,uid,enabled=None,blocked=None):
    OLD_SET(cid,uid,enabled=enabled,blocked=blocked)
    if not CORE["game_enabled"](cid):
        match=MATCHES.pop(cid,None)
        if match:
            cancel_timer(cid)
            live.close(match,"أوقفت الإدارة الألعاب.")
        lounge.drop(cid)
        live.color.drop(__import__(__name__),cid)
        extra.disabled(cid)
        group.drop(cid)
        hazzer.drop(cid)
        million.drop(cid)
        pool.drop(__import__(__name__),cid)
        carrom.drop(__import__(__name__),cid)
        ludo.drop(__import__(__name__),cid)
        live.bank.drop(cid)

def get_progress(cid,uid,kind):
    row=db().execute("SELECT remaining,stage,cycle,correct,token,message_id FROM tg_arcade_v3_progress WHERE chat_id=? AND user_id=? AND kind=?",(cid,uid,kind)).fetchone()
    if not row:return None
    return {"remaining":json.loads(row[0]),"stage":row[1],"cycle":row[2],"correct":row[3],"token":row[4],"message_id":row[5]}

def save_progress(cid,uid,kind,s,commit=True):
    db().execute("""INSERT INTO tg_arcade_v3_progress(chat_id,user_id,kind,remaining,stage,cycle,correct,token,message_id)
    VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(chat_id,user_id,kind) DO UPDATE SET remaining=excluded.remaining,stage=excluded.stage,cycle=excluded.cycle,correct=excluded.correct,token=excluded.token,message_id=excluded.message_id""",
    (cid,uid,kind,json.dumps(s["remaining"]),s["stage"],s["cycle"],s["correct"],s["token"],s["message_id"]))
    if commit:db().commit()

def fill_cycle(s,kind):
    if not s["remaining"]:
        s["cycle"]+=1; s["remaining"]=list(range(len(BANKS[kind]))); random.shuffle(s["remaining"])

def current_question(s,kind):
    return BANKS[kind][s["remaining"][0]]

def choices(item,token):
    result=[item.answer,*item.wrong];random.Random(token).shuffle(result);return result

def stage_card(s,kind,name,outcome=""):
    item=current_question(s,kind)
    text=f"{label(kind)} — {name}\nالمرحلة {s['stage']+1} | دورة البنك {s['cycle']}\nمتبقي في هذه الدورة: {len(s['remaining'])}\n"
    if outcome:text+=f"{outcome}\n"
    text+="\n"+item.prompt
    if item.kind=="typing":text+="\n/type "+item.answer
    rows=[]
    if item.kind=="choice":
        opts=choices(item,s["token"])
        rows=[[btn(v,f"ax:s:{kind}:{s['token']}:{i}")] for i,v in enumerate(opts)]
    rows.append([btn("⏸️ حفظ وإيقاف مؤقت",f"ax:p:{kind}:{s['token']}")])
    return text,kb(rows)

async def publish_stage(bot,cid,uid,kind,s,name,outcome="",query=None):
    text,markup=stage_card(s,kind,name,outcome);item=current_question(s,kind)
    try:
        if query and not item.visual:
            await query.edit_message_text(text,reply_markup=markup)
            mid=query.message.message_id
        elif item.visual:
            if query:
                try:await query.edit_message_reply_markup(reply_markup=None)
                except Exception:pass
            photo=image_bytes(item.visual)
            sent=await bot.send_photo(chat_id=cid,photo=photo,caption=text,reply_markup=markup);mid=sent.message_id
        else:
            sent=await bot.send_message(chat_id=cid,text=text,reply_markup=markup);mid=sent.message_id
        s["message_id"]=mid;save_progress(cid,uid,kind,s)
    except Exception:
        # Stage state was saved before network calls. A new /game resumes without losing points.
        log.exception("Arcade stage delivery failed; progress preserved")
        if query:
            try:await bot.send_message(chat_id=cid,text=f"تم حفظ تقدمك. أرسل /{kind} لاستكمال اللعب.")
            except Exception:pass

async def solo_start(update,context,kind):
    chat,user=update.effective_chat,update.effective_user
    if not await valid(context.bot,chat,user):
        await say(update,"الألعاب متوقفة أو غير متاحة لك حاليًا.");return
    cid,uid=chat.id,user.id
    s=get_progress(cid,uid,kind)
    if not s:s={"remaining":list(range(len(BANKS[kind]))),"stage":0,"cycle":1,"correct":0,"token":"","message_id":0}
    fill_cycle(s,kind)
    # Shuffle unanswered questions on every entry, without repeating completed questions.
    random.shuffle(s["remaining"]); s.update(token=nonce(),message_id=0)
    save_progress(cid,uid,kind,s)
    if update.callback_query:await update.callback_query.answer()
    await publish_stage(context.bot,cid,uid,kind,s,uidname(user))

def apply_answer(cid,uid,kind,s,item,correct,selection,name):
    before=extra.total(cid,uid)
    token=s["token"];idx=s["remaining"][0];s["stage"]+=1
    s["correct"]+=int(correct)
    points=group.QUESTION_CORRECT_POINTS if correct else group.QUESTION_WRONG_POINTS
    # Progress and score commit together, so repeats cannot grant double points.
    try:
        cur=db().execute("""INSERT OR IGNORE INTO tg_arcade_v3_answers(chat_id,user_id,kind,token,question_index,correct,selection,stage,score,played_at)
          VALUES(?,?,?,?,?,?,?,?,?,?)""",(cid,uid,kind,token,idx,int(correct),selection,s["stage"],points,CORE["now"]()))
        if cur.rowcount!=1:db().rollback();return None
        db().execute("""INSERT OR IGNORE INTO tg_arcade_v2_score_events(chat_id,event_id,user_id,display_name,game,points,won,play_date)
          VALUES(?,?,?,?,?,?,?,?)""",(cid,"stage:"+token,uid,name,kind,points,int(correct),day()))
        s["remaining"].pop(0);fill_cycle(s,kind);s.update(token=nonce(),message_id=0)
        save_progress(cid,uid,kind,s,False);db().commit()
    except Exception:db().rollback();raise
    if points:extra.score_changed(cid,uid,name,before,extra.total(cid,uid))
    return points

async def solo_callback(update,context,parts):
    query,user,chat=update.callback_query,update.effective_user,update.effective_chat
    if not groupchat(chat) or not await valid(context.bot,chat,user):
        await query.answer("الألعاب غير متاحة الآن.",show_alert=True);return
    if len(parts)<4:return await query.answer("زر غير صالح.")
    kind,token=parts[2],parts[3];cid,uid=chat.id,user.id
    if kind not in BANKS:return await query.answer("لعبة غير معروفة.")
    s=get_progress(cid,uid,kind)
    if not s or s["token"]!=token or s["message_id"]!=query.message.message_id:
        await query.answer("هذه المرحلة ليست لك أو انتهت. افتح لعبتك من /games.",show_alert=True);return
    if parts[1]=="p":
        s.update(token=nonce(),message_id=0);save_progress(cid,uid,kind,s)
        await query.answer("تم حفظ تقدمك.")
        text=f"⏸️ تم حفظ المرحلة {s['stage']+1}. أرسل /{('logos' if kind.startswith('logo_') else kind)} للعودة، أو /games لاختيار لعبة أخرى."
        try:
            if current_question(s,kind).visual:await query.edit_message_caption(caption=text,reply_markup=None)
            else:await query.edit_message_text(text,reply_markup=None)
        except BadRequest:pass
        return
    item=current_question(s,kind)
    if len(parts)!=5 or item.kind!="choice":return await query.answer("زر غير صالح.")
    try:ix=int(parts[4]);opts=choices(item,token);assert 0<=ix<len(opts)
    except (ValueError,AssertionError):return await query.answer("اختيار غير صالح.")
    correct=opts[ix]==item.answer;points=apply_answer(cid,uid,kind,s,item,correct,ix,uidname(user))
    if points is None:return await query.answer("تم تسجيل الإجابة سابقًا.")
    outcome=f"{'✅ إجابة صحيحة' if correct else '❌ إجابة خاطئة؛ الصحيحة: '+item.answer} | +{points} نقطة"
    await query.answer("تم تسجيل الإجابة.")
    await publish_stage(context.bot,cid,uid,kind,s,uidname(user),outcome,query)

async def typing(update,context):
    user,chat=update.effective_user,update.effective_chat
    if not await valid(context.bot,chat,user):return
    s=get_progress(chat.id,user.id,"speed")
    if not s or not s["message_id"]:return
    item=current_question(s,"speed")
    answer=" ".join(context.args or [])
    correct=answer==item.answer
    points=apply_answer(chat.id,user.id,"speed",s,item,correct,None,uidname(user))
    if points is None:return
    await publish_stage(context.bot,chat.id,user.id,"speed",s,uidname(user),f"{'✅ صحيح' if correct else '❌ النص المطلوب: '+item.answer} | +{points} نقطة")

def cancel_timer(cid):
    task=MATCH_TIMERS.pop(cid,None)
    if task and task is not asyncio.current_task() and not task.done():task.cancel()

def arm(match,seconds):
    cid=match["cid"]
    if MATCHES.get(cid) is not match:return
    cancel_timer(cid)
    stamp=nonce();match["timer"]=stamp
    async def expire():
        try:
            await asyncio.sleep(seconds)
            if MATCHES.get(cid) is not match or match.get("timer")!=stamp:return
            if not enabled(cid):await finish(match,"أوقفت إدارة القروب الألعاب.",penalty=False);return
            if match["phase"]=="invite":await finish(match,"انتهت مدة قبول الدعوة.",penalty=False)
            elif match["kind"]=="duel":await duel_advance(match)
            elif match["kind"]=="chair":
                if match["phase"]=="answer":
                    # Only an approved low-stakes question can trigger a timeout penalty.
                    if match.get("safe_question"):
                        await finish_chair(match,"انتهت مهلة الإجابة.",penalty=True)
                    else:await finish_chair(match,"انتهت مهلة السؤال المخصص؛ سُجّلت خسارة دون كتم لحماية الخصوصية.",penalty=False)
                else:await finish_chair(match,"انتهت مهلة طرح السؤال.",penalty=False,cancelled=True)
            elif match["kind"] in BOARD_GAMES:await board_finish(match,"انتهت مهلة الدور.",winner=other(match,match["turn"]))
        except asyncio.CancelledError:pass
        except Exception:log.exception("Multiplayer timeout failed")
    MATCH_TIMERS[cid]=asyncio.create_task(expire(),name=f"arcade-{cid}-{match['id']}")

def other(m,uid):return m["b"] if uid==m["a"] else m["a"]
def mname(m,uid):return m["names"].get(uid,"عضو")
def mkey(m,action):return f"ax:m:{m['id']}:{action}"
def match_record(m,result,pa=0,pb=0):
    db().execute("INSERT OR IGNORE INTO tg_arcade_v3_match_results(chat_id,match_id,kind,player_a,player_b,result,points_a,points_b,completed_at) VALUES(?,?,?,?,?,?,?,?,?)",
        (m["cid"],m["id"],m["kind"],m["a"],m.get("b") or 0,result,pa,pb,CORE["now"]()));db().commit()

async def edit_m(m,text,markup=None):
    try:await m["bot"].edit_message_text(chat_id=m["cid"],message_id=m["message_id"],text=text,reply_markup=markup)
    except BadRequest as exc:
        if "not modified" not in str(exc).lower():
            sent=await m["bot"].send_message(chat_id=m["cid"],text=text,reply_markup=markup);m["message_id"]=sent.message_id

async def finish(m,text,penalty=False,query=None):
    if MATCHES.get(m["cid"]) is not m:return False
    MATCHES.pop(m["cid"],None);cancel_timer(m["cid"])
    if m["kind"]=="xo":
        live.close(m,text)
        try:await edit_m(m,text,kb([[btn("⬅️ الألعاب","gm:menu")]]))
        except Exception:log.warning("XO result card unavailable")
        return True
    if query:await group.stop_ack(query)
    try:await edit_m(m,text,kb([[btn("🔄 مباراة جديدة",f"gm:play:{m['kind']}"),btn("⬅️ الألعاب","gm:menu")]]))
    except Exception:log.exception("Could not display final match")
    return True

async def temporary_mute(m,loser,minutes):
    """Telegram owns the until_date expiry. Do not alter any existing restriction."""
    bot,cid=m["bot"],m["cid"]
    if CORE["is_owner"](loser):return "🛡️ مالك البوت مستثنى من الكتم."
    if not m.get("consented") or not enabled(cid):return "لم يتم تطبيق الكتم."
    if m["kind"]=="duel" and loser==m["a"] and loser not in m.get("participants",set()):return "لم يُكتم منشئ التحدي لأنه لم يشارك في أي سؤال."
    if m["chat"].type!=ChatType.SUPERGROUP:return "تعذر الكتم: القروب لا يدعم هذه الصلاحية."
    try:
        if db().execute("SELECT 1 FROM group_mutes WHERE chat_id=? AND user_id=?",(cid,loser)).fetchone() or db().execute("SELECT 1 FROM automatic_mutes WHERE chat_id=? AND user_id=? AND status='active'",(cid,loser)).fetchone():
            return "لم يُكتم اللاعب لأن لديه قيدًا إداريًا سابقًا."
        member=await bot.get_chat_member(chat_id=cid,user_id=loser)
        if member.status!="member":return "لم يُكتم اللاعب بسبب رتبته أو قيوده السابقة."
        me=await bot.get_chat_member(chat_id=cid,user_id=bot.id)
        if me.status not in ("administrator","creator") or not getattr(me,"can_restrict_members",False):
            return "تعذر الكتم بسبب صلاحيات البوت."
        if MATCHES.get(cid) is not m or not enabled(cid):return "تم إيقاف التحدي دون كتم."
        info=await bot.get_chat(cid)
        defaults=getattr(info,"permissions",None)
        if defaults is None:return "تعذر التحقق من صلاحيات القروب؛ لم يتم الكتم."
        flags=defaults.to_dict()
        for k in ("can_send_messages","can_send_audios","can_send_documents","can_send_photos","can_send_videos","can_send_video_notes","can_send_voice_notes","can_send_polls","can_send_other_messages","can_add_web_page_previews"):flags[k]=False
        until=datetime.now(timezone.utc)+timedelta(minutes=minutes)
        if MATCHES.get(cid) is not m or not enabled(cid):return "تم إيقاف التحدي دون كتم."
        result=await bot.restrict_chat_member(chat_id=cid,user_id=loser,permissions=ChatPermissions(**flags),
            until_date=until,use_independent_chat_permissions=True)
        if result is False:return "لم يؤكد تيليجرام تطبيق الكتم."
        db().execute("INSERT OR REPLACE INTO tg_arcade_v4_mutes VALUES(?,?,?,?)",(cid,loser,int(until.timestamp()),m["kind"]));db().commit()
        CORE["log_action"](cid,loser,"game_mute",f"{m['kind']}; {minutes} minutes")
        return f"🔇 كُتم الخاسر {minutes} دقيقة عن الكتابة في هذا القروب فقط؛ يمكن للإشراف فك الكتم، وينتهي تلقائيًا."
    except Exception as exc:
        log.warning("Game penalty was not applied (%s)",type(exc).__name__);return "تعذر تطبيق الكتم؛ لم تتغير القيود السابقة."

def invite_text(m):
    kind=m["kind"];a=mname(m,m["a"]);b=mname(m,m.get("target")) if m.get("target") else "أي لاعب آخر"
    base=f"{label(kind)} · {waiting.WAITING_TITLE}\n{a} يتحدى {b}\n\n"
    if kind=="duel":
        return base+"15 سؤالًا عشوائيًا؛ للترتيب الداخلي 3 نقاط لكل إجابة صحيحة ونقطة لكل إجابة خاطئة. في التصنيف: الفوز +3، الخسارة أو الانسحاب −1، التعادل 0. لكل سؤال 60 ثانية. بعد اكتمال التحدي يكتم الخاسر 5 دقائق، إلا مالك البوت أو من لا يمكن كتمه. التعادل بلا عقوبة.\nللمتحدّى فقط: اكتب «موافق» في العام خلال أربع دقائق، أو «رفض». مشاركة المتحدّي بعد قراءة هذه الشروط تعني موافقته عليها. الانسحاب قبل انتهاء التحدي لا يؤدي إلى الكتم."
    if kind=="chair":
        return base+"أرسل /chair بالرد على رسالة العضو المطلوب تحدّيه.\n13 سؤالًا يطرحها المتحدّي، ومهلة 35 ثانية للإجابة عن كل سؤال. الفوز بإكمال 13 إجابة = 3 نقاط؛ الخسارة = خصم نقطة واحدة. رفض أو تجاوز سؤال آمن من البنك أو الانسحاب أثناءه يعد خسارة وكتم كتابة لمدة 15 دقيقة في القروب فقط؛ يحق للإشراف فك الكتم، ومالك البوت مستثنى. الأسئلة الحساسة ممنوعة، والأسئلة المخصصة لا تؤدي إلى كتم عند رفضها أو تركها.\nللمتحدّى فقط: اكتب «موافق» في العام خلال أربع دقائق أو «رفض»."
    return base+"مواجهة ثنائية، دون أي عقوبة كتم. الفوز +3، الخسارة أو الانسحاب −1، التعادل 0. اضغط قبول للانضمام خلال أربع دقائق، أو اكتب «موافق» إذا كانت الدعوة موجّهة إليك."

async def multi_start(update,context,kind):
    chat,user=update.effective_chat,update.effective_user
    if not await valid(context.bot,chat,user):return await say(update,"الألعاب غير متاحة الآن.")
    cid=chat.id
    if cid in MATCHES:return await say(update,"يوجد تحدٍّ ثنائي جارٍ في هذا القروب. انتظر نهايته.")
    msg=update.effective_message
    target=getattr(getattr(msg,"reply_to_message",None),"from_user",None) if kind in ("chair","duel") and not update.callback_query else None
    if kind in ("duel","chair") and not target:
        return await say(update,f"أرسل /{kind} بالرد على رسالة العضو المطلوب تحدّيه." + (" أكمل 13 سؤالًا خلال 35 ثانية لكل سؤال. رفض سؤال آمن من البنك بعد الموافقة: خسارة وكتم 15 دقيقة." if kind=="chair" else ""))
    if target and (target.is_bot or target.id==user.id or not await valid(context.bot,chat,target)):
        return await say(update,"اختر عضوًا آخر متاحًا للمشاركة.")
    if cid in MATCHES:return await say(update,"يوجد تحدٍّ جارٍ.")
    m={"id":nonce(),"cid":cid,"bot":context.bot,"chat":chat,"kind":kind,"phase":"invite","a":user.id,"b":None,
        "target":target.id if target else None,"names":{user.id:uidname(user)},"users":{user.id:user},"points":{user.id:0},"message_id":0}
    if target:m["names"][target.id]=uidname(target);m["users"][target.id]=target
    MATCHES[cid]=m
    if update.callback_query:
        try:await update.callback_query.answer()
        except BadRequest:pass
        except Exception:
            MATCHES.pop(cid,None)
            raise
    rows=[]
    if kind=="xo":
        live.bank.bank_narrator.warm()
        try:
            markup=live.invitation(m,"xo")
            sent=await context.bot.send_message(chat_id=cid,text=(
                f"❌ إكس أو · {waiting.WAITING_TITLE}\n{uidname(user)} يدعوك للمواجهة. "
                 "انضم من الزر خلال أربع دقائق. تبدأ المباراة تلقائيًا عند وجود لاعبين. "
                "المحادثة داخل اللعبة للاعبين فقط."),reply_markup=markup)
            m["message_id"]=sent.message_id
            delay=waiting.duration(m,180);m["deadline"]=time.monotonic()+delay
            arm(m,delay)
        except Exception:
            MATCHES.pop(cid,None);live.close(m,"تعذّر إرسال الدعوة.");raise
        return
    if kind in BOARD_GAMES:rows.append([btn("✅ قبول المباراة",mkey(m,"join"))])
    rows.append([btn("⏹ إيقاف الدعوة",mkey(m,"stop"))])
    try:
        sent=await context.bot.send_message(chat_id=cid,text=invite_text(m),reply_markup=kb(rows));m["message_id"]=sent.message_id
        delay=waiting.duration(m,60);m["deadline"]=time.monotonic()+delay
        arm(m,delay)
        how="اضغط «قبول المباراة» خلال أربع دقائق." if kind in BOARD_GAMES else "على العضو المدعو الرد بـ«موافق» خلال أربع دقائق."
        await group.announce_join(context.bot,cid,sent,label(kind),uidname(user),how)
    except Exception:
        MATCHES.pop(cid,None);raise

async def start_round(update,context,kind):
    if kind=="hockey":return await say(update,"تم إيقاف هذه اللعبة. اختر لعبة أخرى من /games.")
    extra.bind_bot(context.bot)
    if group.is_group_kind(kind) or kind in MULTI or kind in ("snake","baloot","million","pool","carrom","ludo","hazzer"):
        if not groupchat(update.effective_chat) or not update.effective_user:
            return await say(update,"الألعاب متاحة داخل القروبات المفعّلة فقط.")
        ensure=CORE.get("game_ensure_bot_admin")
        if ensure and not CORE["chat_text_lock_enabled"](update.effective_chat.id):
            await ensure(context.bot,update.effective_chat.id)
        if not enabled(update.effective_chat.id):
            if CORE["chat_text_lock_enabled"](update.effective_chat.id):return
            return await say(update,"الألعاب متوقفة أو غير متاحة حاليًا. اطلب من الإدارة تفعيلها.")
        key=(*_ids(update),kind);t=time.monotonic()
        if t-ENTRY_LAST.get(key,-1e9)<1.5:
            if update.callback_query:await update.callback_query.answer("انتظر لحظة.")
            return
        if len(ENTRY_LAST)>5000:
            for old,stamp in list(ENTRY_LAST.items()):
                if t-stamp>60:ENTRY_LAST.pop(old,None)
        ENTRY_LAST[key]=t
        if kind=="hazzer":return await hazzer.start(update,context)
        if kind=="million":return await million.start(update,context)
        if kind=="pool":return await pool.start(__import__(__name__),update,context)
        if kind=="carrom":return await carrom.start(__import__(__name__),update,context)
        if kind=="ludo":
            if not await valid(context.bot,update.effective_chat,update.effective_user):return await say(update,"الألعاب غير متاحة لك.")
            uid=update.effective_user.id
            rows=[[btn("لاعبان",f"ax:ludon:{uid}:2"),btn("٣ لاعبين",f"ax:ludon:{uid}:3"),btn("٤ لاعبين",f"ax:ludon:{uid}:4")]]
            text="🎲 لودو · اختر عدد اللاعبين.\nأربع قطع لكل لاعب؛ الرقم ٦ يخرج القطعة، وأول من يوصلها جميعًا للمركز يفوز. الدعوة أربع دقائق، وبعد البداية يمكن للآخرين المشاهدة والكتابة."
            if update.callback_query:
                await update.callback_query.answer()
                return await update.callback_query.edit_message_text(text,reply_markup=kb(rows))
            return await update.effective_message.reply_text(text,reply_markup=kb(rows))
        if kind=="snake":return await extra.snake_start(update,context)
        if kind=="baloot":return await extra.baloot_start(update,context)
        if kind=="logos":return await logo_menu(update,context)
        if group.is_group_kind(kind):return await group.start(update,context,kind)
        return await multi_start(update,context,kind)
    return await OLD_START(update,context,kind)

async def command(update,context):
    msg=update.effective_message
    if not msg or not getattr(msg,"text",None):return
    cmd=msg.text.split()[0].split("@",1)[0].lstrip("/").lower()
    if cmd=="hockey":return await say(update,"تم إيقاف هذه اللعبة. اختر لعبة أخرى من /games.")
    if getattr(update.effective_chat,"type",None)==ChatType.PRIVATE and cmd in ("games","xo","million","pool","carrom","ludo"):
        from arcade_private import entry
        uid=update.effective_user.id
        admin=CORE["game_admin_markup"](uid) if cmd=="games" and (CORE["is_owner"](uid) or CORE["game_admin_groups"](uid)) else None
        return await entry(update,context,admin)
    if cmd in ("xo","million"):
        if groupchat(update.effective_chat) and CORE["chat_text_lock_enabled"](update.effective_chat.id):return
        return await say(update,"افتح /games داخل القروب واختر اللعبة من مركز الألعاب.")
    if cmd=="type" and groupchat(update.effective_chat):return await group.text_answer(update,context,typing=True)
    extra.bind_bot(context.bot)
    if group.is_group_kind(cmd) or cmd in MULTI or cmd in ("snake","baloot","million","ludo","hazzer"):return await start_round(update,context,cmd)
    return await OLD_CMD(update,context)

async def logo_menu(update,context):
    if not await valid(context.bot,update.effective_chat,update.effective_user):return await say(update,"الألعاب غير متاحة.")
    rows=[[btn("🎲 جميع الأقسام (1200 سؤال)","ax:l:all")]]
    rows += [[btn(title+" (200)",f"ax:l:{cat}")] for cat,title in logos.TITLES.items()]
    rows.append([btn("⬅️ الألعاب","gm:menu")])
    text="🔍 تحدي الشعارات والرموز والشخصيات\nاختر القسم؛ لكل قسم 200 سؤال. صور العلامات التجارية والسيارات من Simple Icons، وتوجد بطاقات تلميحية أصلية للأندية والشخصيات والإشارات."
    q=update.callback_query
    if q:
        await q.answer();await q.edit_message_text(text,reply_markup=kb(rows))
    else:await update.effective_message.reply_text(text,reply_markup=kb(rows))

async def logo_callback(update,context,parts):
    if len(parts)!=3 or parts[2] not in ("all",*logos.TITLES):return await update.callback_query.answer("قسم غير صالح.")
    kind="logos" if parts[2]=="all" else "logo_"+parts[2]
    if not groupchat(update.effective_chat) or not update.effective_user:return await update.callback_query.answer("العب داخل القروب.")
    key=(*_ids(update),kind,"category");now=time.monotonic()
    if now-ENTRY_LAST.get(key,-1e9)<1.5:return await update.callback_query.answer("انتظر لحظة.")
    ENTRY_LAST[key]=now
    return await group.start(update,context,kind)

def duel_bank():
    pool=[(k,i) for k in ("quiz","riddle","math","guess","poetry","challenge") for i in range(len(BANKS[k]))]
    return random.sample(pool,15)

async def accept(m,user):
    if m["kind"]=="xo" or m["phase"]!="invite" or user.id==m["a"] or (m["target"] and m["target"]!=user.id):return False
    if not await valid(m["bot"],m["chat"],user) or not await valid(m["bot"],m["chat"],m["users"][m["a"]]):return False
    if MATCHES.get(m["cid"]) is not m or m["phase"]!="invite":return False
    if m.get("deadline",float("inf"))<=time.monotonic():return False
    cancel_timer(m["cid"])
    m.update(b=user.id,consented=True);m["names"][user.id]=uidname(user);m["users"][user.id]=user;m["points"][user.id]=0
    if m["kind"]=="duel":
        m.update(phase="duel",questions=duel_bank(),round=0,answers={},misses=0,participants=set());await duel_show(m)
    elif m["kind"]=="chair":
        m.update(phase="ask",round=0,completed=0,skipped=0,used=set());await chair_ask(m)
    else:
        m.update(phase="board",turn=m["a"],slots=[""]*9,selected=None,promotion=None)
        if m["kind"]=="chess":m["board"]=chess.Board()
        await board_show(m)
    return True

async def duel_show(m):
    k,i=m["questions"][m["round"]];item=BANKS[k][i]
    opts=[item.answer,*item.wrong];random.shuffle(opts);m["options"]=opts;m["correct"]=opts.index(item.answer);m["answers"]={}
    rows=[[btn(v,mkey(m,f"a:{m['round']}:{i}"))] for i,v in enumerate(opts)]
    rows.append([btn("⏹ إيقاف اللعبة",mkey(m,"stop"))])
    text=f"⚔️ تحدي المتسابقين — السؤال {m['round']+1}/15\n{mname(m,m['a'])}: {m['points'][m['a']]} | {mname(m,m['b'])}: {m['points'][m['b']]}\n\n{item.prompt}\n⏳ 60 ثانية؛ لكل لاعب إجابة واحدة."
    if m.get("previous"):text=m["previous"]+"\n\n"+text
    await edit_m(m,text,kb(rows));arm(m,60)

async def duel_advance(m):
    if MATCHES.get(m["cid"]) is not m or m["phase"]!="duel":return
    # Change phase synchronously before any network operation to avoid double-advancing.
    m["phase"]="scoring";cancel_timer(m["cid"])
    if not m["answers"]:m["misses"]+=1
    else:m["misses"]=0
    m["previous"]=" | ".join(f"{mname(m,u)}: {'✅' if m['answers'].get(u)==m['correct'] else '❌'}" for u in (m["a"],m["b"]))+" — الإجابة: "+m["options"][m["correct"]]
    for uid in (m["a"],m["b"]):
        correct=m["answers"].get(uid)==m["correct"]
        pts=group.QUESTION_CORRECT_POINTS if correct else group.QUESTION_WRONG_POINTS if uid in m["answers"] else 0
        m["points"][uid]+=pts
    m["round"]+=1
    if m["misses"]>=2:
        match_record(m,"abandoned",m["points"][m["a"]],m["points"][m["b"]])
        await finish(m,"أُلغي التحدي لعدم مشاركة الطرفين؛ بلا نقاط تصنيف ولا كتم.");return
    if m["round"]<15:
        m["phase"]="duel";await duel_show(m);return
    a,b=m["a"],m["b"];pa,pb=m["points"][a],m["points"][b];winner=a if pa>pb else b if pb>pa else None
    text=f"🏆 انتهى التحدي (15/15)\n{mname(m,a)}: {pa} نقطة\n{mname(m,b)}: {pb} نقطة"
    match_record(m,f"winner:{winner}" if winner else "draw",pa,pb)
    if len(m["participants"])>=2:
        group.record_outcome(m["cid"],f"duel-result:{m['id']}","duel",m["names"],m["participants"],{winner} if winner else set())
        text+=("\nالتصنيف: +3 للفائز، −1 للخاسر." if winner else "\nالتصنيف: 0 لكل لاعب.")
    else:text+="\nلم يجب طرفا المواجهة؛ بلا نقاط تصنيف."
    if winner:
        text+=f"\n🎉 الفائز: {mname(m,winner)}"
        text+="\n"+await temporary_mute(m,other(m,winner),5)
    else:text+="\n🤝 تعادل — لا كتم."
    await finish(m,text)

async def chair_ask(m):
    m["phase"]="ask"
    await edit_m(m,f"🪑 كرسي الاعتراف — السؤال {m['round']+1}/13\nالمتحدّي: {mname(m,m['a'])}\nالمجيب: {mname(m,m['b'])}\n\nالمتحدّي يكتب «سؤال: ...» في القروب، أو يختار من بنك الأسئلة بكتابة «سؤال 1» حتى «سؤال 200». اكتب «أسئلة» لعرض أمثلة. الأسئلة الحساسة ممنوعة.",kb([[btn("⏹ إيقاف اللعبة",mkey(m,"stop"))]]));arm(m,120)

SENSITIVE=re.compile(r"رقم\s*(الهاتف|الجوال|الهوية|البطاقة|الحساب)|كلمة\s*المرور|عنوان\s*منزلك|اسم\s*عائلتك|سر\s*خاص|مرض|راتب|علاقة\s*حميم|جنس|عار|فضيحة|صور\s*خاصة|مكان\s*سكن",re.IGNORECASE)
async def chair_question(m,prompt,safe):
    if m["phase"]!="ask":return
    if len(prompt)>300 or not prompt.strip() or SENSITIVE.search(prompt):
        await m["bot"].send_message(chat_id=m["cid"],text="اختر سؤالًا ترفيهيًا غير حساس أو استخدم بنك الأسئلة.");return
    if prompt in m["used"]:
        await m["bot"].send_message(chat_id=m["cid"],text="اختر سؤالًا مختلفًا لم يُطرح في هذه الجولة.");return
    cancel_timer(m["cid"])
    m["used"].add(prompt);m["phase"]="answer";m["safe_question"]=safe
    text=f"🪑 سؤال {m['round']+1}/13 من {mname(m,m['a'])} إلى {mname(m,m['b'])}\n\n{prompt}\n\n⏳ 35 ثانية للإجابة. أجب بالرد على هذه الرسالة أو اكتب «جواب: ...».\n"+("رفض السؤال الآمن أو تجاوزه أو الانسحاب الآن = خسارة وكتم 15 دقيقة." if safe else "السؤال مخصص؛ يمكن رفضه أو الانسحاب دون كتم.")+""
    await edit_m(m,text,kb([[btn("⏹ إيقاف اللعبة",mkey(m,"stop"))]]));arm(m,35)

async def chair_answer(m,skip=False):
    if m["phase"]!="answer":return
    m["phase"]="scoring";cancel_timer(m["cid"]);m["round"]+=1
    if skip:
        m["skipped"]+=1
        return await finish_chair(m,"تجاوز اللاعب السؤال؛ خسارة.",penalty=bool(m.get("safe_question")))
    m["completed"]+=1
    if m["round"]>=13:await finish_chair(m,"أُكملت الأسئلة الثلاثة عشر.",penalty=False)
    else:await chair_ask(m)

async def finish_chair(m,reason,penalty=False,cancelled=False,withdrawer=None):
    if MATCHES.get(m["cid"]) is not m or m["phase"]=="finishing":return
    m["phase"]="finishing";cancel_timer(m["cid"])
    won=m["completed"]==13 and not m["skipped"]
    if not cancelled:
        pts=group.WIN_POINTS if won else group.LOSS_POINTS
        CORE["game_record"](m["cid"],f"chair:{m['id']}:result",m["b"],mname(m,m["b"]),"chair",pts,won)
        m["points"][m["b"]]+=pts
    text=f"🪑 انتهى كرسي الاعتراف\n{reason}\n{mname(m,m['b'])}: {m['completed']}/13 إجابة\n⭐ النقاط: {m['points'][m['b']]}"
    if cancelled and withdrawer is not None:
        CORE["game_record"](m["cid"],f"chair:{m['id']}:result",withdrawer,mname(m,withdrawer),"chair",group.LOSS_POINTS,False)
        text+="\nانسحب المتحدّي؛ خُصمت منه نقطة، دون كتم."
    elif cancelled:text+="\nألغيت المواجهة دون نقاط أو كتم."
    elif won:text+="\n🏆 فاز بكرسي الاعتراف! +3 نقاط."
    else:
        text+="\nخسارة: خُصمت نقطة واحدة."
        if penalty:text+="\n"+await temporary_mute(m,m["b"],15)
        else:text+="\nدون كتم؛ النقاط السابقة محفوظة."
    match_record(m,"cancelled" if cancelled else "win" if won else "incomplete",0,m["points"][m["b"]])
    await finish(m,text)

def board_text(m):
    if m["kind"]=="xo": return f"❌ إكس أو | ❌ {mname(m,m['a'])} | ⭕ {mname(m,m['b'])}\nالدور: {mname(m,m['turn'])}"
    board=m["board"]
    return f"♟️ الشطرنج\nالأبيض: {mname(m,m['a'])}\nالأسود: {mname(m,m['b'])}\nالدور: {mname(m,m['turn'])}{' — كش!' if board.is_check() else ''}\nاختر القطعة ثم مربع الوصول. A-H من اليسار لليمين، 8-1 من الأعلى للأسفل."

def board_markup(m):
    if m["kind"]=="xo":
        rows=[[btn(m["slots"][i] or "▫️",mkey(m,f"cell:{i}")) for i in range(j,j+3)] for j in (0,3,6)]
    else:
        rows=[]
        if m.get("promotion"):
            return kb([[btn(x,mkey(m,"promo:"+p)) for p,x in (("q","♛"),("r","♜"),("b","♝"),("n","♞"))],[btn("🏳️ استسلام",mkey(m,"resign")),btn("⏹ إيقاف اللعبة",mkey(m,"stop"))]])
        for rank in range(7,-1,-1):
            row=[]
            for file in range(8):
                sq=chess.square(file,rank);piece=m["board"].piece_at(sq)
                shown=piece.unicode_symbol() if piece else ("▫" if (rank+file)%2 else "▪")
                if m.get("selected")==sq:shown="🔸"+shown
                row.append(btn(shown,mkey(m,f"cell:{sq}")))
            rows.append(row)
    rows.append([btn("🏳️ استسلام",mkey(m,"resign")),btn("⏹ إيقاف اللعبة",mkey(m,"stop"))]);return kb(rows)

async def board_show(m):
    await edit_m(m,board_text(m),board_markup(m));arm(m,180)

async def board_finish(m,reason,winner=None):
    if MATCHES.get(m["cid"]) is not m or m.get("phase")=="finishing":return
    m["phase"]="finishing";cancel_timer(m["cid"])
    if m["kind"]=="xo":
        m["announcement"]=live.ending.result(winner,m["a"],mname(m,winner) if winner else "")
    for uid in (m["a"],m["b"]):
        pts=(group.DRAW_POINTS if winner is None else group.WIN_POINTS if uid==winner else group.LOSS_POINTS)
        m["points"][uid]=pts;CORE["game_record"](m["cid"],m["id"],uid,mname(m,uid),m["kind"],pts,uid==winner)
    match_record(m,f"winner:{winner}" if winner else "draw",m["points"][m["a"]],m["points"][m["b"]])
    await finish(m,f"{label(m['kind'])}\n{reason}\n"+(f"🏆 {mname(m,winner)} فاز! +3 نقاط؛ الخاسر −1 نقطة." if winner else "🤝 تعادل — بلا زيادة أو خصم."))

async def chess_move(m,move):
    board=m["board"]
    if move not in board.legal_moves:return False
    cancel_timer(m["cid"])
    board.push(move);m["selected"]=None;m["promotion"]=None
    result=board.outcome(claim_draw=True)
    if result:
        winner=(m["a"] if result.winner==chess.WHITE else m["b"]) if result.winner is not None else None
        await board_finish(m,"كش مات!" if result.termination==chess.Termination.CHECKMATE else "انتهت المباراة.",winner);return True
    m["turn"]=other(m,m["turn"]);await board_show(m);return True

async def match_callback(update,context,parts):
    q,user,chat=update.callback_query,update.effective_user,update.effective_chat
    if not groupchat(chat) or not user or user.is_bot or not enabled(chat.id):return await q.answer("الألعاب غير متاحة.",show_alert=True)
    m=MATCHES.get(chat.id)
    if not m or len(parts)<4 or parts[2]!=m["id"]:return await q.answer("انتهت الدعوة أو المباراة.",show_alert=True)
    if m["kind"]=="xo":return await q.answer("استخدم صفحة المباراة الخاصة فقط.")
    action=parts[3]
    if action in ("stop","cancel"):
        if user.id!=m["a"]:return await q.answer("إيقاف اللعبة لمن بدأها فقط.",show_alert=True)
        if m["phase"]=="finishing":return await q.answer("اكتملت النتيجة بالفعل.")
        return await finish(m,"⏹ أوقف منشئ اللعبة المباراة؛ النقاط المكتسبة محفوظة، دون عقوبة.",query=q)
    if not await valid(context.bot,chat,user):return await q.answer("الألعاب غير متاحة.",show_alert=True)
    if MATCHES.get(chat.id) is not m or q.message.message_id!=m["message_id"]:return await q.answer("انتهت الدعوة أو المباراة.",show_alert=True)
    if m["phase"] in ("scoring","finishing"):return await q.answer("جاري تسجيل النتيجة.")
    if action=="join":
        if m["kind"] not in BOARD_GAMES or m["phase"]!="invite":return await q.answer("اكتب موافق في العام.",show_alert=True)
        if user.id==m["a"] or (m["target"] and user.id!=m["target"]):return await q.answer("الدعوة للاعب الآخر فقط.",show_alert=True)
        await q.answer()
        await accept(m,user);return
    if user.id not in (m["a"],m.get("b")):return await q.answer("المواجهة للاعبين المحددين فقط.",show_alert=True)
    if action=="resign":
        if m["kind"] not in BOARD_GAMES or m["phase"]!="board":return await q.answer("الاستسلام متاح أثناء المباراة فقط.")
        # Resignation is a scored game result, not manual cancellation.
        try:await q.answer("استسلام.")
        except Exception:pass
        return await board_finish(m,"استسلام أحد اللاعبين.",other(m,user.id))
    if action=="a" and m["kind"]=="duel" and m["phase"]=="duel" and len(parts)==6:
        try:r,ix=int(parts[4]),int(parts[5]);assert r==m["round"] and 0<=ix<4
        except (ValueError,AssertionError):return await q.answer("انتهى هذا السؤال.",show_alert=True)
        if user.id in m["answers"]:return await q.answer("تم تسجيل إجابتك؛ انتظر اللاعب الآخر.",show_alert=True)
        m["answers"][user.id]=ix;m["participants"].add(user.id)
        await q.answer("تم تسجيل إجابتك.")
        if len(m["answers"])==2:await duel_advance(m)
        return
    if m["phase"]!="board" or user.id!=m["turn"]:return await q.answer("انتظر دورك.",show_alert=True)
    if action=="cell" and len(parts)==5:
        try:pos=int(parts[4])
        except ValueError:return await q.answer("مربع غير صالح.")
        if m["kind"]=="xo":
            if not 0<=pos<9 or m["slots"][pos]:return await q.answer("اختر مربعًا فارغًا.")
            cancel_timer(m["cid"])
            symbol="❌" if user.id==m["a"] else "⭕";m["slots"][pos]=symbol
            won=any(all(m["slots"][i]==symbol for i in row) for row in XO_LINES)
            await q.answer()
            if won or all(m["slots"]):return await board_finish(m,"انتهت شبكة اللعبة.",user.id if won else None)
            m["turn"]=other(m,user.id);return await board_show(m)
        if not 0<=pos<64:return await q.answer("مربع غير صالح.")
        board=m["board"];piece=board.piece_at(pos);sel=m.get("selected")
        if piece and piece.color==board.turn:
            m["selected"]=pos;m["promotion"]=None;await q.answer(chess.square_name(pos));return await edit_m(m,board_text(m),board_markup(m))
        if sel is None:return await q.answer("اختر قطعة من لونك أولًا.")
        candidates=[mv for mv in board.legal_moves if mv.from_square==sel and mv.to_square==pos]
        if not candidates:return await q.answer("هذه الحركة غير قانونية.",show_alert=True)
        await q.answer()
        if len(candidates)>1 and all(x.promotion for x in candidates):
            m["promotion"]=(sel,pos);return await edit_m(m,board_text(m)+"\nاختر قطعة الترقية:",board_markup(m))
        return await chess_move(m,candidates[0])
    if action=="promo" and m["kind"]=="chess" and m.get("promotion") and len(parts)==5:
        promote={"q":chess.QUEEN,"r":chess.ROOK,"b":chess.BISHOP,"n":chess.KNIGHT}.get(parts[4])
        if not promote:return await q.answer("ترقية غير صالحة.")
        a,b=m["promotion"];move=chess.Move(a,b,promotion=promote)
        if move not in m["board"].legal_moves:return await q.answer("ترقية غير قانونية.")
        await q.answer();return await chess_move(m,move)
    await q.answer("زر غير متاح.")

async def callback(update,context):
    extra.bind_bot(context.bot)
    parts=(update.callback_query.data or "").split(":")
    if len(parts)<2:return await update.callback_query.answer("زر غير صالح.")
    if parts[1] in ("s","p"):return await update.callback_query.answer("تم تحديث الألعاب إلى مسابقات جماعية. افتح /games.",show_alert=True)
    if parts[1]=="ludon" and len(parts)==4:
        if parts[2]!=str(update.effective_user.id) or parts[3] not in ("2","3","4"):return await update.callback_query.answer("اختيار العدد لصاحب الدعوة.",show_alert=True)
        return await ludo.start(__import__(__name__),update,context,size=int(parts[3]))
    if parts[1]=="hz":return await hazzer.callback(update,context,parts)
    if parts[1]=="g":return await group.callback(update,context,parts)
    if parts[1]=="gcat":return await group.category(update,context,parts)
    if parts[1]=="colorjoin" and len(parts)==3:
        return await live.color.enter_from_group(__import__(__name__),update,context,parts[2])
    if parts[1]=="mod":return await moderation.callback(update,context,parts)
    if parts[1]=="arena" and len(parts)==3 and parts[2]=="hockey":return await start_round(update,context,"hockey")
    if parts[1]=="arena" and len(parts)==3 and parts[2] in ("xo","million","pool","carrom","ludo"):
        return await start_round(update,context,parts[2])
    if parts[1]=="mil":return await update.callback_query.answer("افتح مسابقة المليون من /games.")
    if parts[1]=="milboard":return await million.board(update,context,parts)
    if parts[1]=="m":return await match_callback(update,context,parts)
    if parts[1]=="t":return await extra.titles_callback(update,context,parts)
    if parts[1]=="l":return await logo_callback(update,context,parts)
    if parts[1]=="n":return await extra.snake_callback(update,context,parts)
    if parts[1]=="b":return await extra.baloot_callback(update,context,parts)

async def handle_text(update,context):
    """Only explicit game replies in the active group; ordinary messages remain untouched."""
    extra.bind_bot(context.bot)
    msg,chat,user=update.effective_message,update.effective_chat,update.effective_user
    if not msg or not getattr(msg,"text",None) or not groupchat(chat) or not user or user.is_bot:return
    if await moderation.handle_text(update,context):return
    m=MATCHES.get(chat.id)
    # Explicit chair responses have priority; other members can still race.
    chair_turn=bool(m and m["kind"]=="chair" and user.id in (m["a"],m.get("b"),m.get("target")))
    if not chair_turn and await group.text_answer(update,context):return
    if not m or m["kind"]=="xo" or not enabled(chat.id) or m["phase"] in ("scoring","finishing"):return
    text=msg.text.strip()
    if m["phase"]=="invite":
        if text not in ("موافق","رفض") or user.id==m["a"] or (m.get("target") and m["target"]!=user.id):return
        if not await valid(context.bot,chat,user):return
        if text=="رفض":return await finish(m,"رفض اللاعب الدعوة؛ لم يبدأ التحدي.")
        return await accept(m,user)
    if user.id not in (m["a"],m.get("b")):return
    if text=="انسحاب":
        if not await valid(context.bot,chat,user):return
        if m["kind"]=="chair":return await finish_chair(m,"انسحب أحد الطرفين؛ انتهى التحدي.",penalty=(user.id==m["b"] and m["phase"]=="answer" and bool(m.get("safe_question"))),cancelled=(user.id==m["a"]),withdrawer=user.id if user.id==m["a"] and m["used"] else None)
        if m["kind"] in BOARD_GAMES:return await board_finish(m,"استسلام أحد اللاعبين.",other(m,user.id))
        winner=other(m,user.id)
        m["phase"]="finishing";cancel_timer(m["cid"])
        group.record_outcome(m["cid"],f"duel-result:{m['id']}","duel",m["names"],(user.id,winner),{winner})
        match_record(m,f"winner:{winner}",group.WIN_POINTS if winner==m["a"] else group.LOSS_POINTS,group.WIN_POINTS if winner==m["b"] else group.LOSS_POINTS)
        return await finish(m,f"انسحب أحد الطرفين؛ فاز {mname(m,winner)} (+3) وخُصمت نقطة من المنسحب، دون كتم.")
    if m["kind"]!="chair" or not await valid(context.bot,chat,user):return
    if m["phase"]=="ask" and user.id==m["a"]:
        if text=="أسئلة":
            remaining=[(i,v) for i,v in enumerate(CHAIR_QUESTIONS,1) if v not in m["used"]]
            sample=random.sample(remaining,min(8,len(remaining)))
            return await context.bot.send_message(chat_id=chat.id,text="🪑 اختر رقمًا بكتابة «سؤال 12» مثلًا:\n"+"\n".join(f"{i}. {x}" for i,x in sample))
        match=re.fullmatch(r"سؤال\s+(\d+)",text)
        if match:
            index=int(match[1])-1
            if 0<=index<len(CHAIR_QUESTIONS):return await chair_question(m,CHAIR_QUESTIONS[index],True)
            return
        if text.startswith("سؤال:"):
            prompt=text.split(":",1)[1].strip();return await chair_question(m,prompt,prompt in CHAIR_SAFE)
    if m["phase"]=="answer" and user.id==m["b"]:
        if text=="تجاوز":return await chair_answer(m,True)
        if text=="رفض":
            return await finish_chair(m,"تعذر إكمال الإجابة.",penalty=bool(m.get("safe_question")))
        if text.startswith("جواب:") and text.split(":",1)[1].strip():return await chair_answer(m)
        reply=getattr(msg,"reply_to_message",None)
        if reply and reply.message_id==m["message_id"] and text:return await chair_answer(m)
