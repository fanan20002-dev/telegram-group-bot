"""Original group Million Challenge; virtual prizes, verified consent, durable records."""
import arcade_live as live
import arena_quiz_voice
import million_result_voice
import million_balance as wallet
import asyncio, io, json, logging, math, random, time, uuid
import arena_waiting as waiting
from PIL import Image, ImageDraw, ImageFont, features
from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.error import BadRequest
from arcade_million_bank import GENERAL_LOOKUP as LOOKUP, TOPICS
log=logging.getLogger("groupbot.million")
CORE=None; A=None
SESSIONS={};TIMERS={};ART={};BOARDS={};REFRESH={}
PRIZES=wallet.PRIZES
DUEL_SEATS=2
COMPUTER_ID=-1
QUESTION_SECONDS=30
READY_GRACE=9
WIN_POINTS=3
RESIGN_POINTS=-5
READ_LEAD=1.5
REVEAL_SECONDS=13
STAGES=("البداية","التحدي","الاحتراف","النخبة","المليون")
COLORS=("#40bba5","#62a6ff","#bd94ff","#eca95a","#efc76a")
RULES=f"""💰 مسابقة المليون
━━━━━━━━━━━━━━━━━━
مواجهة مع لاعب آخر أو الكمبيوتر في ٢٥ سؤالًا عامًا على ٥ مراحل. يقرأ المقدّم السؤال، ثم يبدأ عدّاد {QUESTION_SECONDS} ثانية للإجابة.
تبدأ بـ٥٠٬٠٠٠ ريال افتراضي. الخطأ أو انتهاء الوقت يخصم ٢٥٬٠٠٠ دون النزول تحت الصفر. إذا سبقك الخصم بإجابة صحيحة قبل اختيارك فلا خصم عليك. يكمل اللاعب حتى عند الصفر.
الزيادة تبدأ من ثالث إجابة صحيحة. إذا وصل الرصيد إلى ٥٠٠٬٠٠٠ أو أكثر، تختار حفظ رصيدك والخروج أو المواصلة. عدم الاختيار خلال ٢٠ ثانية يحفظ الرصيد.
تتوزع الزيادات على إجاباتك الصحيحة؛ عند نهاية المسابقة يُعلن رصيدك الافتراضي النهائي.
لكل لاعب اختيار واحد. أول إجابة صحيحة تحسم السؤال بعد عرضه للطرفين. إذا أخطأ الأول تبقى الفرصة للثاني. يفوز صاحب أعلى رصيد، وتُعلن نتيجة التعادل عند تساوي الرصيد. الفوز بالمباراة يضيف ٣ نقاط في التصنيف؛ الانسحاب أثناء اللعب يخصم ٥ نقاط وينهيها للطرفين.
وسائل المساعدة مرة واحدة لكل متسابق: استبعاد خيارين، واستطلاع الجمهور عند توفر أصوات.
⚖️ قسم النزاهة:
أقسم بالله العظيم أن أشارك بنزاهة وأمانة، وألا أغش أو أبحث عن الإجابات أو أستعين بوسيلة خارجية (باستثناء وسائل المساعدة الرسمية)، وأوافق على الشروط.
اضغط «أوافق» للانضمام خلال 60 ثانية. جميع الجوائز افتراضية وغير قابلة للسحب."""

def db():return CORE["db"]
def now():return CORE["now"]()
def token():return uuid.uuid4().hex[:16]
def btn(t,d):return InlineKeyboardButton(t,callback_data=d)
def kb(rows):return InlineKeyboardMarkup(rows)
def money(n):return f"{n:,}"
def prize(solved):return wallet.TARGETS[min(max(solved,0),wallet.MAX_ROUNDS)]
def install(a,g):
    global CORE,A
    A=a;CORE=g
    g["GAME_LABELS"]["million"]="💰 مسابقة المليون"
    if g.get("__name__")=="__main__":million_result_voice.warm()
    db().executescript("""
    CREATE TABLE IF NOT EXISTS tg_million_decks(
      chat_id INTEGER NOT NULL,level INTEGER NOT NULL,remaining TEXT NOT NULL,cycle INTEGER NOT NULL DEFAULT 1,
      PRIMARY KEY(chat_id,level)
    );
    CREATE TABLE IF NOT EXISTS tg_million_deck_recent(
      chat_id INTEGER NOT NULL,level INTEGER NOT NULL,seen TEXT NOT NULL,PRIMARY KEY(chat_id,level)
    );
    CREATE TABLE IF NOT EXISTS tg_million_games(
      chat_id INTEGER NOT NULL,session TEXT NOT NULL,started_at TEXT NOT NULL,ended_at TEXT,
      status TEXT NOT NULL,round INTEGER NOT NULL DEFAULT 0,starter INTEGER NOT NULL,
      PRIMARY KEY(chat_id,session)
    );
    CREATE TABLE IF NOT EXISTS tg_million_players(
      chat_id INTEGER NOT NULL,session TEXT NOT NULL,user_id INTEGER NOT NULL,name TEXT NOT NULL,
      consent_at TEXT NOT NULL,status TEXT NOT NULL,solved INTEGER NOT NULL DEFAULT 0,
      speedwins INTEGER NOT NULL DEFAULT 0,points INTEGER NOT NULL DEFAULT 0,
      provisional INTEGER NOT NULL DEFAULT 0,earned INTEGER NOT NULL DEFAULT 0,
      PRIMARY KEY(chat_id,session,user_id)
    );
    CREATE INDEX IF NOT EXISTS idx_million_scores ON tg_million_players(chat_id,user_id);
    """)
    # Interrupted contests never award provisional balances. Committed wins and
    # historical scores remain; no stale buttons can revive a process-local game.
    db().execute("UPDATE tg_million_players SET status='cancelled',provisional=0 WHERE status='active'")
    db().execute("UPDATE tg_million_games SET status='interrupted',ended_at=? WHERE status IN ('lobby','playing')",(now(),))
    db().commit()
