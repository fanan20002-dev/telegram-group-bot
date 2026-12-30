"""Group-wide timed contests, category navigation, and public participation."""
import asyncio,random,time,uuid,json,logging,io,re
from telegram import InlineKeyboardButton,InlineKeyboardMarkup
from telegram.error import BadRequest
from PIL import Image,ImageDraw
from student_art import fit
from arena_waiting import GROUP_WAIT_SECONDS
from arcade_group_banks import BANKS as NEW_BANKS,norm,render_color
log=logging.getLogger("groupbot.arcade.group")
A=None;CORE=None
SESSIONS={};TIMERS={};LAST={}
WIN_POINTS=3;LOSS_POINTS=-1;DRAW_POINTS=0
QUESTION_CORRECT_POINTS=3;QUESTION_WRONG_POINTS=1
GROUP_JOIN_SECONDS=GROUP_WAIT_SECONDS
NATIVE={"dice":("🎲",6),"football":("⚽",5),"basketball":("🏀",5)}
CATEGORIES={
"culture":("🧠 الثقافة والذكاء",("quiz","riddle","math","guess","whoami","challenge")),
"words":("🔤 الكلمات والحروف",("letters","scramble","speed","poetry","hazzer")),
"visual":("🎨 الصور والألوان والشعارات",("image","colors","logos")),
"challenges":("⚔️ التحديات",("duel","chair")),
"strategy":("♟️ الألعاب الاستراتيجية",("chess","baloot","snake")),
"sports":("⚽ الرياضة والترفيه",("dice","football","basketball","pool","carrom","hockey"))
}
LABELS={"letters":"🌍 اسم حيوان نبات جماد بلاد","colors":"🎨 تحدي الألوان","scramble":"🔀 ترتيب الحروف والكلمات","whoami":"🕵️ من أنا؟"}
MENU="🎮 🏆 مركز الألعاب والتحديات\n━━━━━━━━━━━━━━━━━━\nمسابقات مفتوحة لكل أعضاء القروب؛ أول إجابة تنهي السؤال.\nبداية الموسم ٥ نقاط. ✅ الفوز +3 | ❌ الخسارة أو الانسحاب −1 | 🤝 التعادل 0.\nالعب واجمع النقاط وارتقِ بالألقاب. اختر قسمًا:"
def btn(t,d):return InlineKeyboardButton(t,callback_data=d)
def kb(rows):return InlineKeyboardMarkup(rows)
def token():return uuid.uuid4().hex[:16]
async def stop_ack(q):
    # An expired callback acknowledgement must never prevent a valid stop.
    try:await q.answer("تم إيقاف اللعبة.")
    except Exception:pass
def stop_key(s):return f"ax:g:{s['id']}:stop"
def stop_kb(s):return kb([[btn("⏹️ إيقاف المسابقة",stop_key(s))]])
def install(a,g):
    global A,CORE
    A=a;CORE=g
    g["GAME_LABELS"].update(LABELS)
    a.BANKS.update(NEW_BANKS)
    g["db"].execute("""CREATE TABLE IF NOT EXISTS tg_arcade_v5_group_decks(
        chat_id INTEGER NOT NULL,kind TEXT NOT NULL,remaining TEXT NOT NULL,cycle INTEGER NOT NULL DEFAULT 1,
        PRIMARY KEY(chat_id,kind))""");g["db"].commit()
def menu(bot=None,cid=None):
    entry = [[InlineKeyboardButton("🕹️ الألعاب التفاعلية",url=A.lounge.menu_url(bot,cid,CORE["TOKEN"]))]] if bot and cid and A.enabled(cid) else []
    return kb(entry+[[btn("🏆 مليونيرات القروب","ax:milboard:all")]]+[[btn(t,f"ax:gcat:{k}")] for k,(t,_) in CATEGORIES.items()]+[
        [btn("🏆 نخبة أبطال الألعاب","ax:t:elite")],[btn("🏆 ترتيب كل لعبة","gm:boards:0")],
        [btn("🏅 تدرج الألقاب","ax:t:ladder"),btn("⭐ نقاطي ولقبي","ax:t:mine")],
        [btn("📅 المتصدرون أسبوعيًا","gm:top:week"),btn("🗓️ شهريًا","gm:top:month")],
        [btn("⚙️ إعدادات الألعاب","gm:settings")],[btn("⬅️ مركز خدمات الأعضاء","public:back")]])
