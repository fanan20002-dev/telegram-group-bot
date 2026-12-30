"""حزّر: group social game; all secret-bearing inputs are private bot replies.

No Telegram moderation methods, no writes to group mutes/warnings. The dedicated
cooldown table is durable; expired cooldowns never block a player, even if a
notification failed. All game state mutations run on the bot event loop.
"""
import asyncio
import logging
import random
import re
import time
import uuid
import unicodedata
from types import SimpleNamespace

from telegram import ForceReply, InlineKeyboardButton as Button, InlineKeyboardMarkup
from arena_waiting import GROUP_WAIT_SECONDS
from hazzer_words import WORDS, correct, leaks, single_word, guess_key
import arcade_usage

LABEL = "🧩 حزّر الكلمة"
GAME = "hazzer"
MAX_PLAYERS = 4
MAX_ROUNDS = 10
MUTE_SECONDS = 180
ROUND_SECONDS = 90
MAX_HINTS = 9
RULES = """🧩 حزّر الكلمة | طريقة اللعب

👥 من لاعبين إلى ٤.
١. افتح الدعوة ثم زر «دخول اللعبة» لتسجيل جاهزيتك في الخاص. تبدأ تلقائيًا عند جاهزية ثلاثة لاعبين، أو بلاعبين بزر البدء أو عند انتهاء مهلة الأربع دقائق. يمكن للرابع الانضمام خلال المهلة.
٢. البوت يختار الضحية عشوائيًا ويعلن اسمها بالقروب. الكلمة سرية عن الضحية، ويعرفها بقية اللاعبين في خاص البوت فقط.
٣. اضغط «دخول اللعبة» لإرسال تلميح أو تخمين في الخاص؛ البوت ينشر التلميحات المقبولة بالقروب. لا تذكر الكلمة أو حروفها مباشرة.
٤. للضحية ثلاث محاولات، وكل تخمين كلمة واحدة فقط. نجاحها يمنحها ٣ نقاط في رصيد اللعبة، وفشلها بعد الثلاث يخصم نقطة ويكتمها داخل اللعبة ٣ دقائق.
٥. الكتم من اللعبة فقط، ولا يغيّر صلاحية الكتابة بالقروب. يعلن البوت الكتم وفكّه تلقائيًا.
٦. تتبادل الأدوار في ١٠ جولات؛ مدة كل جولة ٩٠ ثانية تبدأ بعد إعلانها وإرسال الأدوار. إذا قل العدد بسبب الكتم، تنتظر الجولة حتى يعود لاعب.
"""
A=None
CORE=None
SESSIONS={}
PROMPTS={}
NOTICE_RETRY={}
LOG=logging.getLogger(__name__)

def install(a,core):
    global A,CORE
    A,CORE=a,core
    core["GAME_LABELS"][GAME]=LABEL
    core["db"].execute("""CREATE TABLE IF NOT EXISTS tg_hazzer_cooldowns(
        chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL, name TEXT NOT NULL,
        expires_at REAL NOT NULL, PRIMARY KEY(chat_id,user_id))""")
    core["db"].commit()

def db():return CORE["db"]
def uidname(user):return A.uidname(user)
def nonce():return uuid.uuid4().hex[:20]
def current(s):return SESSIONS.get(s["cid"]) is s and A.enabled(s["cid"])
def active_mute(cid,uid,now=None):
    row=db().execute("SELECT expires_at FROM tg_hazzer_cooldowns WHERE chat_id=? AND user_id=?",(cid,uid)).fetchone()
    return max(0,row[0]-(time.time() if now is None else now)) if row else 0

def suspend(s,uid):
    expires=time.time()+MUTE_SECONDS
    db().execute("""INSERT INTO tg_hazzer_cooldowns VALUES(?,?,?,?)
        ON CONFLICT(chat_id,user_id) DO UPDATE SET name=excluded.name,expires_at=excluded.expires_at""",
        (s["cid"],uid,s["players"][uid],expires))
    db().commit()
    return expires

def drop(cid):
    s=SESSIONS.pop(cid,None)
    if s:clear_prompts(s)

def clear_prompts(s):
    for key,(session,_,_) in tuple(PROMPTS.items()):
        if session is s:PROMPTS.pop(key,None)

def share(s):
    return f"https://t.me/{s['bot'].username}?start=hz_{s['id']}"

