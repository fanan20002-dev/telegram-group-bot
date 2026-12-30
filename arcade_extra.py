"""Original Telegram arcade additions: lifetime titles, snake and four-player Baloot.
No real money or prizes. No modifications to global chat permissions."""
import asyncio,random,time,uuid,logging
from telegram import InlineKeyboardButton,InlineKeyboardMarkup
from telegram.constants import ChatType
from telegram.error import BadRequest
log=logging.getLogger("groupbot.arcade.extra")
A=None;CORE=None
TITLES=((50,"🎮 مبتدئ"),(100,"⭐ لاعب نشيط"),(250,"🥉 منافس"),(500,"🥈 محترف"),(1000,"🥇 بطل الألعاب"),(2000,"💎 اللاعب المتميز"),(3000,"🔥 اللاعب الأسطوري"),(5000,"👑 ملك الألعاب"),(10000,"🏆 إمبراطور الألعاب"))
MENU="🎮 مركز الألعاب والترفيه\nالعب واجمع النقاط لترتقي بالألقاب!\n🏆 نخبة الأبطال تعرض أفضل 10 لاعبين؛ 🏅 تدرج الألقاب يوضح النقاط المطلوبة. النقاط افتراضية ومحفوظة لكل قروب. بداية الموسم ٥ نقاط؛ الفوز +3، الخسارة أو الانسحاب −1، والتعادل 0. الجوائز الافتراضية منفصلة."
BOARDS={};REFRESH={};BOT=None
SNAKES={};BALLOTS={};BALLOT_IDS={};BALLOT_TIMERS={}
SUITS="♠♥♦♣";RANKS=("7","8","9","J","Q","K","10","A")
SUN_ORDER=("7","8","9","J","Q","K","10","A")
TRUMP_ORDER=("7","8","Q","K","10","A","9","J")
SUN_POINTS={"7":0,"8":0,"9":0,"J":2,"Q":3,"K":4,"10":10,"A":11}
TRUMP_POINTS={**SUN_POINTS,"9":14,"J":20}
DIRECTIONS={"u":(0,-1),"d":(0,1),"l":(-1,0),"r":(1,0)}
def bn(t,d):return InlineKeyboardButton(t,callback_data=d)
def kb(rows):return InlineKeyboardMarkup(rows)
def tag():return uuid.uuid4().hex[:14]
def safe_name(x):return " ".join(str(x or "عضو").split())[:60]
def total(cid,uid):
    season_total=CORE.get("game_points_total")
    if season_total is not None:return int(season_total(cid,uid))
    return int(CORE["db"].execute("SELECT COALESCE(SUM(points),0) FROM tg_arcade_v2_score_events WHERE chat_id=? AND user_id=?",(cid,uid)).fetchone()[0])
def title(points):return next((t for n,t in reversed(TITLES) if points>=n),"بدون لقب")
def next_title(points):return next(((n,t) for n,t in TITLES if points<n),None)
def ladder():
    return "🏅 تدرج الألقاب (ثابت لكل القروبات)\nاجمع النقاط في أي لعبة لترتقي تلقائيًا. أول لقب عند 50 نقطة.\n\n"+"\n".join(f"{n:,} نقطة — {t}" for n,t in TITLES)
def million_badge(cid,uid):
    if CORE.get("game_points_total") is not None and total(cid,uid)<50:return ""
    return " | 👑 مليونير الألعاب" if CORE["db"].execute("SELECT 1 FROM tg_million_players WHERE chat_id=? AND user_id=? AND status='winner' LIMIT 1",(cid,uid)).fetchone() else ""
def elite(cid):
    rows=CORE["game_scores"](cid)
    lines=["🏆 نخبة أبطال الألعاب | أفضل 10","بحسب إجمالي النقاط المحفوظة في هذا القروب.",""]
    lines.extend(f"{i}. {safe_name(r[4])}\n   {title(int(r[1]))}{million_badge(cid,r[0])} — {int(r[1]):,} نقطة" for i,r in enumerate(rows,1))
    if not rows:lines.append("لا توجد مشاركات مسجلة بعد.")
    return "\n".join(lines)
def mytitle(cid,uid):
    if CORE.get("is_owner",lambda _:False)(uid):return "حساب مالك البوت مستثنى من النقاط والألقاب والترتيب."
    pts=total(cid,uid); nxt=next_title(pts)
    return f"⭐ نقاطي ولقبي\n{pts:,} نقطة\n{title(pts)}{million_badge(cid,uid)}\n"+(f"اللقب التالي: {nxt[1]}\nالمتبقي: {nxt[0]-pts:,} نقطة." if nxt else "بلغت أعلى لقب!")