def banner():
    """Black pre-game cover with a gold frame, independent of the Telegram theme."""
    im=Image.new("RGB",(1000,560),"#090909");d=ImageDraw.Draw(im)
    d.rounded_rectangle((28,28,972,532),radius=42,outline="#d2af68",width=5)
    d.ellipse((353,52,647,346),fill="#191919",outline="#dfbe78",width=8)
    # Controller with directional pad and buttons.
    d.rounded_rectangle((385,135,615,262),radius=45,fill="#eee9de",outline="#bd974f",width=5)
    d.rounded_rectangle((414,168,475,187),radius=6,fill="#232323")
    d.rounded_rectangle((435,147,454,208),radius=6,fill="#232323")
    for (x,y,c) in [(560,163,"#cc9950"),(584,187,"#5c96b8"),(560,211,"#cc9950"),(536,187,"#5c96b8")]:d.ellipse((x-10,y-10,x+10,y+10),fill=c)
    d.rounded_rectangle((486,220,514,228),radius=4,fill="#232323")
    fit(d,"مركز الألعاب",(70,360,930,450),80,"#f3d796")
    fit(d,"اختر لعبتك وابدأ التحدي",(90,450,910,507),40,"#f2f2f2")
    bio=io.BytesIO();im.save(bio,"JPEG",quality=86);bio.seek(0);bio.name="game_center.jpg";return bio
async def start_banner(cid,bot):
    # Keep callbacks on a text message. A banner is sent once per group per 10 minutes
    # with no keyboard to avoid trying to edit a photo as text.
    key=(cid,"banner");now=time.monotonic()
    if now-LAST.get(key,-1e9)>600:
        LAST[key]=now
        try:await bot.send_photo(chat_id=cid,photo=banner())
        except Exception:log.debug("Game center banner unavailable")
async def show_menu(up,ctx,edit=False):
    q=up.callback_query;cid=up.effective_chat.id
    await start_banner(cid,ctx.bot)
    if q:
        await q.answer()
        try:await q.edit_message_text(MENU,reply_markup=menu(ctx.bot,cid))
        except BadRequest as exc:
            if "not modified" not in str(exc).lower():await ctx.bot.send_message(chat_id=cid,text=MENU,reply_markup=menu(ctx.bot,cid))
    else:await up.effective_message.reply_text(MENU,reply_markup=menu(ctx.bot,cid),do_quote=False)
async def category(up,ctx,parts):
    q=up.callback_query
    if not await A.valid(ctx.bot,up.effective_chat,up.effective_user):return await q.answer("الألعاب غير متاحة.",show_alert=True)
    if len(parts)!=3 or parts[2] not in CATEGORIES:return await q.answer("قسم غير صالح.")
    title,keys=CATEGORIES[parts[2]]
    rows=[[btn(CORE["GAME_LABELS"][k],f"gm:play:{k}") for k in keys[i:i+2]] for i in range(0,len(keys),2)]
    rows.append([btn("⬅️ مركز الألعاب","gm:menu")])
    await q.answer();await q.edit_message_text(title+"\nاختر اللعبة. جميع الأعضاء يستطيعون المشاركة حسب نوع اللعبة.",reply_markup=kb(rows))
def is_group_kind(kind):
    return kind in A.BANKS or kind in NEW_BANKS or kind=="duel" or kind in NATIVE
def getbank(kind):
    if kind=="duel":
        return [x for k in ("quiz","riddle","math","guess","poetry","whoami") for x in A.BANKS[k]]
    return A.BANKS[kind]
def draw_question(cid,kind,first=False):
    bank=getbank(kind);db=CORE["db"]
    row=db.execute("SELECT remaining,cycle FROM tg_arcade_v5_group_decks WHERE chat_id=? AND kind=?",(cid,kind)).fetchone()
    remaining=json.loads(row[0]) if row else [];cycle=row[1] if row else 0
    remaining=[i for i in remaining if isinstance(i,int) and 0<=i<len(bank)]
    if not remaining:remaining=list(range(len(bank)));random.shuffle(remaining);cycle+=1
    elif first:random.shuffle(remaining)
    idx=remaining.pop(0)
    db.execute("""INSERT INTO tg_arcade_v5_group_decks VALUES(?,?,?,?) ON CONFLICT(chat_id,kind) DO UPDATE SET remaining=excluded.remaining,cycle=excluded.cycle""",(cid,kind,json.dumps(remaining),cycle));db.commit()
    return bank[idx]