def lookup(key):
    if not re.fullmatch(r"[a-f0-9]{20}",key or ""):return None
    return next((s for s in SESSIONS.values() if s["id"]==key and current(s)),None)

def kb(s, *, lobby=False, finished=False):
    if finished:
        return InlineKeyboardMarkup([[Button("🔄 جولة جديدة",callback_data="gm:play:hazzer"),
                                      Button("⬅️ الألعاب",callback_data="gm:menu")]])
    url=share(s)
    from urllib.parse import quote
    rows=[[Button("🔗 دخول اللعبة",url=url)],
          [Button("📤 مشاركة الدعوة",url="https://t.me/share/url?url="+quote(url,safe=""))]]
    if time.monotonic()<s["join_deadline"] and len(s["players"])<MAX_PLAYERS:
        rows.insert(0,[Button("✅ انضمام",callback_data=f"ax:hz:{s['id']}:join")])
    if s["phase"]=="waiting" and len(eligible(s))>=2:
        rows.append([Button("▶️ ابدأ بالجاهزين",callback_data=f"ax:hz:{s['id']}:begin")])
    if not lobby:rows.append([Button("👁️ عرض الكلمة (خاص بك)",callback_data=f"ax:hz:{s['id']}:secret")])
    rows.append([Button("📖 طريقة اللعب",callback_data=f"ax:hz:{s['id']}:rules"),
                 Button("⏹️ إيقاف",callback_data=f"ax:hz:{s['id']}:stop")])
    return InlineKeyboardMarkup(rows)

async def send(s,text,markup=None):
    return await s["bot"].send_message(chat_id=s["cid"],text=text,reply_markup=markup)

async def card(s,text,markup):
    if s.get("mid"):
        try:
            await s["bot"].edit_message_text(chat_id=s["cid"],message_id=s["mid"],text=text,reply_markup=markup)
            return
        except Exception as exc:
            if "message is not modified" in str(exc).lower():return
    msg=await send(s,text,markup);s["mid"]=msg.message_id

def names(s):
    return "، ".join(s["players"].values())

def status(s):
    if s["phase"]=="waiting":
        return f"{LABEL}\n⏳ الدعوة متاحة أربع دقائق.\nاللاعبون ({len(s['players'])}/٤): {names(s)}\n✅ الجاهزون: {len(eligible(s))}\nافتح «دخول اللعبة» في الخاص لتسجيل جاهزيتك. تبدأ تلقائيًا عند جاهزية ٣، أو ابدأ بالجاهزين إذا كانوا لاعبين."
    if s["phase"]=="paused":
        return f"{LABEL}\n⏳ انتظار فك كتم لاعب حتى يكتمل العدد.\nاللاعبون: {names(s)}"
    if s["phase"]=="playing":
        hints="\n".join(f"💡 {name}: {hint}" for name,hint in s["hints"]) or "💡 بانتظار تلميحات اللاعبين…"
        return (f"{LABEL} | الجولة {s['round']}/{MAX_ROUNDS}\n🎯 ضحية الجولة: {s['players'][s['victim']]}\n"
                f"الفئة: {s['category']} | المحاولات المتبقية: {3-s['attempts']}\n"
                f"اللاعبون ({len(s['players'])}/٤): {names(s)}\n\n{hints}\n\n"
                "افتح زر دخول اللعبة لإعطاء تلميح أو تخمين الكلمة في الخاص.")
    return LABEL

def eligible(s):
    return [uid for uid in s["players"] if uid in s["opened"] and not active_mute(s["cid"],uid)]

async def start_match(bot,chat,user):
    cid=chat.id
    if not A.enabled(cid):raise ValueError("الألعاب غير متاحة.")
    if active_mute(cid,user.id):raise ValueError("أنت مكتوم داخل حزّر مؤقتًا.")
    if A.live.muted(cid,user.id):raise ValueError("الألعاب غير متاحة لك حاليًا.")
    existing=SESSIONS.get(cid)
    if existing and current(existing):raise ValueError("توجد جولة حزّر بالفعل. انضم من رسالتها.")
    if cid in A.group.SESSIONS or cid in A.million.SESSIONS or cid in A.MATCHES:
        raise ValueError("توجد منافسة أخرى جارية في القروب.")
    if len(SESSIONS)>=500:raise ValueError("الصالة مشغولة، حاول لاحقًا.")
    deck=list(WORDS);random.shuffle(deck)
    s=dict(cid=cid,chat=chat,bot=bot,id=nonce(),starter=user.id,players={user.id:uidname(user)},
           guests=set(),opened=set(),phase="waiting",join_deadline=time.monotonic()+GROUP_WAIT_SECONDS,round=0,
           deck=deck,served=set(),last_victim=None,victim=None,mid=0,lock=asyncio.Lock(),scores={})
    SESSIONS[cid]=s
    try:
        msg=await send(s,RULES+"\n"+status(s),kb(s,lobby=True));s["mid"]=msg.message_id
        s["join_deadline"]=time.monotonic()+GROUP_WAIT_SECONDS
    except Exception:
        drop(cid);raise
    return s