def draw(cid,l,avoid_topics=()):
    pool=LOOKUP[l];dbi=db()
    row=dbi.execute("SELECT remaining,cycle FROM tg_million_decks WHERE chat_id=? AND level=?",(cid,l)).fetchone()
    previous=dbi.execute("SELECT seen FROM tg_million_deck_recent WHERE chat_id=? AND level=?",(cid,l)).fetchone()
    def valid_keys(raw):
        try:return [k for k in dict.fromkeys(json.loads(raw)) if k in pool]
        except (ValueError,TypeError):return []
    remaining=valid_keys(row[0]) if row else []
    recent=valid_keys(previous[0]) if previous else []
    cycle=row[1] if row else 0
    if not remaining:remaining=list(pool);cycle+=1
    eligible=[k for k in remaining if k not in recent] or remaining
    varied=[k for k in eligible if TOPICS.get(pool[k].prompt,"culture") not in avoid_topics]
    by_topic={}
    for candidate in varied or eligible:
        topic=TOPICS.get(pool[candidate].prompt,"culture")
        by_topic.setdefault(topic,[]).append(candidate)
    key=random.choice(random.choice(list(by_topic.values())))
    remaining.remove(key)
    dbi.execute("INSERT INTO tg_million_decks VALUES(?,?,?,?) ON CONFLICT(chat_id,level) DO UPDATE SET remaining=excluded.remaining,cycle=excluded.cycle",(cid,l,json.dumps(remaining),cycle))
    dbi.execute("INSERT INTO tg_million_deck_recent VALUES(?,?,?) ON CONFLICT(chat_id,level) DO UPDATE SET seen=excluded.seen",(cid,l,json.dumps([k for k in recent if k!=key][-2:]+[key])))
    dbi.commit()
    return key,pool[key]
def font(size,bold=False):
    try:return ImageFont.truetype("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf",size)
    except OSError:return ImageFont.load_default(size=size)