def elite_kb():
    return kb([[bn("🔄 تحديث","ax:t:elite"),bn("🏅 تدرج الألقاب","ax:t:ladder")],[bn("⬅️ الألعاب","gm:menu")]])
def forget_board(cid,mid):
    if BOARDS.get(cid,(None,None))[0]==mid:BOARDS.pop(cid,None)
def bind_bot(bot):
    global BOT
    if bot is not None:BOT=bot
def score_changed(cid,uid,name,before,after):
    """Called only after a committed, new reward. Failed notifications cannot affect scores."""
    try:loop=asyncio.get_running_loop()
    except RuntimeError:return
    if BOT and after>before and title(before)!=title(after):
        async def notice():
            try:
                if A.enabled(cid):await BOT.send_message(chat_id=cid,text=f"🎉 مبروك {safe_name(name)}! حصلت على لقب {title(after)} — {after:,} نقطة.")
            except Exception:log.debug("Title notification unavailable")
        loop.create_task(notice())
    if cid in BOARDS and cid not in REFRESH:
        async def refresh():
            try:
                await asyncio.sleep(2)
                if cid not in BOARDS or not A.enabled(cid):return
                mid,bot=BOARDS[cid]
                try:await bot.edit_message_text(chat_id=cid,message_id=mid,text=elite(cid),reply_markup=elite_kb())
                except BadRequest as exc:
                    if "not modified" not in str(exc).lower():forget_board(cid,mid)
                except Exception:forget_board(cid,mid)
            finally:REFRESH.pop(cid,None)
        REFRESH[cid]=loop.create_task(refresh())
def install(a,g):
    global A,CORE
    A=a;CORE=g
    g["GAME_LABELS"].update({"baloot":"🃏 البلوت","snake":"🐍 الثعبان","logos":"🔍 الشعارات والرموز والشخصيات"})
    old=g["game_record"]
    def record(cid,event_id,uid,name,game,points,won=False):
        before=total(cid,uid)
        recorded=old(cid,event_id,uid,name,game,points,won)
        after=total(cid,uid)
        if after!=before:score_changed(cid,uid,name,before,after)
        return recorded
    g["game_record"]=record
    old_text=g["game_score_text"]
    def score_text(cid,period="all",uid=None):
        text=old_text(cid,period,uid)
        if uid is not None and CORE.get("is_owner",lambda _:False)(uid):return text
        return mytitle(cid,uid)+"\n\n"+text if uid is not None and period=="all" else text
    g["game_score_text"]=score_text
async def titles_callback(up,ctx,parts):
    chat,user,q=up.effective_chat,up.effective_user,up.callback_query
    if not A.groupchat(chat) or not A.enabled(chat.id) or not user or user.is_bot:
        return await q.answer("الألعاب غير متاحة الآن.",show_alert=True)
    # Read-only title boards are visible to any current group member, including muted members.
    try:
        member=await ctx.bot.get_chat_member(chat.id,user.id)
        if member.status not in ("creator","administrator","member") and not (member.status=="restricted" and member.is_member):
            return await q.answer("هذه اللوحة لأعضاء القروب.",show_alert=True)
    except Exception:return await q.answer("تعذر التحقق من العضوية.",show_alert=True)
    act=parts[2] if len(parts)==3 else ""
    if act=="mine":return await q.answer(mytitle(chat.id,user.id),show_alert=True)
    if act not in ("elite","ladder"):return await q.answer("زر غير صالح.")
    await q.answer()
    if act=="elite":
        BOARDS[chat.id]=(q.message.message_id,ctx.bot)
        text,markup=elite(chat.id),elite_kb()
    else:
        forget_board(chat.id,q.message.message_id)
        text,markup=ladder(),kb([[bn("🏆 نخبة الأبطال","ax:t:elite")],[bn("⬅️ الألعاب","gm:menu")]])
    try:await q.edit_message_text(text,reply_markup=markup)
    except BadRequest as exc:
        if "not modified" not in str(exc).lower():raise

# Snake: deliberate single-cell movement via Telegram buttons, not a high-frequency animation.
def snake_food(body,n=8):
    free=[(x,y) for x in range(n) for y in range(n) if (x,y) not in body]
    return random.choice(free) if free else None
def snake_state(cid,uid,name):
    body=[(3,4),(2,4),(1,4)]
    return {"id":tag(),"cid":cid,"uid":uid,"name":name,"body":body,"dir":"r","food":snake_food(body),"points":0,"step":0,"mid":0,"scores":{},"names":{},"moves":{},"last":time.monotonic()}