async def start(up,ctx):
    if not await A.valid(ctx.bot,up.effective_chat,up.effective_user):
        return await A.say(up,"الألعاب غير متاحة.")
    try:s=await start_match(ctx.bot,up.effective_chat,up.effective_user)
    except ValueError as e:return await A.say(up,str(e))
    if up.callback_query:await up.callback_query.answer("أُرسلت دعوة حزّر إلى القروب.")
    return s

async def next_round(s):
    if not current(s):return
    clear_prompts(s)
    if s["round"]>=MAX_ROUNDS:return await finish(s,"اكتملت الجولات.")
    pool=[uid for uid in eligible(s)
          if await allowed(s,SimpleNamespace(id=uid,is_bot=False))]
    if not current(s):return
    if len(pool)<2:
        if s["phase"]=="waiting":return
        if s["phase"]!="paused":
            s["phase"]="paused";s["pause_until"]=time.monotonic()+MUTE_SECONDS+10
            await card(s,status(s),kb(s,lobby=True))
        s["resume_check"]=time.monotonic()+3
        return
    candidates=[u for u in pool if u not in s["served"]]
    if not candidates:
        s["served"].clear();candidates=pool
    if len(candidates)>1 and s["last_victim"] in candidates:
        candidates=[u for u in candidates if u!=s["last_victim"]]
    victim=random.SystemRandom().choice(candidates)
    s["served"].add(victim)
    category,target=s["deck"].pop()
    s.update(phase="playing",round=s["round"]+1,round_token=nonce(),victim=victim,last_victim=victim,
             category=category,target=target,attempts=0,guesses=set(),hints=[],hint_ids=set(),
             deadline=float("inf"))
    arcade_usage.record(db(),s["cid"],GAME,pool)
    try:
        await card(s,status(s),kb(s))
        # A fresh public message makes the role announcement visible every round.
        await send(s,f"🎯 ضحية الجولة {s['round']}: {s['players'][victim]}\nالكلمة محجوبة عنك. لديك ٣ محاولات.",kb(s))
        for uid in pool:
            try:await prompt(s,SimpleNamespace(id=uid))
            except Exception:LOG.debug("Hazzer private prompt unavailable")
    finally:
        s["deadline"]=time.monotonic()+ROUND_SECONDS

async def finish(s,message):
    if SESSIONS.get(s["cid"]) is not s:return
    drop(s["cid"])
    s["phase"]="finished"
    lines=sorted(s["scores"].items(),key=lambda kv:-kv[1])
    summary="\n".join(f"{s['players'][u]}: {p:+d}" for u,p in lines)
    await card(s,f"🏁 {LABEL}\n{message}"+("\n\nنقاط الجولات:\n"+summary if summary else ""),kb(s,finished=True))

async def allowed(s,user,*,shared=False):
    if not current(s) or not user or user.is_bot or A.live.muted(s["cid"],user.id):return False
    if await A.valid(s["bot"],s["chat"],user):return True
    if not shared and user.id not in s["guests"]:return False
    try:
        m=await s["bot"].get_chat_member(chat_id=s["cid"],user_id=user.id)
        return m.user.id==user.id and not m.user.is_bot and m.status=="left" and current(s)
    except Exception:return False

def can_join(s,uid):
    return uid in s["players"] or (s["phase"] in ("waiting","playing","paused","between")
              and time.monotonic()<s["join_deadline"] and len(s["players"])<MAX_PLAYERS)

async def join(s,user,*,guest=False):
    if not current(s) or not can_join(s,user.id):return "اكتمل العدد أو انتهت مهلة الانضمام."
    if active_mute(s["cid"],user.id):return "أنت مكتوم داخل حزّر مؤقتًا."
    if user.id in s["players"]:return None
    s["players"][user.id]=uidname(user)
    if guest:s["guests"].add(user.id)
    if s["phase"]!="between":await card(s,status(s),kb(s,lobby=s["phase"] in ("waiting","paused")))
    return None