def current(s):
    return SESSIONS.get(s["cid"]) is s and A.enabled(s["cid"])
def cancel(s):
    task=TIMERS.pop(s["cid"],None)
    if task and task is not asyncio.current_task() and not task.done():task.cancel()
def drop(cid):
    s=SESSIONS.pop(cid,None)
    if s:cancel(s)
def arm(s,seconds,fn):
    cancel(s);stamp=s["token"]
    async def task():
        try:
            await asyncio.sleep(seconds)
            if current(s) and s["token"]==stamp:await fn(s)
            elif SESSIONS.get(s["cid"]) is s and not A.enabled(s["cid"]):drop(s["cid"])
        except asyncio.CancelledError:pass
        except Exception:log.exception("Group game timer");drop(s["cid"])
    TIMERS[s["cid"]]=asyncio.create_task(task())
async def announce_join(bot,chat_id,message,game,starter,how):
    """Point current group members to the game's original action, without granting access."""
    link=getattr(message,"link",None)
    if not link:return # Basic (non-supergroup) chats have no Telegram message links.
    try:
        await bot.send_message(chat_id=chat_id,text=f"🎮 بدأ {starter} «{game}». {how}",
                               reply_markup=kb([[InlineKeyboardButton("🔗 افتح رسالة المشاركة",url=link)]]),
                               disable_notification=True)
    except Exception:log.debug("Group game participation link unavailable")
async def point_to_live_card(s, current_message):
    original=s.get("waiting_mid")
    link=getattr(current_message,"link",None)
    if not original or not link:return
    try:
        await s["bot"].edit_message_text(chat_id=s["cid"],message_id=original,
            text=f"🎮 {game_label(s['kind'])} · الجولة جارية والمشاركة مفتوحة",
            reply_markup=kb([[InlineKeyboardButton("انضم إلى الجولة الجارية",url=link)]]))
    except Exception:log.debug("Current group activity link unavailable")


def game_label(k):
    return A.label(k)
def group_card(s):
    item=s["item"];text=f"{game_label(s['kind'])} — مسابقة جماعية\nالسؤال {s['round']}/15 | أول إجابة تحسم السؤال | ترتيب داخلي: ✅ +3 / ❌ +1\n"
    if s.get("previous"):text+=s["previous"]+"\n"
    text+="\n"+item.prompt
    pref=f"ax:g:{s['token']}:"
    if item.kind=="typing":text+="\nاكتب: /type "+item.answer
    elif item.kind=="text":text+="\nأجب بالرد على رسالة السؤال أو بكتابة «جواب: ...»."
    rows=[]
    if item.kind=="choice":rows=[[btn(opt,pref+str(i))] for i,opt in enumerate(s["options"])]
    rows.append([btn("⏹️ إيقاف المسابقة",stop_key(s))])
    return text,kb(rows)
async def edit_old(s,text,markup=None):
    if not s.get("mid"):return
    try:
        if s.get("visual"):await s["bot"].edit_message_caption(chat_id=s["cid"],message_id=s["mid"],caption=text[:1024],reply_markup=markup)
        else:await s["bot"].edit_message_text(chat_id=s["cid"],message_id=s["mid"],text=text,reply_markup=markup)
    except BadRequest:pass
    except Exception:log.debug("Previous game card could not be edited")
def record_outcome(cid,event,game,names,participants,winners):
    """One idempotent ledger result per participant; an empty winners set is a draw."""
    for uid in participants:
        won=uid in winners
        pts=DRAW_POINTS if not winners else WIN_POINTS if won else LOSS_POINTS
        CORE["game_record"](cid,event,uid,names.get(uid,"عضو"),game,pts,won)