def snake_move(s,direction):
    if direction not in DIRECTIONS:return "invalid"
    dx,dy=DIRECTIONS[direction];ox,oy=DIRECTIONS[s["dir"]]
    if (dx,dy)==(-ox,-oy):return "reverse"
    hx,hy=s["body"][0];dest=(hx+dx,hy+dy);eat=dest==s["food"]
    if not (0<=dest[0]<8 and 0<=dest[1]<8) or dest in (s["body"] if eat else s["body"][:-1]):return "collision"
    s["body"].insert(0,dest);s["dir"]=direction;s["step"]+=1;s["last"]=time.monotonic()
    if eat:
        s["points"]+=A.group.WIN_POINTS;s["food"]=snake_food(s["body"])
        return "full" if s["food"] is None else "eat"
    s["body"].pop();return "move"
def snake_card(s):
    body=set(s["body"]);head=s["body"][0]
    grid="\n".join("".join("🐍" if (x,y)==head else "🟩" if (x,y) in body else "🍎" if (x,y)==s["food"] else "⬛" for x in range(8)) for y in range(8))
    pref=f"ax:n:{s['id']}:{s['step']}:"
    text=f"🐍 الثعبان الجماعي — أي عضو يمكنه التحريك\nنقاط الجولة: {s['points']} | كل تفاحة +3 | الاصطدام ينهي الجولة\n{grid}\nاختر اتجاهًا للتحرك مربعًا واحدًا، ولا تصطدم بالجدار أو بجسم الثعبان."
    return text,kb([[bn("⬆️",pref+"u")],[bn("⬅️",pref+"l"),bn("⬇️",pref+"d"),bn("➡️",pref+"r")],[bn("⏹ إيقاف اللعبة",f"ax:n:{s['id']}:stop:end")]])
async def snake_start(up,ctx):
    chat,user=up.effective_chat,up.effective_user
    if not await A.valid(ctx.bot,chat,user):return await A.say(up,"الألعاب غير متاحة.")
    # One session per user/group; stale boards and long-inactive sessions expire.
    for k,v in list(SNAKES.items()):
        if time.monotonic()-v["last"]>300:SNAKES.pop(k,None)
    key=(chat.id,0)
    if key in SNAKES:return await A.say(up,"هناك ثعبان جماعي جارٍ. انضم أو شارك بأزرار الاتجاهات في اللوحة الحالية.")
    s=snake_state(chat.id,user.id,A.uidname(user));SNAKES[key]=s
    s["waiting"]=True
    if up.callback_query:await up.callback_query.answer()
    text=f"🐍 الثعبان الجماعي — بانتظار مشارك لمدة أربع دقائق.\nالمنضمّون: {s['name']}"
    markup=kb([[bn("✅ انضمام",f"ax:n:{s['id']}:wait:join")],[bn("⏹ إيقاف اللعبة",f"ax:n:{s['id']}:stop:end")]])
    try:msg=await ctx.bot.send_message(chat_id=chat.id,text=text,reply_markup=markup)
    except Exception:
        SNAKES.pop(key,None);raise
    s["mid"]=msg.message_id;s["deadline"]=time.monotonic()+A.group.GROUP_JOIN_SECONDS
    async def expiry():
        try:
            await asyncio.sleep(A.group.GROUP_JOIN_SECONDS)
            if SNAKES.get(key) is not s or not s["waiting"]:return
            SNAKES.pop(key,None)
            await ctx.bot.edit_message_text(chat_id=chat.id,message_id=s["mid"],text="🐍 انتهت مهلة انتظار الثعبان دون انضمام مشارك.")
        except asyncio.CancelledError:pass
        except Exception:log.debug("Snake waiting card unavailable")
    s["wait_task"]=asyncio.create_task(expiry())
    await A.group.announce_join(ctx.bot,chat.id,msg,"الثعبان",s["name"],"اضغط «انضمام» من رسالة الانتظار خلال أربع دقائق.")