def art(mode,round_=0):
    """Fresh original angular stage graphics. No programme branding or currency reproductions."""
    key=(mode,round_)
    if key in ART:
        buf=io.BytesIO(ART[key]);buf.name="million.jpg";return buf
    w,h=1080,630;lvl=min(4,(max(1,round_)-1)//5);accent=COLORS[lvl]
    im=Image.new("RGB",(w,h),"#102540");d=ImageDraw.Draw(im)
    for y in range(h):
        f=y/h;d.line((0,y,w,y),fill=(int(7+16*f),int(17+32*f),int(38+46*f)))
    # Architectural stage, original asymmetric art-deco panels and central podium.
    d.polygon([(0,0),(177,0),(310,440),(0,590)],fill="#142d50")
    d.polygon([(w,0),(910,0),(790,438),(w,590)],fill="#183252")
    for x,y in [(25,55),(50,92),(75,129)]:
        d.line((x,y,x+142,y+370),fill="#426485",width=2)
        d.line((w-x,y,w-x-142,y+370),fill="#426485",width=2)
    d.rounded_rectangle((39,33,w-39,h-33),radius=25,outline="#d4af6b",width=3)
    d.line((100,130,980,130),fill="#637ea0",width=2)
    # Render Arabic when a shaping-capable font is installed; captions always remain Arabic.
    try:
        arfont=ImageFont.truetype("DejaVuSans-Bold.ttf",43)
        arabic=features.check("raqm")
    except OSError:arabic=False
    if arabic:d.text((540,83),"مسابقة المليون",font=arfont,anchor="mm",direction="rtl",fill="#efd19a")
    else:d.text((540,83),"MILLION CHALLENGE",font=font(41,True),anchor="mm",fill="#efd19a")
    title="GRAND PRIZE" if mode=="winner" else "CHALLENGE COMPLETE" if mode=="loss" else "VIRTUAL PRIZE"
    amount=1000000 if mode in ("winner","lobby") else PRIZES[lvl] if mode=="question" else 0
    if mode=="winner":
        # Original golden crown and coin-like award medallions, not banknotes.
        d.polygon([(438,205),(465,127),(515,180),(540,108),(565,180),(615,127),(642,205)],fill="#f2c96c",outline="#fff0b9")
        d.rounded_rectangle((442,199,638,222),radius=7,fill="#bd8b35",outline="#ffe7a8",width=3)
        rng=random.Random(7)
        for _ in range(65):
            x=rng.randint(65,1015);y=rng.randint(148,545)
            if 325<x<755 and 140<y<470:continue
            d.line((x,y,x+7,y+13),fill=rng.choice(("#f2ca6e","#8fc7ee","#cf98ed")),width=4)
    else:
        d.rounded_rectangle((245,155,835,240),radius=19,fill="#0b1a32",outline=accent,width=3)
        d.text((540,198),f"STAGE {lvl+1}  /  5" if mode=="question" else ("25 QUESTIONS" if mode=="lobby" else "ROUND RESULT"),font=font(36,True),anchor="mm",fill=accent)
    d.text((540,285),title,font=font(27,True),anchor="mm",fill="#d9e6f3")
    d.text((540,355),money(amount) if amount else "0",font=font(83,True),anchor="mm",fill="#f8d88e")
    d.text((540,421),"VIRTUAL SAR  •  NO CASH VALUE",font=font(21),anchor="mm",fill="#c8d8e8")
    # Decorative prize tokens instead of real currency imagery.
    for x in (180,900):
        for j in range(4):
            yy=450-j*11;d.ellipse((x-47,yy,x+47,yy+28),fill="#cda24a",outline="#ffdf8b",width=2)
    for i,v in enumerate(PRIZES):
        x=122+i*170;fill=COLORS[i] if (mode=="winner" or mode=="question" and i<=lvl) else "#354e70"
        d.rounded_rectangle((x,500,x+156,532),radius=8,fill=fill)
        d.text((x+78,516),f"{i+1}",font=font(20,True),anchor="mm",fill="#10223a" if fill!="#354e70" else "#d2e1f0")
        d.text((x+78,551),money(v),font=font(19,True),anchor="mm",fill="#edf2f9")
    if mode=="question":d.text((540,576),f"QUESTION {round_:02d} / 25     •     {QUESTION_SECONDS} SECONDS",font=font(20,True),anchor="mm",fill=accent)
    else:d.text((540,576),"PLAY FAIR  •  ONE ANSWER",font=font(20),anchor="mm",fill="#b7cadb")
    buf=io.BytesIO();im.save(buf,"JPEG",quality=88);data=buf.getvalue();ART[key]=data;buf.seek(0);buf.name="million.jpg";return buf
def running(s):return SESSIONS.get(s["cid"]) is s and A.enabled(s["cid"])
def cancel_timer(s):
    task=TIMERS.pop(s["cid"],None)
    if task and task is not asyncio.current_task() and not task.done():task.cancel()
def arm(s,sec,func):
    cancel_timer(s);stamp=s["stamp"]
    async def timer():
        try:
            await asyncio.sleep(sec)
            if running(s) and s["stamp"]==stamp:await func(s)
            elif SESSIONS.get(s["cid"]) is s and not A.enabled(s["cid"]):drop(s["cid"])
        except asyncio.CancelledError:pass
        except Exception:
            log.exception("Million timer failed")
            if SESSIONS.get(s["cid"]) is s:drop(s["cid"])
    TIMERS[s["cid"]]=asyncio.create_task(timer())
def drop(cid,status="cancelled"):
    s=SESSIONS.pop(cid,None)
    if not s:return
    cancel_timer(s)
    cancel_computer(s)
    s.pop("reading_audio",None);s.pop("read_start",None)
    s.pop("stake_tracks",None);s.pop("stake_start",None)
    s.pop("read_duration",None);s.pop("read_for",None)
    live.close(s,s.get("reason","أُلغيت المسابقة."))
    db().execute("UPDATE tg_million_players SET status='cancelled',provisional=0 WHERE chat_id=? AND session=? AND status='active'",(cid,s["id"]))
    db().execute("UPDATE tg_million_games SET status=?,ended_at=? WHERE chat_id=? AND session=? AND status IN ('lobby','playing')",(status,now(),cid,s["id"]));db().commit()
def nav():return kb([[btn("🏆 مليونيرات القروب","ax:milboard:all"),btn("📋 آخر مسابقة","ax:milboard:last")],[btn("⭐ رصيدي","ax:milboard:mine"),btn("⬅️ الألعاب","gm:menu")]])
async def send_card(s,mode,txt,markup=None,round_=0):
    try:
        sent=await s["bot"].send_photo(chat_id=s["cid"],photo=art(mode,round_),caption=txt[:1024],reply_markup=markup)
        s["visual"]=True
    except Exception:
        sent=await s["bot"].send_message(chat_id=s["cid"],text=txt,reply_markup=markup)
        s["visual"]=False
    return sent
async def edit_card(s,txt,markup=None):
    if not s.get("mid"):return
    try:
        if s["visual"]:await s["bot"].edit_message_caption(chat_id=s["cid"],message_id=s["mid"],caption=txt[:1024],reply_markup=markup)
        else:await s["bot"].edit_message_text(chat_id=s["cid"],message_id=s["mid"],text=txt,reply_markup=markup)
    except Exception:log.debug("Million old card not editable")
async def start(up,ctx):
    chat,u=up.effective_chat,up.effective_user
    if not await A.valid(ctx.bot,chat,u):return await A.say(up,"الألعاب غير متاحة حاليًا.")
    cid=chat.id
    if cid in SESSIONS:return await A.say(up,"المسابقة جارية. افتح رابط الدعوة في القروب للدخول.")
    if cid in A.group.SESSIONS:return await A.say(up,"توجد مسابقة جماعية جارية. انتظر نهايتها.")
    s={"cid":cid,"chat":chat,"bot":ctx.bot,"id":token(),"stamp":token(),"starter":u.id,"mode":"duel" if cid<0 else None,"phase":"lobby","round":0,"players":{},"mid":0,"visual":False}
    SESSIONS[cid]=s
    db().execute("INSERT INTO tg_million_games(chat_id,session,started_at,status,starter) VALUES(?,?,?,'lobby',?)",(cid,s["id"],now(),u.id));db().commit()
    try:
        if cid<0:add_player(s,u)
        if up.callback_query:
            try:await up.callback_query.answer()
            except BadRequest:pass
        # Only the invitation and result are public; consent and play are in the app.
        sent=await send_card(s,"lobby",f"💰 مسابقة المليون · {waiting.WAITING_TITLE}\nمواجهة بين لاعبين | ٢٥ سؤالًا. وافق خلال دقيقتين؛ تبدأ عند انضمام اللاعبين. الجوائز افتراضية فقط.",live.invitation(s,"million"));s["mid"]=sent.message_id
        delay=waiting.duration(s,60);s["deadline"]=time.monotonic()+delay
        arm(s,delay,begin)
    except Exception:drop(cid);raise
def private_room(chat,bot,user):
    cid=chat.id
    if type(cid) is not int or cid!=user.id or cid<=0 or chat.type!="private":
        raise ValueError("invalid private game scope")
    s=dict(cid=cid,chat=chat,bot=bot,id=token(),stamp=token(),starter=user.id,
           mode=None,phase="lobby",round=0,players={},mid=0,visual=False)
    SESSIONS[cid]=s
    try:
        db().execute("INSERT INTO tg_million_games(chat_id,session,started_at,status,starter) VALUES(?,?,?,'lobby',?)",
                     (cid,s["id"],now(),user.id));db().commit()
        live.invitation(s,"million")
        s["deadline"]=time.monotonic()+60
        arm(s,60,begin)
    except BaseException:
        if SESSIONS.get(cid) is s:drop(cid)
        raise
    return s

async def begin(s):
    million_result_voice.warm()
    if not running(s) or s["phase"]!="lobby":return
    s["phase"]="starting";cancel_timer(s)
    if len(s["players"])!=DUEL_SEATS:return await finish(s,"المواجهة تحتاج إلى لاعبين اثنين.",cancelled=True)
    db().execute("UPDATE tg_million_games SET status='playing' WHERE chat_id=? AND session=?",(s["cid"],s["id"]));db().commit()

    s["round"]=1;await show(s)
def active_players(s):return {uid:p for uid,p in s["players"].items() if p["status"]=="active"}
async def show(s):
    if not running(s):return
    if not active_players(s):return await finish(s,"لم يتبق أي متسابق مؤهل.")
    r=s["round"];level=min(4,(r-1)//5)
    recent=s.get("recent_topics",[])
    key,item=draw(s["cid"],level,recent)
    s["recent_topics"]=(recent+[TOPICS.get(item.prompt,"culture")])[-2:]
    opts=[item.answer,*item.wrong];random.shuffle(opts)
    s.update(phase="publishing",stamp=token(),item=item,options=opts,correct=opts.index(item.answer),answers={},audience={},first=None)
    db().execute("UPDATE tg_million_games SET round=? WHERE chat_id=? AND session=?",(r,s["cid"],s["id"]));db().commit()
    stamp=s["stamp"]
    s["deadline"]=time.monotonic()+2.5
    try:
        clip=await asyncio.wait_for(asyncio.to_thread(arena_quiz_voice.load,key),timeout=2.4)
    except (TimeoutError,ValueError):
        clip=None
    if not running(s) or stamp!=s["stamp"] or s["phase"]!="publishing":
        return
    current=active_players(s)
    for p in current.values():p["delta"]=0
    s["question_values"]={uid:wallet.next_gain(p) for uid,p in current.items()}
    if clip:
        s["reading_audio"], duration=clip
        s["read_duration"]=duration;s["read_for"]={}
        bank=arena_quiz_voice.stake_recordings()
        values={amount:bank[amount] for amount in set(s["question_values"].values()) if amount in bank}
        lead=max((v[1]+.22 for v in values.values()),default=0)
        s["stake_tracks"]=values
        s["stake_start"]=time.monotonic()+READ_LEAD
        s["read_start"]=s["stake_start"]+lead
        s["phase"]="reading";s["deadline"]=s["read_start"]+duration+.25
        arm(s,READ_LEAD+lead+duration+.25,open_question)
    else:
        await open_question(s)


async def open_question(s):
    if not running(s) or s["phase"] not in ("publishing","reading"):
        return
    s.pop("reading_audio",None);s.pop("read_start",None)
    s.pop("stake_tracks",None);s.pop("stake_start",None)
    s.pop("read_duration",None);s.pop("read_for",None)
    human_seats={uid for uid in active_players(s) if uid!=COMPUTER_ID}
    if len(human_seats)==DUEL_SEATS:
        s["phase"]="preview"
        s["question_expected"]=human_seats;s["question_ack"]=set()
        s["deadline"]=time.monotonic()+READY_GRACE;arm(s,READY_GRACE,activate_question)
        return
    await activate_question(s)


async def activate_question(s):
    if not running(s) or s["phase"] not in ("publishing","reading","preview"):
        return
    s.pop("question_expected",None);s.pop("question_ack",None)
    s["phase"]="open";s["deadline"]=time.monotonic()+QUESTION_SECONDS;arm(s,QUESTION_SECONDS,resolve)
    if COMPUTER_ID in active_players(s):
        s["computer_task"]=asyncio.create_task(computer_turn(s,s["stamp"]))


def cancel_computer(s):
    task=s.pop("computer_task",None)
    if task and task is not asyncio.current_task() and not task.done():task.cancel()


async def computer_turn(s,stamp):
    try:
        await asyncio.sleep(random.uniform(3.2,11.5))
        if not running(s) or s["stamp"]!=stamp or s["phase"]!="open" or not live.seconds(s):
            return
        probability=.69-.055*min(4,(s["round"]-1)//5)
        index=s["correct"] if random.random()<probability else random.choice([i for i in range(4) if i!=s["correct"]])
        await submit_answer(s,COMPUTER_ID,index)
    except asyncio.CancelledError:
        return


async def submit_answer(s,uid,index):
    if s["phase"]!="open" or uid not in active_players(s) or uid in s["answers"]:
        return False
    s["answers"][uid]=index
    if index==s["correct"]:
        s["first"]=uid
        await resolve(s)
    elif all(v in s["answers"] for v in active_players(s)):
        await resolve(s)
    return True

def persist(s,uid,p):
    if uid==COMPUTER_ID:return
    db().execute("""UPDATE tg_million_players SET status=?,solved=?,speedwins=?,points=?,provisional=?,earned=?
                    WHERE chat_id=? AND session=? AND user_id=?""",
                 (p["status"],p["solved"],p["speedwins"],p["points"],p["provisional"],p["earned"],s["cid"],s["id"],uid))


def add_player(s,user):
    if user.id in s["players"] or len(s["players"])>=DUEL_SEATS:return False
    p=wallet.new(A.uidname(user))
    db().execute("""INSERT INTO tg_million_players(chat_id,session,user_id,name,consent_at,status,provisional)
                    VALUES(?,?,?,?,?,'active',?)""",
                 (s["cid"],s["id"],user.id,p["name"],now(),p["provisional"]))
    db().commit();s["players"][user.id]=p;refresh_board(s["cid"])
    return True


async def resolve(s):
    if not running(s) or s["phase"]!="open":return
    s["phase"]="resolving";cancel_timer(s);cancel_computer(s);r=s["round"];first=s["first"]
    s["answer_results"]={}
    for uid,p in active_players(s).items():
        if first is not None and uid!=first and uid not in s["answers"]:
            p["delta"]=0
            continue
        correct=uid==first
        wallet.apply_answer(p,correct)
        s["answer_results"][uid]=(correct,p["delta"])
        if correct:
            pts=5 if uid==first else 1;p["points"]+=pts
            if uid==first:p["speedwins"]+=1
            if uid==COMPUTER_ID and p["decision"]:wallet.decide(p,False)
        persist(s,uid,p)
    db().commit();refresh_board(s["cid"])
    s["reveal"]={"answer":s["correct"],"first":s["players"].get(first,{}).get("name","")}
    if r==wallet.MAX_ROUNDS:return await finish(s,"انتهت الأسئلة الخمسة والعشرون.")
    if len(active_players(s))<DUEL_SEATS:return await finish(s,"انتهت المواجهة.")
    if any(p["decision"] for p in active_players(s).values()):
        s["phase"]="decision";s["deadline"]=time.monotonic()+20;arm(s,20,decision_timeout)
    else:
        schedule_next(s)


def schedule_next(s):
    s["phase"]="between";s["deadline"]=time.monotonic()+REVEAL_SECONDS;arm(s,REVEAL_SECONDS,advance)


async def after_decisions(s):
    if len(active_players(s))<DUEL_SEATS:
        await finish(s,"حُفظت الأرصدة وانتهت المواجهة.")
    else:
        schedule_next(s)


async def decision_timeout(s):
    if not running(s) or s["phase"]!="decision":return
    for uid,p in active_players(s).items():
        if wallet.decide(p,True):persist(s,uid,p)
    db().commit()
    await after_decisions(s)


async def advance(s):
    if not running(s) or s["phase"]!="between":return
    s["round"]+=1
    s.pop("reveal",None)
    s.pop("answer_results",None)
    await show(s)


def rank_events(s,winner,resigned):
    recorded=[]
    for uid,points,won in ((winner,WIN_POINTS,True),(resigned,RESIGN_POINTS,False)):
        if uid is None or uid==COMPUTER_ID or uid not in s["players"]:continue
        name=s["players"][uid]["name"]
        before=A.extra.total(s["cid"],uid)
        event="win" if won else "resign"
        cur=db().execute("INSERT OR IGNORE INTO tg_arcade_v2_score_events(chat_id,event_id,user_id,display_name,game,points,won,play_date) VALUES(?,?,?,?,?,?,?,?)",
            (s["cid"],f"million:{s['id']}:final:{event}",uid,name,"million",points,int(won),CORE["game_day"]().isoformat()))
        if cur.rowcount:recorded.append((uid,name,before,points))
    return recorded


async def finish(s,why,cancelled=False,resigned=None):
    if SESSIONS.get(s["cid"]) is not s:return
    s["reason"]=why
    if not cancelled:
        rows=list(s["players"].items())
        balances={uid:(p["earned"] if p["status"]!="active" else p["provisional"]) for uid,p in rows}
        highest=max(balances.values(),default=0)
        leaders=[uid for uid,value in balances.items() if value==highest]
        s["duelWinner"]=next((uid for uid,_ in rows if uid!=resigned),None) if resigned is not None else leaders[0] if len(leaders)==1 else None
        s["duelTie"]=resigned is None and len(leaders)>1
        for uid,p in rows:
            if uid==resigned:
                wallet.settle(p,"resigned")
            elif uid==s["duelWinner"] and p["status"]!="winner":
                if p["status"]=="active":wallet.settle(p,"duel_winner")
                else:p["status"]="duel_winner"
            elif p["status"]=="active":
                wallet.settle(p,"duel_tie" if s["duelTie"] else "completed")
            persist(s,uid,p)
        earned=rank_events(s,s["duelWinner"],resigned) if s["cid"]<0 and len(rows)==DUEL_SEATS else []
        s["rankChanges"]={uid:points for uid,_,_,points in earned}
        db().commit()
        for uid,name,before,points in earned:A.extra.score_changed(s["cid"],uid,name,before,before+points)
        if s["duelWinner"] is not None:
            s["reason"]=why+" الفائز: "+s["players"][s["duelWinner"]]["name"]+"."
        elif s["duelTie"]:
            s["reason"]=why+" تعادل اللاعبان في الرصيد."
    s["replay_until"]=time.monotonic()+180
    drop(s["cid"],"cancelled" if cancelled else "finished")
    s["phase"]="finished";refresh_board(s["cid"])
    results=sorted(s["players"].values(),key=lambda p:p["earned"],reverse=True)
    text="🏁 انتهت مسابقة المليون\n"+s["reason"]
    if results and not cancelled:
        text+="\n"+"\n".join(("👑 " if p["status"] in ("winner","duel_winner") else "💰 ")+p["name"]+
                                    " · "+money(p["earned"])+" ريال افتراضي" for p in results[:8])
    text+="\nالجوائز افتراضية فقط."
    await edit_card(s,text[:1000],nav())


async def replay(old,user):
    uid=user.id
    if uid not in old["players"] or "ended" not in old or old.get("replay_until",0)<=time.monotonic() or not A.enabled(old["cid"]):
        return view(old,uid,"الإعادة متاحة للاعبي المسابقة بعد انتهائها.")
    cid=old["cid"];cur=SESSIONS.get(cid)
    if cur:
        if cur.get("replay_from")!=old["id"]:
            return view(old,uid,"توجد مسابقة أخرى جارية في القروب.")
        if uid not in cur["players"]:
            if cur["phase"]!="lobby":
                return view(old,uid,"بدأت مواجهة الإعادة.")
            if add_player(cur,user) and len(cur["players"])==DUEL_SEATS:
                await begin(cur)
        return {"go":cur["id"],"state":view(cur,uid)}
    if cid in A.group.SESSIONS:
        return view(old,uid,"توجد مسابقة جماعية جارية في القروب.")
    cur=dict(cid=cid,chat=old["chat"],bot=old["bot"],id=token(),stamp=token(),starter=uid,
             phase="lobby",round=0,players={},mid=0,visual=False,mode="duel" if COMPUTER_ID not in old["players"] else None,replay_from=old["id"] if COMPUTER_ID not in old["players"] else None)
    SESSIONS[cid]=cur
    try:
        db().execute("INSERT INTO tg_million_games(chat_id,session,started_at,status,starter) VALUES(?,?,?,'lobby',?)",(cid,cur["id"],now(),uid))
        add_player(cur,user)
        live.invitation(cur,"million")
        delay=waiting.duration(cur,60);cur["deadline"]=time.monotonic()+delay
        arm(cur,delay,begin)
        return {"go":cur["id"],"state":view(cur,uid)}
    except BaseException:
        if SESSIONS.get(cid) is cur:drop(cid)
        raise

def scoreboard(cid,mode="all",uid=None):
    if mode=="mine":
        row=db().execute("""SELECT COALESCE(SUM(earned),0),COALESCE(SUM(solved),0),COALESCE(SUM(points),0),COALESCE(SUM(CASE WHEN status='winner' THEN 1 ELSE 0 END),0),COALESCE(SUM(provisional),0) FROM tg_million_players WHERE chat_id=? AND user_id=?""",(cid,uid)).fetchone()
        return f"💰 رصيدك: {money(row[0])} ريال افتراضي\nالمؤقت: {money(row[4])}\nإجابات صحيحة: {row[1]} | نقاط: {row[2]}\nمرات المليون: {row[3]}"+("\n👑 مليونير الألعاب" if row[3] else "")
    if mode=="last":
        game=db().execute("SELECT session,status,round FROM tg_million_games WHERE chat_id=? ORDER BY rowid DESC LIMIT 1",(cid,)).fetchone()
        if not game:return "📋 لم تبدأ مسابقة بعد."
        rows=db().execute("SELECT name,solved,speedwins,points,status,provisional,earned FROM tg_million_players WHERE chat_id=? AND session=? ORDER BY earned DESC,solved DESC,speedwins DESC,user_id LIMIT 10",(cid,game[0])).fetchall()
        labels={"active":"مؤهل","eliminated":"خارج المسابقة","winner":"مليونير","duel_winner":"فاز بالمواجهة","duel_tie":"تعادل","resigned":"انسحب","cancelled":"ألغيت المشاركة","completed":"أنهى المسابقة","cashed":"حفظ رصيده"}
        return "📋 آخر مسابقة — أفضل 10\n"+"\n".join(f"{i}. {r[0]} — {r[1]}/25 | {r[3]} نقطة\n{labels.get(r[4],r[4])} — {money(r[5]+r[6])} ر.س افتراضي" for i,r in enumerate(rows,1)) if rows else "لم يشارك أحد."
    rows=db().execute("""SELECT user_id,(SELECT name FROM tg_million_players p2 WHERE p2.chat_id=p.chat_id AND p2.user_id=p.user_id ORDER BY rowid DESC LIMIT 1),SUM(earned),SUM(solved),SUM(points),SUM(CASE WHEN status='winner' THEN 1 ELSE 0 END),SUM(speedwins) FROM tg_million_players p WHERE chat_id=? GROUP BY user_id ORDER BY SUM(earned) DESC,SUM(solved) DESC,SUM(speedwins) DESC,user_id LIMIT 10""",(cid,)).fetchall()
    return "🏆 مليونيرات القروب — أفضل 10\nالأرصدة الافتراضية المحفوظة والإنجازات\n\n"+("\n".join(f"{i}. {r[1]} {'👑 مليونير الألعاب' if r[5] else ''}\n{money(r[2])} ر.س | {r[3]} صحيحة | {r[4]} نقطة | {r[5]} مليون" for i,r in enumerate(rows,1)) or "لا توجد نتائج بعد.")
async def board(up,ctx,parts):
    q=up.callback_query;chat=up.effective_chat;u=up.effective_user
    if not await A.valid(ctx.bot,chat,u):return await q.answer("الألعاب غير متاحة.",show_alert=True)
    mode=parts[2] if len(parts)==3 else "all"
    if mode not in ("all","last","mine"):return await q.answer("زر غير صالح.")
    if mode=="mine":return await q.answer(scoreboard(chat.id,mode,u.id)[:190],show_alert=True)
    await q.answer();text=scoreboard(chat.id,mode)
    mid=q.message.message_id
    # A button on a photo cannot edit its text; send a text leaderboard instead.
    try:await q.edit_message_text(text,reply_markup=nav())
    except BadRequest as exc:
        if "not modified" not in str(exc).lower():
            sent=await ctx.bot.send_message(chat_id=chat.id,text=text,reply_markup=nav());mid=sent.message_id
    BOARDS[chat.id]=(mid,ctx.bot,mode)
def forget_board(cid,mid):
    if BOARDS.get(cid,(None,None,None))[0]==mid:BOARDS.pop(cid,None)
def refresh_board(cid):
    if cid not in BOARDS or cid in REFRESH:return
    async def refresh():
        try:
            await asyncio.sleep(1.5)
            if cid not in BOARDS or not A.enabled(cid):return
            mid,bot,mode=BOARDS[cid]
            try:await bot.edit_message_text(chat_id=cid,message_id=mid,text=scoreboard(cid,mode),reply_markup=nav())
            except BadRequest as exc:
                if "not modified" not in str(exc).lower():forget_board(cid,mid)
            except Exception:forget_board(cid,mid)
        finally:REFRESH.pop(cid,None)
    try:REFRESH[cid]=asyncio.get_running_loop().create_task(refresh())
    except RuntimeError:pass

def view(s,uid,note=""):
    p=s["players"].get(uid)
    phase="finished" if "ended" in s else s["phase"]
    status=p["status"] if p else "audience"
    data=dict(kind="million",phase=phase,left=live.seconds(s),stamp=s["stamp"],
              host=uid==s["starter"],status=status,count=len(s["players"]),active=len(active_players(s)),
              stage=s["round"],solved=p["solved"] if p else 0,points=p["points"] if p else 0,
              prize=(p["earned"] or p["provisional"]) if p else 0,
              delta=p.get("delta",0) if p else 0, cashout=bool(p and p.get("decision")) and phase=="decision",
              rounds=wallet.MAX_ROUNDS, note=note)
    if phase in ("reading","preview","open") and uid in s.get("question_values",{}):
        data["questionValue"]=s["question_values"][uid]
    data["seats"]=DUEL_SEATS
    data["mode"]=s.get("mode")
    data["canChooseComputer"]=(phase=="lobby" and uid==s["starter"] and bool(p) and len(s["players"])==1 and not s.get("replay_from"))
    if p or uid==s["starter"]:data["controlStamp"]=s["id"]
    if phase=="preview":
        data["needsReady"]=uid in s.get("question_expected",()) and uid not in s.get("question_ack",())
    if p:
        data["player"]=True
        rival=next((q for other,q in s["players"].items() if other!=uid),None)
        if rival and phase not in ("lobby","finished"):
            data["rival"]={"name":rival["name"],"balance":rival["earned"] if rival["status"]!="active" else rival["provisional"],"delta":rival.get("delta",0)}
        if chat_open(s,uid):
            data["chat"]=[{"mine":sender==uid,"text":msg} for sender,msg in s.get("messages",())]
            data["chatStamp"]=s["id"]
    if phase=="lobby":
        data["rules"]=RULES
        data["replayLobby"]=bool(s.get("replay_from"))
    if phase=="finished":
        data["result"]=s["ended"]
        data["left"]=0
        data["hasWinner"]=any(player["status"] in ("winner","duel_winner") for player in s["players"].values())
        data["duelTie"]=bool(s.get("duelTie"))
        data["duelWon"]=s.get("duelWinner")==uid
        data["rankDelta"]=s.get("rankChanges",{}).get(uid,0)
        if "duelWinner" in s:
            data["results"]=[{"name":q["name"],"balance":q["earned"],"delta":q.get("delta",0),"won":other==s["duelWinner"],"rankDelta":s.get("rankChanges",{}).get(other,0)}
                             for other,q in sorted(s["players"].items(),key=lambda row:row[1]["earned"],reverse=True)]
        data["canReplay"]=bool(p and s.get("replay_until",0)>time.monotonic())
    if phase in ("preview","open","between","decision") or s.get("reveal"):
        level=min(4,(s["round"]-1)//5)
        data.update(prompt=s["item"].prompt,options=list(s["options"]),title=STAGES[level],
                    goal=PRIZES[level],choice=s["answers"].get(uid) if p else s["audience"].get(uid))
        if p:
            data.update(half=p["half"],audience=p["audience"])
            if p.get("help_stamp")==s["stamp"]:
                data.update(keep=p.get("keep"),votes=p.get("votes"))
        if "reveal" in s:
            data["reveal"]=s["reveal"].copy()
            if p:data["roundHasCorrect"]=s.get("first") is not None
            if uid in s.get("answer_results",{}):
                data["answerOutcome"]="correct" if s["answer_results"][uid][0] else "wrong"
            elif p and s["reveal"]["first"] and uid not in s["answers"]:
                data["duelSkipped"]=True
    return data


def remove_lobby_player(s,uid):
    db().execute("DELETE FROM tg_million_players WHERE chat_id=? AND session=? AND user_id=?",(s["cid"],s["id"],uid))
    db().commit();s["players"].pop(uid,None);refresh_board(s["cid"])


def chat_open(s,uid):
    return ("ended" not in s and uid in s["players"] and COMPUTER_ID not in s["players"] and len(s["players"])==DUEL_SEATS
            and s["phase"] not in ("lobby","starting","finished"))


def chat(s,uid,stamp,text):
    if stamp!=s["id"] or not running(s) or not chat_open(s,uid):
        raise live.Denied("المحادثة خاصة باللاعبين أثناء المواجهة.")
    live.store_chat(s,uid,text)
    return view(s,uid)


async def play(s,user,act,stamp):
    uid=user.id
    if act=="million_replay":return await replay(s,user)
    if act=="quiz_prompt_audio":
        if (running(s) and stamp==s["stamp"] and s["phase"]=="reading"
                and s.get("reading_audio") and s["deadline"]>time.monotonic()):
            current=time.monotonic()
            start=s["read_start"]
            assigned=s.setdefault("read_for",{})
            if uid in active_players(s):
                if uid not in assigned:
                    # A slow second device gets an intact question rather than a clipped start.
                    if start-.12<current<start+3.8:
                        start=current+.40
                        extended=start+s.get("read_duration",0)+.25
                        if extended>s["deadline"]:
                            s["deadline"]=extended;arm(s,extended-current,open_question)
                    assigned[uid]=start
                start=assigned[uid]
            data={"audio":s["reading_audio"],"startsIn":start-current}
            stake=s.get("stake_tracks",{}).get(s.get("question_values",{}).get(uid))
            if stake and current<s["stake_start"]+.20:
                data.update(stakeAudio=stake[0],stakeStartsIn=s["stake_start"]-current)
            return data
        return {"audio":None}
    if act=="quiz_result_audio":
        if uid not in s["players"] or stamp!=s["stamp"] or s.get("phase") not in ("between","decision","finished"):
            return {"audio":None}
        player=uid
        results=s.get("answer_results",{})
        result=results.get(uid)
        if not result and s.get("first") in results:
            player=s["first"];result=results[player]
        if not result:return {"audio":None}
        speech=million_result_voice.phrase(s["players"][player]["name"],*result)
        audio=await asyncio.to_thread(million_result_voice.audio,speech)
        return {"audio":audio,"speech":speech if not audio else ""}
    if act=="state" or "ended" in s:return view(s,uid)
    if not running(s):return view(s,uid,"انتهت المواجهة.")
    p=s["players"].get(uid)
    if act in ("stop","resign") and stamp in (s["stamp"],s["id"]):
        if act=="stop" and uid==s["starter"]:
            await finish(s,"أوقف منشئ المباراة المسابقة للجميع.",cancelled=True)
        elif act=="resign" and p and p["status"]=="active" and s["phase"] not in ("lobby","starting","finished") and len(s["players"])==DUEL_SEATS:
            await finish(s,f"انسحب {p['name']}. انتهت المباراة للطرفين.",resigned=uid)
        return view(s,uid)
    if s["stamp"]!=stamp:return view(s,uid,"تغيّرت المرحلة.")
    if act=="quiz_ready" and s["phase"]=="preview":
        expected=s["question_expected"]
        if uid in expected:
            ack=s["question_ack"]
            complete=ack==expected
            ack.add(uid)
            if not complete and ack==expected:
                # Time to poll the shared ready state before the full 30 seconds.
                s["deadline"]=time.monotonic()+.8;arm(s,.8,activate_question)
        return view(s,uid)
    if not live.seconds(s):return view(s,uid,"انتهى الوقت.")
    if s["phase"]=="lobby":
        if act=="join" and not p:
            if uid!=s["starter"] and (s.get("mode")!="duel" or s["starter"] not in s["players"]):
                return view(s,uid,"بانتظار منشئ المباراة لاختيار اللعب ضد لاعب.")
            if not add_player(s,user):
                return view(s,uid,"المقعدان ممتلئان؛ يمكنك المتابعة كمشاهد.")
            if len(s["players"])==DUEL_SEATS:
                await begin(s)
        elif act=="computer" and uid==s["starter"] and p and len(s["players"])==1 and not s.get("replay_from"):
            s["mode"]="computer"
            s["players"][COMPUTER_ID]=wallet.new("الكمبيوتر")
            await begin(s)
        elif act=="human" and uid==s["starter"] and p:
            s["mode"]="duel"
            return view(s,uid,"بانتظار لاعب من القروب. تبدأ المباراة عند انضمامه.")
        elif act=="decline" and p:
            remove_lobby_player(s,uid)
        elif act=="begin" and uid==s["starter"] and len(s["players"])==DUEL_SEATS:
            await begin(s)
        return view(s,uid)
    if s["phase"]=="decision" and act in ("cashout","keep_playing"):
        if p and wallet.decide(p,act=="cashout"):
            persist(s,uid,p);db().commit()
            if not any(q["decision"] for q in active_players(s).values()):
                await after_decisions(s)
        return view(s,uid)
    if s["phase"]!="open":return view(s,uid)
    if p and (p["status"]!="active" or uid in s["answers"]):return view(s,uid)
    if act in ("half","audience") and p and not p[act]:
        if p.get("help_stamp")!=stamp:
            p.update(keep=None,votes=None,help_stamp=stamp)
        if act=="half":
            p["keep"]=sorted([s["correct"],random.choice([i for i in range(4) if i!=s["correct"]])])
        else:
            votes=list(s["audience"].values())
            if not votes:return view(s,uid,"لا توجد أصوات بعد، لم تُستهلك المساعدة.")
            p["votes"]=[round(100*votes.count(i)/len(votes)) for i in range(4)]
        p[act]=True
    elif act in ("0","1","2","3"):
        i=int(act)
        if not p:
            s["audience"].setdefault(uid,i)
        elif p.get("help_stamp")==stamp and p.get("keep") and i not in p["keep"]:
            return view(s,uid,"اختر أحد الخيارين المتبقيين.")
        else:
            await submit_answer(s,uid,i)
            if i!=s["correct"] and s["phase"]=="open":
                return view(s,uid,"إجابة غير صحيحة. تبقى الفرصة للمنافس.")
    return view(s,uid)