async def finish(s,message,query=None,completed_quiz=False):
    if SESSIONS.get(s["cid"]) is not s:return
    drop(s["cid"]);s["phase"]="finished"
    if completed_quiz and len(s["scores"])>=2:
        top=max(s["scores"].values());leaders={uid for uid,p in s["scores"].items() if p==top}
        winners=leaders if len(leaders)==1 else set()
        record_outcome(s["cid"],"group-result:"+s["id"],s["kind"],s["names"],s["scores"],winners)
        if winners:message+=f"؛ الفائز {s['names'][next(iter(winners))]} (+3)، وبقية المشاركين (−1)."
        else:message+="؛ تعادل في الصدارة، بلا زيادة أو خصم."
    elif completed_quiz:
        message+="؛ لم تكتمل منافسة بين مشاركين، بلا نقاط تصنيف."
    if query:await stop_ack(query)
    result=sorted(s["scores"].items(),key=lambda kv:-kv[1])[:10]
    text=f"🏁 {message}\n{game_label(s['kind'])}"
    if result:text+="\n\n🏆 ترتيب الجولة:\n"+"\n".join(f"{i}. {s['names'].get(u,'عضو')} — {p} نقطة" for i,(u,p) in enumerate(result,1))
    else:text+="\nلا توجد نقاط في هذه الجولة."
    # Existing photo captions are not required for navigating menu.
    await edit_old(s,(s.get("previous","")+"\n" if s.get("previous") else "")+"🏁 انتهت المسابقة.")
    try:await s["bot"].send_message(chat_id=s["cid"],text=text,reply_markup=kb([[btn("🔄 جولة جديدة","gm:play:"+("logos" if s["kind"].startswith("logo_") else s["kind"])),btn("⬅️ الألعاب","gm:menu")]]))
    except Exception:log.debug("Game result delivery unavailable")
async def show_question(s):
    if not current(s):
        if SESSIONS.get(s["cid"]) is s:drop(s["cid"])
        return
    s["item"]=draw_question(s["cid"],s["kind"],s["round"]==1)
    item=s["item"];s["token"]=token();s["phase"]="publishing";s["attempts"]=set();s["options"]=[item.answer,*item.wrong]
    random.shuffle(s["options"])
    text,markup=group_card(s);s["visual"]=bool(item.visual)
    try:
        if item.visual:
            photo=render_color(item.visual) if item.visual[0]=="color" else A.image_bytes(item.visual)
            sent=await s["bot"].send_photo(chat_id=s["cid"],photo=photo,caption=text,reply_markup=markup)
        else:sent=await s["bot"].send_message(chat_id=s["cid"],text=text,reply_markup=markup)
        s["mid"]=sent.message_id
        if not current(s):
            if SESSIONS.get(s["cid"]) is s:drop(s["cid"])
            return
        s["phase"]="open";s["deadline"]=time.monotonic()+60;arm(s,60,timeout)
        await point_to_live_card(s,sent)
    except Exception:
        if SESSIONS.get(s["cid"]) is s:drop(s["cid"])
        log.exception("Could not deliver group question")
async def advance(s,message,won=False):
    if not current(s):
        if SESSIONS.get(s["cid"]) is s:drop(s["cid"])
        return
    s["previous"]=message;s["inactive"]=0 if won or s["attempts"] else s["inactive"]+1
    if s["inactive"]>=3:return await finish(s,"توقفت المسابقة بعد ثلاثة أسئلة بلا مشاركة")
    if s["round"]>=15:return await finish(s,"اكتملت المسابقة من 15 سؤالًا",completed_quiz=True)
    # A short pause ensures all users can read the result before the next card.
    s["round"]+=1;s["phase"]="between"
    if won:delay=1.2
    else:delay=1.5
    arm(s,delay,show_question)
async def timeout(s):
    if not current(s) or s["phase"]!="open":return
    s["phase"]="between";cancel(s)
    answer=s["item"].answer
    s["previous"]=f"⏳ السابقة: {answer}"
    await edit_old(s,f"⏳ انتهت المهلة. الإجابة: {answer}",stop_kb(s))
    await advance(s,f"⏳ السابقة: {answer}")