async def snake_callback(up,ctx,parts):
    chat,user,q=up.effective_chat,up.effective_user,up.callback_query
    if not A.groupchat(chat) or not user or user.is_bot or not A.enabled(chat.id):return await q.answer("الألعاب غير متاحة.",show_alert=True)
    key=(chat.id,0);s=SNAKES.get(key)
    if not s or len(parts)!=5 or parts[2]!=s["id"] or time.monotonic()-s["last"]>300:
        return await q.answer("انتهت الجولة. افتح /snake.",show_alert=True)
    move=parts[4]
    if move=="join" and s["waiting"] and parts[3]=="wait" and q.message.message_id==s["mid"]:
        if not await A.valid(ctx.bot,chat,user):return await q.answer("الألعاب غير متاحة.",show_alert=True)
        if SNAKES.get(key) is not s or not s["waiting"] or time.monotonic()>=s["deadline"]:return await q.answer("انتهت مهلة الانضمام.")
        if user.id==s["uid"]:return await q.answer("أنت منشئ اللعبة، انتظر مشاركًا آخر.")
        s["waiting"]=False;s["last"]=time.monotonic();s["wait_task"].cancel()
        try:await q.answer("انضممت، بدأت اللعبة!")
        except BadRequest:pass
        if SNAKES.get(key) is s:
            text,markup=snake_card(s)
            await q.edit_message_text(f"✅ انضم {A.uidname(user)}.\n"+text,reply_markup=markup)
        return
    if s["waiting"] and move!="end":return await q.answer("لم تبدأ اللعبة بعد.")
    if move=="end":
        if parts[3]!="stop":return await q.answer("زر قديم.")
        if user.id!=s["uid"]:return await q.answer("إيقاف اللعبة لمن بدأها فقط.",show_alert=True)
    else:
        if not await A.valid(ctx.bot,chat,user):return await q.answer("الألعاب غير متاحة.",show_alert=True)
        if SNAKES.get(key) is not s or str(s["step"])!=parts[3] or q.message.message_id!=s["mid"]:return await q.answer("تحرك الثعبان بالفعل.")
    if move!="end" and time.monotonic()-s["moves"].get(user.id,-1e9)<0.8:return await q.answer("انتظر لحظة حتى يشارك الآخرون.")
    s["moves"][user.id]=time.monotonic();res="ended" if move=="end" else snake_move(s,move)
    if res in ("invalid","reverse"):return await q.answer("اختر اتجاهًا صالحًا.")
    if res in ("eat","full"):
        s["scores"][user.id]=s["scores"].get(user.id,0)+3;s["names"][user.id]=A.uidname(user)
    if res=="full":
        # Board completion is a cooperative win, limited to players who collected food.
        for uid in s["scores"]:
            CORE["game_record"](chat.id,f"snake-result:{s['id']}",uid,s["names"][uid],"snake",A.group.WIN_POINTS,True)
    elif res=="collision":
        # Do not punish teammates for another player's move.
        CORE["game_record"](chat.id,f"snake-result:{s['id']}",user.id,A.uidname(user),"snake",A.group.LOSS_POINTS,False)
    if res in ("collision","ended","full"):
        SNAKES.pop(key,None)
        if s.get("wait_task"):s["wait_task"].cancel()
        if res=="ended":await A.group.stop_ack(q)
        else:
            try:await q.answer()
            except Exception:pass
        ranking="\n".join(f"{s['names'][u]} — {v} نقطة" for u,v in sorted(s["scores"].items(),key=lambda x:-x[1])[:10]) or "لا نقاط في هذه الجولة."
        text=f"🐍 {'🏆 اكتملت اللوحة! +3 لكل من جمع تفاحة' if res=='full' else '💥 اصطدام! −1 لمن اصطدم' if res=='collision' else 'أوقف منشئ اللعبة الجولة'}\n{s['points']} نقطة داخل الجولة.\n{ranking}"
        markup=kb([[bn("🔄 جولة جديدة","gm:play:snake"),bn("⬅️ الألعاب","gm:menu")]])
        try:await q.edit_message_text(text,reply_markup=markup)
        except Exception:await ctx.bot.send_message(chat_id=chat.id,text=text,reply_markup=markup)
        return
    await q.answer("🍎 +3 داخل الجولة" if res=="eat" else None)
    if SNAKES.get(key) is not s:return
    text,markup=snake_card(s);await q.edit_message_text(text,reply_markup=markup)

# Baloot rules engine. 4 seats, fixed opposite partners, 32-card deck.
def card_suit(c):return c[0]
def card_rank(c):return RANKS[c[1]]
def card_name(c):return SUITS[c[0]]+RANKS[c[1]]
def strength(c,lead,trump):
    suit,rank=card_suit(c),card_rank(c)
    if suit==trump:return (2,TRUMP_ORDER.index(rank))
    if suit==lead:return (1,SUN_ORDER.index(rank))
    return (0,0)
def trick_winner(trick,trump):
    lead=card_suit(trick[0][1]);return max(trick,key=lambda p:strength(p[1],lead,trump))[0]
