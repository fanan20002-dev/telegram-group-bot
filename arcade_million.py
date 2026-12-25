"""Original group Million Challenge; virtual prizes, verified consent, durable records."""
import asyncio, io, json, logging, math, random, time, uuid
from PIL import Image, ImageDraw, ImageFont, features
from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.error import BadRequest
from arcade_million_bank import LOOKUP
log=logging.getLogger("groupbot.million")
CORE=None; A=None
SESSIONS={};TIMERS={};ART={};BOARDS={};REFRESH={}
PRIZES=(50000,150000,350000,650000,1000000)
STAGES=("البداية","التحدي","الاحتراف","النخبة","المليون")
COLORS=("#40bba5","#62a6ff","#bd94ff","#eca95a","#efc76a")
RULES="""💰 مسابقة المليون
━━━━━━━━━━━━━━━━━━
15 سؤالًا في 5 مراحل؛ 15 ثانية فقط لكل سؤال.
3 إجابات صحيحة: 50,000 ر.س افتراضي
6: 150,000 | 9: 350,000 | 12: 650,000 | 15: 1,000,000.
لكل سؤال اختيار واحد نهائي. أول إجابة صحيحة تفوز بنقاط السرعة، وكل من أجاب صحيحًا يتأهل للمرحلة التالية. الخطأ أو انتهاء مهلة الإجابة = إقصاء وفقدان الرصيد المؤقت لهذه المسابقة فقط.
وسائل المساعدة مرة واحدة لكل متسابق: استبعاد خيارين، واستطلاع الجمهور عند توفر أصوات. لا تمديد للوقت.

⚖️ قسم النزاهة:
أقسم بالله العظيم أن أشارك بنزاهة وأمانة، وألا أغش أو أبحث عن الإجابات أو أستعين بوسيلة خارجية (باستثناء وسائل المساعدة الرسمية)، وأوافق على الشروط.
اضغط «أوافق» للانضمام خلال 60 ثانية. جميع الجوائز افتراضية وغير قابلة للسحب."""
def db():return CORE["db"]
def now():return CORE["now"]()
def token():return uuid.uuid4().hex[:16]
def btn(t,d):return InlineKeyboardButton(t,callback_data=d)
def kb(rows):return InlineKeyboardMarkup(rows)
def money(n):return f"{n:,}"
def prize(solved):return PRIZES[solved//3-1] if solved>=3 else 0
def install(a,g):
    global CORE,A
    A=a;CORE=g
    g["GAME_LABELS"]["million"]="💰 مسابقة المليون"
    db().executescript("""
    CREATE TABLE IF NOT EXISTS tg_million_decks(
      chat_id INTEGER NOT NULL,level INTEGER NOT NULL,remaining TEXT NOT NULL,cycle INTEGER NOT NULL DEFAULT 1,
      PRIMARY KEY(chat_id,level)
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
def draw(cid,l):
    pool=LOOKUP[l];row=db().execute("SELECT remaining,cycle FROM tg_million_decks WHERE chat_id=? AND level=?",(cid,l)).fetchone()
    try:remaining=[k for k in dict.fromkeys(json.loads(row[0])) if k in pool] if row else []
    except Exception:remaining=[]
    cycle=row[1] if row else 0
    if not remaining:remaining=list(pool);cycle+=1
    pos=random.randrange(len(remaining));key=remaining.pop(pos)
    db().execute("INSERT INTO tg_million_decks VALUES(?,?,?,?) ON CONFLICT(chat_id,level) DO UPDATE SET remaining=excluded.remaining,cycle=excluded.cycle",(cid,l,json.dumps(remaining),cycle));db().commit()
    return key,pool[key]
def font(size,bold=False):
    try:return ImageFont.truetype("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf",size)
    except OSError:return ImageFont.load_default(size=size)
def art(mode,round_=0):
    """Fresh original angular stage graphics. No programme branding or currency reproductions."""
    key=(mode,round_)
    if key in ART:
        buf=io.BytesIO(ART[key]);buf.name="million.jpg";return buf
    w,h=1080,630;lvl=min(4,(max(1,round_)-1)//3);accent=COLORS[lvl]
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
        d.text((540,198),f"STAGE {lvl+1}  /  5" if mode=="question" else ("15 QUESTIONS" if mode=="lobby" else "ROUND RESULT"),font=font(36,True),anchor="mm",fill=accent)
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
    if mode=="question":d.text((540,576),f"QUESTION {round_:02d} / 15     •     15 SECONDS",font=font(20,True),anchor="mm",fill=accent)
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
    db().execute("UPDATE tg_million_players SET status='cancelled',provisional=0 WHERE chat_id=? AND session=? AND status='active'",(cid,s["id"]))
    db().execute("UPDATE tg_million_games SET status=?,ended_at=? WHERE chat_id=? AND session=? AND status IN ('lobby','playing')",(status,now(),cid,s["id"]));db().commit()
def cb(s,act):return f"ax:mil:{s['id'] if act=='stop' else s['stamp']}:{act}"
def stop_kb(s):return kb([[btn("⏹ إيقاف المسابقة",cb(s,"stop"))]])
def lobby_kb(s):return kb([[btn("✅ أوافق على القسم والشروط",cb(s,"join"))],[btn("❌ عدم المشاركة",cb(s,"decline"))],[btn("▶️ بدء المسابقة",cb(s,"begin")),btn("⏹ إلغاء",cb(s,"stop"))]])
def nav():return kb([[btn("💰 مسابقة جديدة","gm:play:million")],[btn("🏆 مليونيرات القروب","ax:milboard:all"),btn("📋 آخر مسابقة","ax:milboard:last")],[btn("⭐ رصيدي","ax:milboard:mine"),btn("⬅️ الألعاب","gm:menu")]])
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
    if cid in SESSIONS:return await A.say(up,"مسابقة المليون جارية. انضم من لوحة الموافقة أو انتظر نهايتها.")
    if cid in A.group.SESSIONS:return await A.say(up,"توجد مسابقة جماعية جارية. انتظر نهايتها.")
    s={"cid":cid,"chat":chat,"bot":ctx.bot,"id":token(),"stamp":token(),"starter":u.id,"phase":"lobby","round":0,"players":{},"mid":0,"visual":False}
    SESSIONS[cid]=s
    db().execute("INSERT INTO tg_million_games(chat_id,session,started_at,status,starter) VALUES(?,?,?,'lobby',?)",(cid,s["id"],now(),u.id));db().commit()
    if up.callback_query:await up.callback_query.answer()
    try:
        # Full conditions in caption, shorter than Telegram's caption limit.
        sent=await send_card(s,"lobby",RULES,lobby_kb(s));s["mid"]=sent.message_id;s["deadline"]=time.monotonic()+60
        arm(s,60,begin)
    except Exception:drop(cid);raise
async def begin(s):
    if not running(s) or s["phase"]!="lobby":return
    s["phase"]="starting";cancel_timer(s)
    if not s["players"]:return await finish(s,"لم ينضم أي متسابق.",cancelled=True)
    db().execute("UPDATE tg_million_games SET status='playing' WHERE chat_id=? AND session=?",(s["cid"],s["id"]));db().commit()
    await edit_card(s,f"🚀 بدأت مسابقة المليون — {len(s['players'])} متسابقًا وافقوا على الشروط.",stop_kb(s))
    s["round"]=1;await show(s)
def active_players(s):return {uid:p for uid,p in s["players"].items() if p["status"]=="active"}
async def show(s):
    if not running(s):return
    if not active_players(s):return await finish(s,"لم يتبق أي متسابق مؤهل.")
    r=s["round"];level=(r-1)//3;key,item=draw(s["cid"],level)
    opts=[item.answer,*item.wrong];random.shuffle(opts)
    s.update(phase="publishing",stamp=token(),item=item,options=opts,correct=opts.index(item.answer),answers={},audience={},first=None)
    db().execute("UPDATE tg_million_games SET round=? WHERE chat_id=? AND session=?",(r,s["cid"],s["id"]));db().commit()
    buttons=[[btn(f"{'ABCD'[i]} | {v}",cb(s,str(i)))] for i,v in enumerate(opts)]
    buttons+=[[btn("✂️ استبعاد خيارين",cb(s,"half")),btn("👥 رأي الجمهور",cb(s,"audience"))],[btn("⏹ إيقاف",cb(s,"stop"))]]
    text=f"💰 مسابقة المليون — {STAGES[level]} ({level+1}/5)\nالسؤال {r}/15 | هدف المرحلة: {money(PRIZES[level])} ريال افتراضي\n⏱ 15 ثانية فقط | المؤهلون: {len(active_players(s))}\n\n{item.prompt}\n\nالمتسابق: اختيار نهائي واحد. غير المشاركين يمكنهم التصويت للجمهور دون معرفة الإجابة."
    try:
        sent=await send_card(s,"question",text,kb(buttons),r);s["mid"]=sent.message_id
        if not running(s):return
        s["phase"]="open";s["deadline"]=time.monotonic()+15;arm(s,15,resolve)
    except Exception:
        if SESSIONS.get(s["cid"]) is s:drop(s["cid"])
        log.exception("Million question delivery failed")
async def resolve(s):
    if not running(s) or s["phase"]!="open":return
    s["phase"]="resolving";cancel_timer(s);r=s["round"];first=s["first"]
    eliminated=0;notices=[]
    for uid,p in active_players(s).items():
        if s["answers"].get(uid)!=s["correct"]:
            p["status"]="eliminated";p["provisional"]=0;eliminated+=1
        else:
            p["solved"]+=1;p["provisional"]=prize(p["solved"])
            pts=5 if uid==first else 1;p["points"]+=pts
            if uid==first:p["speedwins"]+=1
            before=A.extra.total(s["cid"],uid)
            written=db().execute("INSERT OR IGNORE INTO tg_arcade_v2_score_events(chat_id,event_id,user_id,display_name,game,points,won,play_date) VALUES(?,?,?,?,?,?,?,?)",(s["cid"],f"million:{s['id']}:{r}",uid,p["name"],"million",pts,int(uid==first),CORE["game_day"]().isoformat())).rowcount
            if written:notices.append((uid,p["name"],before,before+pts))
            if r==15:
                p["status"]="winner";p["earned"]=1000000;p["provisional"]=0
        db().execute("UPDATE tg_million_players SET status=?,solved=?,speedwins=?,points=?,provisional=?,earned=? WHERE chat_id=? AND session=? AND user_id=?",
            (p["status"],p["solved"],p["speedwins"],p["points"],p["provisional"],p["earned"],s["cid"],s["id"],uid))
    db().commit();refresh_board(s["cid"])
    for uid,name,before,after in notices:A.extra.score_changed(s["cid"],uid,name,before,after)
    n=len(active_players(s));winner=s["players"].get(first,{})
    txt=f"✅ الإجابة الصحيحة: {s['item'].answer}\n"+(f"⚡ أول إجابة صحيحة: {winner['name']} (+5 نقاط)\n" if winner else "")
    txt+=f"المؤهلون: {n if r<15 else sum(p['status']=='winner' for p in s['players'].values())} | خرج: {eliminated}"
    if r%3==0 and n:txt+=f"\n💎 رصيد كل متأهل المؤقت: {money(prize(r))} ريال افتراضي"
    await edit_card(s,txt,stop_kb(s) if r<15 and n else None)
    if not running(s):return
    if r==15:return await finish(s,"اكتملت الأسئلة الخمسة عشر.")
    if not n:return await finish(s,"خرج جميع المشاركين. لا يوجد فائز بالمليون.")
    s["round"]+=1;s["phase"]="between";arm(s,1.5,show)
async def finish(s,why,cancelled=False,query=None):
    if SESSIONS.get(s["cid"]) is not s:return
    wins=[(u,p) for u,p in s["players"].items() if p["status"]=="winner"]
    cid=s["cid"];drop(cid,"cancelled" if cancelled else "finished");s["phase"]="finished";refresh_board(cid)
    if query:
        await A.group.stop_ack(query)
        await edit_card(s,"⏹ أوقف منشئ المسابقة الجولة. النقاط المحفوظة باقية.")
    # All completed winners are already committed before any announcement.
    if wins:
        names="\n".join(f"👑 {p['name']} — 1,000,000 ر.س افتراضي" for u,p in wins[:12])
        if len(wins)>12:names+=f"\nو {len(wins)-12} فائزًا آخر؛ جميع النتائج محفوظة."
        text=f"🎉🏆 فوز بالمليون!\n{names}\n\n15 إجابة صحيحة — لقب مليونير الألعاب\n🎖️ الجوائز افتراضية بالكامل، غير قابلة للسحب."
        try:await send_card(s,"winner",text,nav(),15)
        except Exception:log.exception("Million winner announcement failed")
    else:
        text=f"🏁 انتهت مسابقة المليون\n{why}\nالرصيد المؤقت لا يُصرف؛ الإنجازات السابقة ونقاط الألعاب محفوظة."
        try:await send_card(s,"loss",text,nav(),s["round"])
        except Exception:log.debug("Million result unavailable")
def scoreboard(cid,mode="all",uid=None):
    if mode=="mine":
        row=db().execute("""SELECT COALESCE(SUM(earned),0),COALESCE(SUM(solved),0),COALESCE(SUM(points),0),COALESCE(SUM(CASE WHEN status='winner' THEN 1 ELSE 0 END),0),COALESCE(SUM(provisional),0) FROM tg_million_players WHERE chat_id=? AND user_id=?""",(cid,uid)).fetchone()
        return f"💰 رصيدك: {money(row[0])} ريال افتراضي\nالمؤقت: {money(row[4])}\nإجابات صحيحة: {row[1]} | نقاط: {row[2]}\nمرات المليون: {row[3]}"+("\n👑 مليونير الألعاب" if row[3] else "")
    if mode=="last":
        game=db().execute("SELECT session,status,round FROM tg_million_games WHERE chat_id=? ORDER BY rowid DESC LIMIT 1",(cid,)).fetchone()
        if not game:return "📋 لم تبدأ مسابقة بعد."
        rows=db().execute("SELECT name,solved,speedwins,points,status,provisional,earned FROM tg_million_players WHERE chat_id=? AND session=? ORDER BY earned DESC,solved DESC,speedwins DESC,user_id LIMIT 10",(cid,game[0])).fetchall()
        labels={"active":"مؤهل","eliminated":"خارج المسابقة","winner":"مليونير","cancelled":"ألغيت المشاركة"}
        return "📋 آخر مسابقة — أفضل 10\n"+"\n".join(f"{i}. {r[0]} — {r[1]}/15 | {r[3]} نقطة\n{labels.get(r[4],r[4])} — {money(r[5]+r[6])} ر.س افتراضي" for i,r in enumerate(rows,1)) if rows else "لم يشارك أحد."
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

async def callback(up,ctx,parts):
    q,u,chat=up.callback_query,up.effective_user,up.effective_chat
    if not A.groupchat(chat) or not u or not A.enabled(chat.id):return await q.answer("المسابقة غير متاحة.",show_alert=True)
    s=SESSIONS.get(chat.id)
    if not s or len(parts)!=4 or u.is_bot:return await q.answer("انتهت هذه المرحلة.",show_alert=True)
    act=parts[3];uid=u.id
    if act=="stop":
        if parts[2]!=s["id"] or not running(s):return await q.answer("انتهت هذه المسابقة.",show_alert=True)
        if uid!=s["starter"]:return await q.answer("إيقاف المسابقة لمن بدأها فقط.",show_alert=True)
        return await finish(s,"أوقف منشئ المسابقة الجولة.",cancelled=True,query=q)
    if parts[2]!=s["stamp"] or q.message.message_id!=s["mid"]:return await q.answer("انتهت هذه المرحلة.",show_alert=True)
    # Consent validates actual Telegram membership; accepted contestants have
    # already passed that check. Keep the 15-second path fast and recheck recorded
    # mutes locally so members restricted during play cannot gain further points.
    if s["phase"]=="open" and uid in s["players"] and act in ("0","1","2","3","half","audience"):
        if time.monotonic()>=s["deadline"]:return await q.answer("انتهت مهلة الـ15 ثانية.",show_alert=True)
        muted=(db().execute("SELECT 1 FROM group_mutes WHERE chat_id=? AND user_id=?",(chat.id,uid)).fetchone()
               or db().execute("SELECT 1 FROM automatic_mutes WHERE chat_id=? AND user_id=? AND status='active' AND muted_until>?",(chat.id,uid,now())).fetchone()
               or db().execute("SELECT 1 FROM tg_arcade_v4_mutes WHERE chat_id=? AND user_id=? AND expires_at>?",(chat.id,uid,int(time.time()))).fetchone())
        if muted:return await q.answer("لا يمكنك المشاركة حاليًا.",show_alert=True)
    elif not await A.valid(ctx.bot,chat,u):return await q.answer("لا يمكنك المشاركة حاليًا.",show_alert=True)
    if not running(s) or parts[2]!=s["stamp"] or q.message.message_id!=s["mid"]:return await q.answer("انتهت هذه المرحلة.")
    if s["phase"]=="lobby":
        if time.monotonic()>=s["deadline"]:return await q.answer("انتهت مهلة الانضمام.")
        if act=="join":
            if uid in s["players"]:return await q.answer("تم تسجيل موافقتك مسبقًا.")
            p={"name":A.uidname(u),"status":"active","solved":0,"speedwins":0,"points":0,"provisional":0,"earned":0,"half":False,"audience":False}
            s["players"][uid]=p
            db().execute("INSERT INTO tg_million_players(chat_id,session,user_id,name,consent_at,status) VALUES(?,?,?,?,?,'active') ON CONFLICT(chat_id,session,user_id) DO UPDATE SET name=excluded.name,consent_at=excluded.consent_at,status='active'",(chat.id,s["id"],uid,p["name"],now()));db().commit()
            refresh_board(chat.id)
            return await q.answer(f"✅ وافقت وانضممت. العدد: {len(s['players'])}",show_alert=True)
        if act=="decline":
            s["players"].pop(uid,None)
            db().execute("DELETE FROM tg_million_players WHERE chat_id=? AND session=? AND user_id=?",(chat.id,s["id"],uid));db().commit();refresh_board(chat.id)
            return await q.answer("لم تنضم إلى المسابقة.")
        if act=="begin":
            if uid!=s["starter"]:return await q.answer("البدء المبكر للمنشئ؛ وإلا تبدأ بعد انتهاء مهلة التسجيل.")
            if not s["players"]:return await q.answer("لا يوجد متسابق موافق بعد.")
            # Set phase synchronously inside begin to prevent double-start.
            await q.answer();return await begin(s)
        return await q.answer("وافق على الشروط أولًا.")
    if s["phase"]!="open" or time.monotonic()>=s["deadline"]:return await q.answer("انتهت مهلة الـ15 ثانية.",show_alert=True)
    p=s["players"].get(uid)
    if act in ("half","audience"):
        if not p or p["status"]!="active" or uid in s["answers"]:return await q.answer("المساعدة للمتسابق قبل الإجابة فقط.")
        if p[act]:return await q.answer("استخدمت هذه المساعدة من قبل.",show_alert=True)
        if act=="half":
            p[act]=True
            keep=[s["correct"],random.choice([i for i in range(4) if i!=s["correct"]])];keep.sort()
            return await q.answer("تبقى خياران: "+" أو ".join("ABCD"[i] for i in keep),show_alert=True)
        votes=list(s["audience"].values())
        if not votes:return await q.answer("لا توجد أصوات جمهور بعد؛ لم تُستهلك المساعدة.",show_alert=True)
        p[act]=True
        return await q.answer("رأي الجمهور الفعلي: "+" | ".join(f"{'ABCD'[i]} {round(100*votes.count(i)/len(votes))}%" for i in range(4)),show_alert=True)
    if act not in ("0","1","2","3"):return await q.answer("اختيار غير صالح.")
    i=int(act)
    if not p:
        if uid in s["audience"]:return await q.answer("سبق التصويت.")
        s["audience"][uid]=i;return await q.answer("تم تسجيل صوتك للجمهور دون كشف الإجابة.")
    if p["status"]!="active":return await q.answer("أقصيت من هذه المسابقة.",show_alert=True)
    if uid in s["answers"]:return await q.answer("اختيارك نهائي؛ محاولة واحدة فقط.",show_alert=True)
    s["answers"][uid]=i
    if i==s["correct"] and s["first"] is None:s["first"]=uid
    # Do not reveal correctness before the shared deadline, so no answer leaking.
    await q.answer("تم تثبيت إجابتك.")
    if running(s) and s["phase"]=="open" and all(v in s["answers"] for v in active_players(s)):await resolve(s)