async def award(s,user,correct,q=None):
    if not current(s) or s["phase"]!="open":return False
    if time.monotonic()>=s["deadline"]:
        if q:await q.answer("انتهت المهلة.",show_alert=True)
        return False
    s["phase"]="resolving";cancel(s)
    uid=user.id;name=A.uidname(user);s["attempts"].add(uid)
    points=QUESTION_CORRECT_POINTS if correct else QUESTION_WRONG_POINTS
    # Claim before the first await; question points only affect this round.
    s["scores"][uid]=s["scores"].get(uid,0)+points;s["names"][uid]=name
    answer=s["item"].answer
    msg=(f"🏆 {name} — إجابة صحيحة! +{points} نقاط" if correct else f"❌ {name} — إجابة خاطئة. +{points} نقطة")+f"\n✅ الإجابة: {answer}"
    s["previous"]=msg
    if q:
        try:await q.answer("إجابة صحيحة! +3 في ترتيب الجولة" if correct else "إجابة خاطئة. +1 في ترتيب الجولة")
        except Exception:pass
    if not current(s):return True
    await edit_old(s,msg,stop_kb(s))
    await advance(s,msg,correct);return True
def fresh_state(up,ctx,kind):
    chat,user=up.effective_chat,up.effective_user
    return {"cid":chat.id,"chat":chat,"bot":ctx.bot,"starter":user.id,"starter_name":A.uidname(user),"kind":kind,"id":token(),"token":token(),"phase":"new","round":1,"scores":{},"names":{},"attempts":set(),"inactive":0,"mid":0,"visual":False}
async def start(up,ctx,kind):
    if not await A.valid(ctx.bot,up.effective_chat,up.effective_user):return await A.say(up,"الألعاب غير متاحة.")
    cid=up.effective_chat.id
    if not A.enabled(cid):return await A.say(up,"الألعاب متوقفة.")
    if cid in A.million.SESSIONS:return await A.say(up,"مسابقة المليون جارية؛ انتظر نهايتها.")
    if cid in SESSIONS:
        return await A.say(up,"توجد مسابقة جماعية؛ انضم من رسالتها أو شارك في السؤال الجاري.")
    s=fresh_state(up,ctx,kind);SESSIONS[cid]=s
    if up.callback_query:await up.callback_query.answer()
    s["phase"]="waiting"
    text=f"🎮 {game_label(kind)} — بانتظار مشارك من القروب لمدة أربع دقائق.\nالمنضمّون: {s['starter_name']}"
    try:
        msg=await ctx.bot.send_message(chat_id=cid,text=text,reply_markup=kb([
            [btn("✅ انضمام",f"ax:g:{s['token']}:join")],[btn("⏹ إيقاف",stop_key(s))]]))
        if not current(s):return
        s["mid"]=s["waiting_mid"]=msg.message_id;s["deadline"]=time.monotonic()+GROUP_JOIN_SECONDS
        arm(s,GROUP_JOIN_SECONDS,waiting_finish)
        await announce_join(ctx.bot,cid,msg,game_label(kind),s["starter_name"],"اضغط «انضمام» من رسالة الانتظار خلال أربع دقائق.")
    except Exception:
        if SESSIONS.get(cid) is s:drop(cid)
        raise
async def show_native(s):
    if not current(s):return
    s.update(phase="publishing",rolls={},token=token())
    text=f"{game_label(s['kind'])} — تحدٍ جماعي لمدة 30 ثانية\nاضغط مشاركة مرة واحدة؛ أعلى نتيجة تفوز. عند التعادل يفوز الأسبق. الفائز +3 نقاط، وبقية المشاركين −1."
    try:
        msg=await s["bot"].send_message(chat_id=s["cid"],text=text,reply_markup=kb([
            [btn("🎯 شارك الآن",f"ax:g:{s['token']}:roll")],[btn("⏹ إيقاف",stop_key(s))]]))
        if not current(s):return
        s.update(phase="native",mid=msg.message_id,deadline=time.monotonic()+30)
        arm(s,30,native_finish)
    except Exception:
        if SESSIONS.get(s["cid"]) is s:drop(s["cid"])
        log.exception("Could not deliver group game")
async def waiting_finish(s):
    if current(s) and s["phase"]=="waiting":
        await finish(s,"انتهت مهلة الانتظار دون انضمام مشارك")
async def native_finish(s):
    if not current(s) or s["phase"]!="native":return
    s["phase"]="resolving"
    if len(s["rolls"])<2:return await finish(s,"لم تكتمل المنافسة؛ لا زيادة أو خصم")
    uid=max(s["rolls"],key=lambda u:s["rolls"][u])
    pts=s["rolls"][uid];name=s["names"][uid]
    record_outcome(s["cid"],"native-result:"+s["id"],s["kind"],s["names"],s["rolls"],{uid})
    s["scores"].update(s["rolls"])
    await finish(s,f"🏆 الفائز {name} بنتيجة {pts}/{NATIVE[s['kind']][1]} (+3 نقاط؛ بقية المشاركين −1)")