def legal_cards(hand,trick,seat,trump):
    if not trick:return list(hand)
    lead=card_suit(trick[0][1]);same=[c for c in hand if card_suit(c)==lead]
    winner=trick_winner(trick,trump);best=next(c for i,c in trick if i==winner)
    if same:
        if lead==trump:
            higher=[c for c in same if strength(c,lead,trump)>strength(best,lead,trump)]
            return higher or same
        return same
    if trump is None or winner%2==seat%2:return list(hand)
    tr=[c for c in hand if card_suit(c)==trump]
    if not tr:return list(hand)
    higher=[c for c in tr if strength(c,lead,trump)>strength(best,lead,trump)]
    if higher:return higher
    # When opponents already trumped higher, discard if possible.
    return [c for c in hand if card_suit(c)!=trump] or tr
def deal_state(m):
    deck=[(s,r) for s in range(4) for r in range(8)];random.SystemRandom().shuffle(deck)
    m.update(phase="bid",bid_round=1,passes=0,first_hokm=None,buyer=None,trump=None,turn=(m["dealer"]+1)%4,
             hands=[deck[i*5:i*5+5] for i in range(4)],upcard=deck[20],stock=deck[21:],trick=[],tricks=[0,0],raw=[0,0],bloot=[0,0],round_no=m.get("round_no",0)+1,token=tag())
def finalize_contract(m,buyer,trump):
    m["buyer"]=buyer;m["trump"]=trump;m["hands"][buyer].append(m["upcard"])
    stock=list(m["stock"])
    for i in range(4):
        while len(m["hands"][i])<8:m["hands"][i].append(stock.pop())
        m["hands"][i].sort()
    assert not stock
    if trump is not None:
        for i,h in enumerate(m["hands"]):
            if (trump,RANKS.index("K")) in h and (trump,RANKS.index("Q")) in h:m["bloot"][i%2]+=2
    m["phase"]="play";m["turn"]=(m["dealer"]+1)%4;m["token"]=tag()
def bid(m,seat,action):
    if m["phase"]!="bid" or seat!=m["turn"]:return "invalid"
    allowed=["pass","sun"]
    if m["bid_round"]==1 and m["first_hokm"] is None:allowed.append("hokm")
    if m["bid_round"]==2:allowed.extend("h"+str(i) for i in range(4) if i!=card_suit(m["upcard"]))
    if action not in allowed:return "invalid"
    if action=="sun":finalize_contract(m,seat,None);return "play"
    if action.startswith("h") and action!="hokm":finalize_contract(m,seat,int(action[1:]));return "play"
    if action=="hokm":m["first_hokm"]=seat
    m["passes"]+=1
    if m["passes"]==4:
        if m["first_hokm"] is not None:finalize_contract(m,m["first_hokm"],card_suit(m["upcard"]));return "play"
        if m["bid_round"]==2:return "redeal"
        m.update(bid_round=2,passes=0)
    m["turn"]=(seat+1)%4;m["token"]=tag();return "bid"
def play_card(m,seat,card):
    if m["phase"]!="play" or seat!=m["turn"] or card not in legal_cards(m["hands"][seat],m["trick"],seat,m["trump"]):return "invalid"
    m["hands"][seat].remove(card);m["trick"].append((seat,card))
    m["token"]=tag()
    if len(m["trick"])<4:m["turn"]=(seat+1)%4;return "play"
    winner=trick_winner(m["trick"],m["trump"]);team=winner%2
    for _,c in m["trick"]:m["raw"][team]+=(TRUMP_POINTS if card_suit(c)==m["trump"] else SUN_POINTS)[card_rank(c)]
    m["tricks"][team]+=1;m["last_trick"]=list(m["trick"]);m["last_winner"]=winner;m["trick"]=[];m["turn"]=winner
    if sum(m["tricks"])==8:m["raw"][team]+=10;return "hand"
    return "play"
def hand_score(m):
    sun=m["trump"] is None;target=26 if sun else 16;denom=5 if sun else 10
    raw=m["raw"];buyer=m["buyer"]%2;other=1-buyer
    result=[0,0]
    if 8 in m["tricks"]:result[m["tricks"].index(8)]=44 if sun else 25
    elif raw[buyer]<=raw[other]:result[other]=target
    else:
        result[other]=int(raw[other]/denom+0.5);result[buyer]=target-result[other]
    return [result[i]+m["bloot"][i] for i in range(2)]
def baloot_key(m,act):return f"ax:b:{m['id']}:{m['id'] if act=='stop' else m['token']}:{act}"
def baloot_cancel_timer(m):
    task=BALLOT_TIMERS.pop(m["cid"],None)
    if task and task is not asyncio.current_task():task.cancel()