async def callback(up,ctx,parts):
    q,user,chat=up.callback_query,up.effective_user,up.effective_chat
    if len(parts)!=4 or not A.groupchat(chat) or not user or user.is_bot:return await q.answer("زر غير متاح.")
    s=SESSIONS.get(chat.id)
    if not s or not current(s) or parts[2]!=s["id"]:return await q.answer("انتهت هذه الجولة.",show_alert=True)
    act=parts[3]
    if not await allowed(s,user):return await q.answer("اللعبة غير متاحة لك.",show_alert=True)
    async with s["lock"]:
        if not current(s):return await q.answer("انتهت الجولة.",show_alert=True)
        if act=="rules":
            return await q.answer("٢–٤ لاعبين. سجّل جاهزيتك في الخاص. الضحية تخمّن كلمة واحدة بثلاث محاولات. الباقون يرسلون التلميحات من زر دخول اللعبة. الفشل: كتم اللعبة فقط ٣ دقائق، ثم فك تلقائي.",show_alert=True)
        if act=="stop":
            if user.id!=s["starter"] and not await CORE["game_can_manage_live"](ctx.bot,user.id,chat.id):
                return await q.answer("الإيقاف لمنشئ اللعبة أو الإدارة.",show_alert=True)
            await q.answer("أُوقفت اللعبة.")
            return await finish(s,"أُوقفت اللعبة.")
        if act=="begin":
            if s["phase"]!="waiting":return await q.answer("بدأت الجولة بالفعل.")
            if user.id!=s["starter"] and not await CORE["game_can_manage_live"](ctx.bot,user.id,chat.id):
                return await q.answer("بدء الجولة لمنشئ اللعبة أو الإدارة.",show_alert=True)
            if len(eligible(s))<2:return await q.answer("انتظر جاهزية لاعبين على الأقل.",show_alert=True)
            await q.answer("تم بدء الجولة.")
            return await next_round(s)
        if act=="join":
            error=await join(s,user)
            return await q.answer(error or "تم الانضمام. افتح زر دخول اللعبة.",show_alert=True)
        if act=="secret":
            if s["phase"]!="playing" or user.id not in s["opened"]:
                return await q.answer("انضم للجولة أولًا.",show_alert=True)
            if active_mute(s["cid"],user.id):return await q.answer("أنت مكتوم داخل اللعبة مؤقتًا.",show_alert=True)
            if user.id==s["victim"]:return await q.answer("أنت الضحية! الكلمة محجوبة عنك.",show_alert=True)
            return await q.answer(f"الكلمة السرية: {s['target']}\nلا تكشفها مباشرة. أرسل تلميحك في الخاص.",show_alert=True)
        return await q.answer("زر غير متاح.")

async def prompt(s,user):
    uid=user.id
    if active_mute(s["cid"],uid):
        return await s["bot"].send_message(chat_id=uid,text="🔇 أنت مكتوم داخل حزّر. تنتهي المدة تلقائيًا بعد ثلاث دقائق من الكتم.")
    if not current(s) or uid not in s["players"]:return
    if s["phase"]!="playing":
        return await s["bot"].send_message(chat_id=uid,text="⏳ انتظر إعلان الجولة في القروب ثم افتح رابط دخول اللعبة مجددًا.")
    victim=uid==s["victim"]
    role="أنت الضحية. الكلمة محجوبة عنك." if victim else f"الكلمة السرية: «{s['target']}»"
    action=f"اكتب تخمينًا من كلمة واحدة. متبقي {3-s['attempts']} محاولات." if victim else "اكتب تلميحًا دون كشف الكلمة أو تهجئتها."
    clues="\n".join(f"💡 {name}: {hint}" for name,hint in s["hints"]) if victim else ""
    msg=await s["bot"].send_message(chat_id=uid,text=f"{LABEL} | الجولة {s['round']}\n{role}\n{action}"+("\n"+clues if clues else ""),
                                    reply_markup=ForceReply(selective=True,input_field_placeholder="اكتب هنا"))
    for key,(session,_,_) in tuple(PROMPTS.items()):
        if key[0]==uid and session is s:PROMPTS.pop(key,None)
    PROMPTS[(uid,msg.message_id)]=(s,s["round_token"],victim)