async def callback(up,ctx,parts):
    q,user,chat=up.callback_query,up.effective_user,up.effective_chat
    if not A.groupchat(chat) or not user or user.is_bot:return await q.answer("المسابقة غير متاحة.",show_alert=True)
    s=SESSIONS.get(chat.id)
    if not s or len(parts)!=4:return await q.answer("انتهت المسابقة.",show_alert=True)
    act=parts[3]
    # A stop is bound to the whole session, not to the rotating question token.
    if act=="stop":
        if parts[2]!=s["id"] or not current(s):return await q.answer("انتهت هذه المسابقة.",show_alert=True)
        if user.id!=s["starter"]:return await q.answer("إيقاف المسابقة لمن بدأها فقط.",show_alert=True)
        return await finish(s,"أوقف منشئ المسابقة الجولة؛ لا نقاط تصنيف",query=q)
    if not await A.valid(ctx.bot,chat,user):return await q.answer("المسابقة غير متاحة.",show_alert=True)
    if not current(s) or s["token"]!=parts[2] or s["mid"]!=q.message.message_id:return await q.answer("انتهى السؤال. شارك في السؤال الجديد.",show_alert=True)
    if act=="join" and s["phase"]=="waiting":
        if time.monotonic()>=s["deadline"]:return await q.answer("انتهت مهلة الانضمام.",show_alert=True)
        if user.id==s["starter"]:return await q.answer("أنت منشئ المسابقة، انتظر مشاركًا آخر.")
        s["phase"]="starting";cancel(s)
        try:await q.answer("انضممت. بدأت المسابقة!")
        except BadRequest:pass
        await edit_old(s,f"🎮 {game_label(s['kind'])} — انضم {A.uidname(user)} وبدأت المسابقة.")
        return await (show_native(s) if s["kind"] in NATIVE else show_question(s))
    if act=="roll" and s["phase"]=="native":
        if time.monotonic()>=s["deadline"]:return await q.answer("انتهت مهلة المشاركة.",show_alert=True)
        if user.id in s["rolls"]:return await q.answer("شاركت بالفعل.",show_alert=True)
        value=random.SystemRandom().randint(1,NATIVE[s["kind"]][1]);s["rolls"][user.id]=value;s["names"][user.id]=A.uidname(user)
        return await q.answer(f"🎯 نتيجتك {value}/{NATIVE[s['kind']][1]}. انتظر إعلان الفائز.",show_alert=True)
    if s["phase"]!="open" or s["item"].kind!="choice":return await q.answer("انتهى السؤال أو غير صالح.")
    if user.id in s["attempts"]:return await q.answer("لك محاولة واحدة لكل سؤال.",show_alert=True)
    try:i=int(act);assert 0<=i<len(s["options"])
    except (ValueError,AssertionError):return await q.answer("خيار غير صالح.")
    await award(s,user,s["options"][i]==s["item"].answer,q)
async def text_answer(up,ctx,typing=False):
    chat,user,msg=up.effective_chat,up.effective_user,up.effective_message
    if not A.groupchat(chat) or not user or not msg:return False
    s=SESSIONS.get(chat.id)
    if not s or s["phase"]!="open" or s["item"].kind not in ("text","typing"):return False
    stamp=s["token"]
    if typing:
        if s["item"].kind!="typing":return False
        answer=" ".join(ctx.args or [])
    else:
        text=(msg.text or "").strip();reply=getattr(msg,"reply_to_message",None)
        if reply and reply.message_id!=s["mid"]:return False
        if text.startswith(("جواب:","جواب：")):answer=re.split("[:：]",text,maxsplit=1)[1]
        elif reply and reply.message_id==s["mid"]:answer=text
        else:return False
    if not answer.strip() or not await A.valid(ctx.bot,chat,user):return True
    if not current(s) or s["phase"]!="open" or s["token"]!=stamp:return True
    if user.id in s["attempts"]:return True
    item=s["item"]
    aliases=getattr(item,"aliases",()) or (norm(item.answer),)
    correct=(answer.strip()==item.answer if item.kind=="typing" else norm(answer) in aliases)
    await award(s,user,correct)
    return True