def baloot_remove(m):
    BALLOTS.pop(m["cid"],None);BALLOT_IDS.pop(m["id"],None);baloot_cancel_timer(m)
async def baloot_edit(m,text,markup=None):
    try:await m["bot"].edit_message_text(chat_id=m["cid"],message_id=m["mid"],text=text,reply_markup=markup)
    except BadRequest as e:
        if "not modified" not in str(e).lower():
            msg=await m["bot"].send_message(chat_id=m["cid"],text=text,reply_markup=markup);m["mid"]=msg.message_id
async def baloot_finish(m,text,query=None):
    if BALLOTS.get(m["cid"]) is not m:return
    baloot_remove(m)
    if query:await A.group.stop_ack(query)
    try:await baloot_edit(m,text,kb([[bn("🔄 مباراة جديدة","gm:play:baloot"),bn("⬅️ الألعاب","gm:menu")]]))
    except Exception:log.exception("Baloot final edit failed")
def baloot_arm(m,seconds):
    if BALLOTS.get(m["cid"]) is not m:return
    baloot_cancel_timer(m);token=m["token"]
    async def expiry():
        try:
            await asyncio.sleep(seconds)
            if BALLOTS.get(m["cid"]) is m and token==m["token"]:
                await baloot_finish(m,"🃏 انتهت مهلة البلوت؛ ألغيت المباراة دون عقوبة.")
        except asyncio.CancelledError:pass
    BALLOT_TIMERS[m["cid"]]=asyncio.create_task(expiry())
def seat_name(m,i):return m["names"][m["players"][i]]
def baloot_public(m,text=""):
    teams=" | ".join(f"الفريق {i+1}: "+(" و ".join(seat_name(m,j) for j in range(i,len(m["players"]),2))) for i in range(min(2,len(m["players"]))))
    base=f"🃏 البلوت — {len(m['players'])}/4\n{teams}\n"
    if m["phase"]=="lobby":
        return base+"\nأربعة لاعبين، فريقان. مهلة الانضمام أربع دقائق من فتح الانتظار. افتح محادثة البوت الخاصة واضغط /start أولًا، ثم انضم. الأوراق خاصة.\nنسخة ترفيهية: صن أو حكم، احتساب الأكلات، الوصول إلى 152، دون مشاريع أو مضاعفات عدا البلوت.",kb([[bn("✅ انضمام",baloot_key(m,"join"))],[bn("↩️ مغادرة الانتظار",baloot_key(m,"quit")),bn("⏹ إيقاف اللعبة",baloot_key(m,"stop"))]])
    base+=f"الجولة {m['round_no']} | {m['scores'][0]} — {m['scores'][1]}\n"
    if text:base+=text+"\n"
    if m["phase"]=="bid":
        base+=f"الشراء {'الأول' if m['bid_round']==1 else 'الثاني'} | الورقة المكشوفة: {card_name(m['upcard'])}\nالدور: {seat_name(m,m['turn'])}\nأوراقك الخمس في الخاص."
        buttons=[bn("صن",baloot_key(m,"sun")),bn("بس" if m["bid_round"]==1 else "ولا",baloot_key(m,"pass"))]
        if m["bid_round"]==1 and m["first_hokm"] is None:buttons.insert(0,bn("حكم",baloot_key(m,"hokm")))
        if m["bid_round"]==2:buttons += [bn("حكم "+SUITS[i],baloot_key(m,"h"+str(i))) for i in range(4) if i!=card_suit(m["upcard"])]
        return base,kb([buttons[i:i+3] for i in range(0,len(buttons),3)]+[[bn("⏹ إيقاف اللعبة",baloot_key(m,"stop"))]])
    base+=f"{'صن' if m['trump'] is None else 'حكم '+SUITS[m['trump']]} | الأكلات: {m['tricks'][0]} — {m['tricks'][1]}\nالدور: {seat_name(m,m['turn'])} (اختر ورقتك في الخاص)\n"
    if m.get("last_trick"):base+="آخر أكلة: "+seat_name(m,m["last_winner"])+"\n"
    base+="الطاولة: "+(" | ".join(seat_name(m,i)+": "+card_name(c) for i,c in m["trick"]) or "فارغة")
    return base,kb([[bn("⏹ إيقاف اللعبة",baloot_key(m,"stop"))]])