async def launch(up,ctx,key):
    s=lookup(key);user=up.effective_user
    if not s or not user or user.is_bot:
        return await up.effective_message.reply_text("انتهت دعوة حزّر أو الرابط غير صالح.")
    member=await A.valid(s["bot"],s["chat"],user)
    if not await allowed(s,user,shared=True):
        return await up.effective_message.reply_text("اللعبة غير متاحة لك.")
    async with s["lock"]:
        if not current(s):return await up.effective_message.reply_text("انتهت الجولة.")
        error=await join(s,user,guest=not member)
        if error:return await up.effective_message.reply_text(error)
        was_ready=user.id in s["opened"]
        if not was_ready:
            # Confirm we can reach this player's private bot before starting the clock.
            await up.effective_message.reply_text("✅ تم تسجيل جاهزيتك في حزّر.")
            s["opened"].add(user.id)
        if s["phase"]=="waiting":
            if len(eligible(s))>=3:
                await next_round(s)
                return
            await card(s,status(s),kb(s,lobby=True))
            return
        if s["phase"]=="paused" and len(eligible(s))>=2:
            await next_round(s)
            return
        if s["phase"]=="playing" and not was_ready:
            arcade_usage.record(db(),s["cid"],GAME,[user.id])
            await card(s,status(s),kb(s))
        return await prompt(s,user)

async def resolve(s,success,timeout=False):
    # Called under the session lock; the phase changes before network IO.
    if s["phase"]!="playing":return
    s["phase"]="between";clear_prompts(s)
    uid=s["victim"];name=s["players"][uid]
    val=3 if success else -1 if not timeout else 0
    if val:
        CORE["game_record"](s["cid"],f"hazzer:{s['id']}:{s['round_token']}",uid,name,GAME,val,success)
        s["scores"][uid]=s["scores"].get(uid,0)+val
    if not success and not timeout:
        suspend(s,uid)
    s["next_at"]=time.monotonic()+3
    if success:
        message=f"🎉 أحسنت {name}! الإجابة الصحيحة: {s['target']}. (+٣ نقاط)"
    elif timeout:
        message=f"⏳ انتهى وقت الجولة. الكلمة كانت: {s['target']}."
    else:
        message=f"❌ انتهت محاولات {name}. الكلمة كانت: {s['target']}. (−١ نقطة)"
    if not success and not timeout:
        # One delivery keeps the result and the mute announcement together.
        message+=f"\n🔇 تم كتم الضحية «{name}» داخل حزّر لمدة ٣ دقائق."
    await send(s,message)
    await card(s,message+"\nالجولة التالية قريبًا.",kb(s,lobby=True))