async def baloot_hand(m,seat,active=False):
    uid=m["players"][seat];h=m["hands"][seat];text=f"🃏 أوراقك الخاصة — الجولة {m['round_no']}\n"+"  ".join(card_name(c) for c in h)
    markup=None
    if active:
        legal=legal_cards(h,m["trick"],seat,m["trump"])
        text+="\nدورك الآن؛ اختر ورقة قانونية."
        buttons=[bn(card_name(c),baloot_key(m,"c"+str(c[0])+str(c[1]))) for c in legal]
        markup=kb([buttons[i:i+4] for i in range(0,len(buttons),4)])
    # No hand is ever delivered to the public group.
    await m["bot"].send_message(chat_id=uid,text=text,reply_markup=markup)
async def baloot_show(m,text="",deal=False):
    if BALLOTS.get(m["cid"]) is not m:return
    try:
        if deal:
            for seat in range(4):
                if BALLOTS.get(m["cid"]) is not m:return
                await baloot_hand(m,seat,False)
        if BALLOTS.get(m["cid"]) is not m:return
        msg,markup=baloot_public(m,text);await baloot_edit(m,msg,markup)
        if BALLOTS.get(m["cid"]) is not m:return
        if m["phase"]=="play":await baloot_hand(m,m["turn"],True)
        baloot_arm(m,90)
    except Exception:
        await baloot_finish(m,"تعذر إرسال الأوراق الخاصة إلى أحد اللاعبين. افتح البوت في الخاص وأعد المباراة.")
async def baloot_start(up,ctx):
    chat,user=up.effective_chat,up.effective_user
    if not await A.valid(ctx.bot,chat,user):return await A.say(up,"الألعاب غير متاحة.")
    if chat.id in BALLOTS:return await A.say(up,"توجد مباراة بلوت في القروب بالفعل.")
    try:await ctx.bot.send_message(chat_id=user.id,text="🃏 أنت مستعد للبلوت. ستصل أوراقك هنا فقط.")
    except Exception:return await A.say(up,"افتح البوت في الخاص واضغط /start، ثم أعد المحاولة.")
    if chat.id in BALLOTS:return await A.say(up,"توجد مباراة بالفعل.")
    m={"id":tag(),"token":tag(),"cid":chat.id,"chat":chat,"bot":ctx.bot,"phase":"lobby","players":[user.id],"names":{user.id:A.uidname(user)},"scores":[0,0],"dealer":0,"mid":0}
    BALLOTS[chat.id]=m;BALLOT_IDS[m["id"]]=m
    if up.callback_query:await up.callback_query.answer()
    try:
        text,markup=baloot_public(m);msg=await ctx.bot.send_message(chat_id=chat.id,text=text,reply_markup=markup);m["mid"]=msg.message_id
        m["join_deadline"]=time.monotonic()+A.group.GROUP_JOIN_SECONDS
        baloot_arm(m,A.group.GROUP_JOIN_SECONDS)
        await A.group.announce_join(ctx.bot,chat.id,msg,"البلوت",A.uidname(user),"افتح البوت في الخاص واضغط /start، ثم اضغط «انضمام» خلال أربع دقائق.")
    except Exception:baloot_remove(m);raise
async def baloot_callback(up,ctx,parts):
    q,user,chat=up.callback_query,up.effective_user,up.effective_chat
    m=BALLOT_IDS.get(parts[2]) if len(parts)==5 else None
    if not m or not user or user.is_bot or not A.enabled(m["cid"]):return await q.answer("انتهى الدور أو المباراة.",show_alert=True)
    act=parts[4];private=chat.type==ChatType.PRIVATE
    if act=="stop":
        if not A.groupchat(chat) or chat.id!=m["cid"] or parts[3]!=m["id"]:return await q.answer("هذا الزر لمباراة أخرى.",show_alert=True)
        if user.id!=m["players"][0]:return await q.answer("إيقاف اللعبة لمن بدأها فقط.",show_alert=True)
        return await baloot_finish(m,"🃏 أوقف منشئ اللعبة المباراة؛ لا نقاط تصنيف.",query=q)
    if m["token"]!=parts[3]:return await q.answer("انتهى الدور.")
    if not private and (chat.id!=m["cid"] or q.message.message_id!=m["mid"]):return await q.answer("هذا الزر لمباراة أخرى.")
    if private and (chat.id!=user.id or not act.startswith("c")):return await q.answer("استخدم أزرار القروب.")
    if not await A.valid(ctx.bot,m["chat"],user):return await q.answer("أنت غير متاح للمشاركة.",show_alert=True)
    if BALLOT_IDS.get(m["id"]) is not m or m["token"]!=parts[3]:return await q.answer("انتهى الدور.")
    if act=="join" and m["phase"]=="lobby" and not private:
        if time.monotonic()>=m["join_deadline"]:return await q.answer("انتهت مهلة الانضمام.",show_alert=True)
        if user.id in m["players"]:return await q.answer("أنت منضم بالفعل.")
        if len(m["players"])>=4:return await q.answer("المقاعد ممتلئة.")
        try:await ctx.bot.send_message(chat_id=user.id,text="🃏 تم تجهيز الخاص لاستلام أوراق البلوت.")
        except Exception:return await q.answer("افتح البوت في الخاص واضغط /start أولًا.",show_alert=True)
        if BALLOT_IDS.get(m["id"]) is not m or m["phase"]!="lobby" or time.monotonic()>=m["join_deadline"] or user.id in m["players"] or len(m["players"])>=4:return await q.answer("تغيرت حالة المباراة.")
        m["players"].append(user.id);m["names"][user.id]=A.uidname(user)
        ready=len(m["players"])==4
        if ready:baloot_cancel_timer(m);deal_state(m)
        await q.answer("انضممت للمباراة.")
        if BALLOTS.get(m["cid"]) is not m:return
        if ready:return await baloot_show(m,"",True)
        if m["phase"]!="lobby":return
        text,markup=baloot_public(m);await baloot_edit(m,text,markup);return
    if user.id not in m["players"]:return await q.answer("المباراة للاعبين الأربعة.",show_alert=True)
    seat=m["players"].index(user.id)
    if act=="quit" and not private:
        if m["phase"]!="lobby" or seat==0:return await q.answer("إيقاف اللعبة لمن بدأها فقط.",show_alert=True)
        m["players"].remove(user.id);m["names"].pop(user.id,None)
        await q.answer("غادرت قائمة الانتظار.")
        if BALLOTS.get(m["cid"]) is m:
            text,k=baloot_public(m);return await baloot_edit(m,text,k)
        return
    if m["phase"]=="lobby" or seat!=m.get("turn"):return await q.answer("انتظر دورك.",show_alert=True)
    if m["phase"]=="bid" and not private:
        res=bid(m,seat,act)
        if res=="invalid":return await q.answer("اختيار غير صالح.")
        baloot_cancel_timer(m);await q.answer()
        if BALLOTS.get(m["cid"]) is not m:return
        if res=="redeal":
            m["dealer"]=(m["dealer"]+1)%4;deal_state(m);return await baloot_show(m,"مر الجميع؛ توزيع جديد.",True)
        return await baloot_show(m,"",res=="play")
    if m["phase"]=="play" and private and len(act)==3 and act[0]=="c" and act[1:].isdigit():
        c=(int(act[1]),int(act[2]));res=play_card(m,seat,c)
        if res=="invalid":return await q.answer("ورقة غير قانونية أو انتهى دورك.",show_alert=True)
        baloot_cancel_timer(m);await q.answer("تم لعب "+card_name(c))
        try:await q.edit_message_reply_markup(reply_markup=None)
        except Exception:pass
        if BALLOTS.get(m["cid"]) is not m:return
        if res!="hand":return await baloot_show(m)
        pts=hand_score(m);m["scores"]=[m["scores"][i]+pts[i] for i in range(2)]
        if max(m["scores"])>=152 and m["scores"][0]!=m["scores"][1]:
            winner=int(m["scores"][1]>m["scores"][0])
            for i,uid in enumerate(m["players"]):
                CORE["game_record"](m["cid"],f"baloot:{m['id']}",uid,m["names"][uid],"baloot",A.group.WIN_POINTS if i%2==winner else A.group.LOSS_POINTS,i%2==winner)
            return await baloot_finish(m,f"🏆 فاز الفريق {winner+1}: {seat_name(m,winner)} و{seat_name(m,winner+2)}\n{m['scores'][0]} — {m['scores'][1]}\n+3 نقاط ألعاب لكل فائز، و−1 لكل خاسر.")
        m["dealer"]=(m["dealer"]+1)%4;deal_state(m);m.pop("last_trick",None)
        return await baloot_show(m,f"نتيجة الجولة السابقة: {pts[0]} — {pts[1]}",True)
    await q.answer("العب من المكان المخصص لهذا الدور.",show_alert=True)
def disabled(cid):
    m=BALLOTS.get(cid)
    if m:baloot_remove(m)
    for k in list(SNAKES):
        if k[0]==cid:
            s=SNAKES.pop(k)
            if s.get("wait_task"):s["wait_task"].cancel()
    BOARDS.pop(cid,None)
    task=REFRESH.pop(cid,None)
    if task:task.cancel()