async def private_input(up,ctx):
    msg,user=up.effective_message,up.effective_user
    ref=getattr(msg,"reply_to_message",None)
    if not user or not ref or not msg.text:return False
    binding=PROMPTS.get((user.id,ref.message_id))
    if not binding:
        # A stale ForceReply must not reach unrelated private bot workflows.
        if (getattr(getattr(ref,"from_user",None),"id",None)==getattr(ctx.bot,"id",None)
                and getattr(ref,"text","") and ref.text.startswith(LABEL+" | الجولة ")):
            await msg.reply_text("انتهت هذه المحاولة. افتح رابط دخول اللعبة من القروب.")
            return True
        return False
    s,stamp,was_victim=binding
    if not await allowed(s,user,shared=True):
        return True
    async with s["lock"]:
        if PROMPTS.get((user.id,ref.message_id)) is not binding:return True
        PROMPTS.pop((user.id,ref.message_id),None)
        if not current(s) or s["phase"]!="playing" or s["round_token"]!=stamp or user.id not in s["players"] or was_victim!=(user.id==s["victim"]):
            await msg.reply_text("انتهت الجولة. افتح رابط دخول اللعبة مجددًا.");return True
        if active_mute(s["cid"],user.id):
            await msg.reply_text("أنت مكتوم داخل اللعبة مؤقتًا.");return True
        if time.monotonic()>=s["deadline"]:
            await resolve(s,False,timeout=True);return True
        text=msg.text.strip()
        if was_victim:
            if not single_word(text):
                await msg.reply_text("الإجابة كلمة عربية واحدة فقط؛ لم تُحسب محاولة.")
            elif guess_key(text) in s["guesses"]:
                await msg.reply_text("سبق أن خمّنت هذه الكلمة؛ جرّب غيرها.")
            else:
                s["guesses"].add(guess_key(text));s["attempts"]+=1
                if correct(text,s["target"]):
                    await resolve(s,True);await msg.reply_text("✅ صحيح!");return True
                if s["attempts"]>=3:
                    await resolve(s,False);await msg.reply_text("انتهت محاولاتك. سيتم فك الكتم تلقائيًا.");return True
                await msg.reply_text(f"❌ غير صحيحة. تبقّى {3-s['attempts']} محاولات.")
                await card(s,status(s),kb(s))
        else:
            from hazzer_words import normalize
            normal=normalize(text)
            if (not 2<=len(text)<=90 or not re.fullmatch(r"[\u0600-\u06ff0-9 ،؟!]+",text)
                    or any(unicodedata.category(c)=="Cf" for c in text)
                    or not any(c.isalpha() for c in text)):
                await msg.reply_text("اكتب تلميحًا عربيًا قصيرًا دون روابط أو منشن.")
            elif CORE.get("detect_abusive_language",lambda _:False)(normal):
                await msg.reply_text("التلميح يحتوي لفظًا غير مسموح بنشره في القروب.")
            elif leaks(text,s["target"]):
                await msg.reply_text("هذا التلميح يكشف الكلمة؛ لم يُنشر. جرّب وصفًا مختلفًا.")
            elif normal in s["hint_ids"]:
                await msg.reply_text("هذا التلميح موجود بالفعل.")
            elif len(s["hints"])>=MAX_HINTS:
                await msg.reply_text("وصلت الجولة للحد الأقصى من التلميحات.")
            else:
                s["hint_ids"].add(normal);s["hints"].append((s["players"][user.id],text))
                clue=f"💡 تلميح من {s['players'][user.id]}: {text}"
                await send(s,clue)
                # Shared-link guests may not have access to group messages.
                try:await s["bot"].send_message(chat_id=s["victim"],text=clue)
                except Exception:pass
                await card(s,status(s),kb(s))
                await msg.reply_text("✅ ظهر تلميحك للقروب.")
        if current(s) and s["phase"]=="playing":await prompt(s,user)
    return True

async def tick(bot):
    # Release notices are best-effort, while expiry itself is unconditional.
    for cid,uid,name,expires in db().execute("SELECT chat_id,user_id,name,expires_at FROM tg_hazzer_cooldowns WHERE expires_at<=?",(time.time(),)).fetchall():
        key=(cid,uid,expires)
        if NOTICE_RETRY.get(key,0)>time.monotonic():continue
        try:
            await bot.send_message(chat_id=cid,text=f"🔊 تم فك الكتم عن «{name}» داخل حزّر.")
        except Exception as exc:
            # A permanently inaccessible group cannot receive a notice. Transient
            # failures retry without extending the game-only cooldown.
            if type(exc).__name__ in ("Forbidden","BadRequest"):
                LOG.warning("Hazzer unmute notice permanently unavailable")
            else:
                NOTICE_RETRY[key]=time.monotonic()+30
                continue
        db().execute("DELETE FROM tg_hazzer_cooldowns WHERE chat_id=? AND user_id=? AND expires_at=?",(cid,uid,expires));db().commit()
        NOTICE_RETRY.pop(key,None)
    for s in tuple(SESSIONS.values()):
        async with s["lock"]:
            if SESSIONS.get(s["cid"]) is not s:continue
            if not current(s):drop(s["cid"]);continue
            try:
                now=time.monotonic()
                if s["phase"]=="waiting" and now>=s["join_deadline"]:
                    if len(eligible(s))>=2:await next_round(s)
                    if s["phase"]=="waiting":await finish(s,"انتهت مهلة الانتظار دون جاهزية لاعبين.")
                elif s["phase"]=="playing" and now>=s["deadline"]:
                    await resolve(s,False,timeout=True)
                elif s["phase"]=="between" and now>=s["next_at"]:await next_round(s)
                elif s["phase"]=="paused":
                    if now>=s["pause_until"]:await finish(s,"لم يتبقّ عدد كافٍ من اللاعبين.")
                    elif now>=s.get("resume_check",0) and len(eligible(s))>=2:await next_round(s)
            except Exception:LOG.exception("Hazzer timer failed")

async def worker(app):
    while True:
        try:await tick(app.bot)
        except Exception:LOG.exception("Hazzer worker failed")
        await asyncio.sleep(2)
