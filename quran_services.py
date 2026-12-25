"""Quran service: the complete murattal Hafs recording by Maher Al Muaiqly.

Telegram-native audio uses the official source via URL and a private web player
is available for every surah, including large files above Telegram's URL limit.
No autoplay in groups, no audio files are copied or transformed on the host.
"""
import asyncio
import io
import logging
import os
import re
import time
import unicodedata
import uuid
import weakref
from telegram import InlineKeyboardButton as Button, InlineKeyboardMarkup as Markup, WebAppInfo
from telegram.constants import ChatType
from telegram.error import BadRequest, Forbidden, RetryAfter, TimedOut, NetworkError
from quran_catalog import BASE,SOURCE,RECITER,SURAH_DATA
import quran_web
import student_art

CORE=None;SERVICES=None
log=logging.getLogger("groupbot.quran")
BY_NUM={n:(name,size) for n,name,size in SURAH_DATA}
PAGE_SIZE=12
URL_LIMIT=20_000_000
VIEW_LOCKS=weakref.WeakValueDictionary()
ACTIVE=set();LAST_REQUEST={}
BANNER=None
DIGITS=str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹","01234567890123456789")
EXACT={"القران","قران","القران الكريم","قران كريم","قران الكريم","المصحف","المصحف الشريف","اذاعة القران","استماع القران","قران المعيقلي"}
def norm(text):
    s=str(text).translate(DIGITS).strip().lower()
    s="".join(c for c in unicodedata.normalize("NFKC",s) if unicodedata.category(c)!="Mn")
    s=s.translate(str.maketrans("أإآٱىة","اااايه")).replace("ـ","")
    return " ".join(s.split())
NAMES={norm(name):n for n,(name,_) in BY_NUM.items()}
for key,n in [("فاتحة",1),("الفاتحه",1),("بقره",2),("البقره",2),("ياسين",36),("يسين",36),("الرحمن",55),("الواقعه",56),("الملك",67),("الكهف",18),("الاخلاص",112),("تبارك",67),("براءه",9)]:
    NAMES[norm(key)]=n
def find_surah(text):
    s=norm(text)
    if s.startswith("سوره "):s=s[5:].strip()
    if s.isdigit():
        try:n=int(s)
        except ValueError:return None
        return n if 1<=n<=114 else None
    if s in NAMES:return NAMES[s]
    # Accept a precise name with or without the definite article.
    if "ال"+s in NAMES:return NAMES["ال"+s]
    return None
def db():return CORE["db"]
def install(core,services):
    global CORE,SERVICES
    CORE=core;SERVICES=services;quran_web.install(db())
    db().executescript("""
    CREATE TABLE IF NOT EXISTS tg_quran_views(id TEXT PRIMARY KEY,cid INTEGER NOT NULL,uid INTEGER NOT NULL,mid INTEGER NOT NULL,media INTEGER NOT NULL,last_used REAL NOT NULL);
    CREATE INDEX IF NOT EXISTS idx_quran_view_time ON tg_quran_views(last_used);
    CREATE TABLE IF NOT EXISTS tg_quran_audio(surah INTEGER PRIMARY KEY,file_id TEXT NOT NULL);
    """);db().commit()
    log.info("Quran service installed: %d surahs",len(SURAH_DATA))
def button(label,action):return Button(label,callback_data=action)
def allowed(up):
    c=up.effective_chat;u=up.effective_user
    if not c or not u or getattr(u,"is_bot",False):return False
    if c.type==ChatType.PRIVATE:return c.id==u.id
    return c.type in (ChatType.GROUP,ChatType.SUPERGROUP) and SERVICES.allowed(up)
def private(up):return up.effective_chat.type==ChatType.PRIVATE
def root_url():
    url=os.environ.get("RENDER_EXTERNAL_URL","https://telegram-group-bot-kfba.onrender.com").rstrip("/")
    return url if url.startswith("https://") else "https://telegram-group-bot-kfba.onrender.com"
def player_url(n=None):return root_url()+"/quran/"+("?surah="+str(n) if n else "")
def stream_button(label,n=None,is_private=False):
    if is_private:return Button(label,web_app=WebAppInfo(url=player_url(n)))
    return Button(label,url=player_url(n))
async def private_url(bot,n=None):
    user=getattr(bot,"username",None) or (await bot.get_me()).username
    return f"https://t.me/{user}?start=quran"+("_"+str(n) if n else "")
async def ack(q,*args,**kw):
    try:await q.answer(*args,**kw)
    except Exception:pass
def cb(v,act):return "svc:q:v:"+v["id"]+":"+act
def vlock(ident):
    lock=VIEW_LOCKS.get(ident)
    if lock is None:lock=asyncio.Lock();VIEW_LOCKS[ident]=lock
    return lock
def get_view(ident,cid,mid=None):
    sql="SELECT id,cid,uid,mid,media,last_used FROM tg_quran_views WHERE id=? AND cid=?";args=(ident,cid)
    if mid is not None:sql+=" AND mid=?";args+=(mid,)
    row=db().execute(sql,args).fetchone()
    return dict(zip(("id","cid","uid","mid","media","last_used"),row)) if row else None
def save_view(v):
    db().execute("INSERT INTO tg_quran_views VALUES(?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET last_used=excluded.last_used",(v["id"],v["cid"],v["uid"],v["mid"],v["media"],time.time()));db().commit()
def new_view(up):return dict(id=uuid.uuid4().hex[:12],cid=up.effective_chat.id,uid=up.effective_user.id,mid=0,media=0,last_used=time.time())
def valid(n):return type(n) is int and 1<=n<=114
def set_last(uid,n):quran_web.save_last(db(),uid,n)
def read_last(uid):return quran_web.read_last(db(),uid)
def banner_bytes():
    global BANNER
    if BANNER is None:
        im,draw=student_art.frame(1080,470,student_art.DARK_GREEN)
        draw.rounded_rectangle((58,54,1022,382),radius=24,fill=student_art.DARK_GREEN)
        student_art.fit(draw,"بسم الله الرحمن الرحيم",(70,65,1010,133),39,"#F3D995")
        student_art.fit(draw,"القرآن الكريم",(70,145,1010,251),70,"#FFFFFF")
        student_art.fit(draw,"بصوت الشيخ ماهر المعيقلي",(70,260,1010,322),41,"#F3D995")
        student_art.fit(draw,"حفص عن عاصم   |   المصحف المرتل",(70,326,1010,372),29,"#FFFFFF")
        student_art.fit(draw,"١١٤ سورة كاملة",(70,392,1010,445),34,student_art.DARK_GREEN)
        BANNER=student_art.output(im,"quran.jpg","JPEG").getvalue()
    return BANNER
async def panel(up,ctx,v,page=0,n=None):
    private_chat=private(up)
    if n is None:
        pages=(114+PAGE_SIZE-1)//PAGE_SIZE;page=max(0,min(pages-1,page))
        items=SURAH_DATA[page*PAGE_SIZE:(page+1)*PAGE_SIZE]
        buttons=[button(f"{i}. {name}",cb(v,"s"+str(i))) for i,name,_ in items]
        rows=[buttons[i:i+2] for i in range(0,len(buttons),2)]
        nav=[]
        if page>0:nav.append(button("⬅️ السابق",cb(v,"p"+str(page-1))))
        nav.append(button(f"{page+1} / {pages}",cb(v,"noop")))
        if page<pages-1:nav.append(button("التالي ➡️",cb(v,"p"+str(page+1))))
        rows.append(nav)
        rows.append([button("🔎 بحث عن سورة",cb(v,"search")),button("🔖 آخر سورة",cb(v,"last"))])
        rows.append([stream_button("🎧 فتح مشغل القرآن الكامل",is_private=private_chat)])
        if not private_chat:rows.append([Button("🔒 المشغل الخاص وحفظ آخر سورة",url=await private_url(ctx.bot))])
        text="📖 القرآن الكريم | الشيخ ماهر المعيقلي\nحفص عن عاصم - مرتل\n\nاختر سورة من القائمة، أو اكتب /quran ثم اسم السورة أو رقمها."
    else:
        name,size=BY_NUM[n]
        text=f"📖 سورة {name}\nالشيخ ماهر المعيقلي | حفص عن عاصم\nالسورة {n} من 114"
        rows=[]
        if size<=URL_LIMIT or db().execute("SELECT 1 FROM tg_quran_audio WHERE surah=?",(n,)).fetchone():
            rows.append([button("🔊 إرسال السورة صوتيًا",cb(v,"a"+str(n)))])
        else:text+="\n\nالسورة طويلة؛ استمع إليها كاملة من مشغل البث المباشر."
        rows.append([stream_button("▶️ تشغيل السورة كاملة",n,is_private=private_chat)])
        nav=[]
        if n>1:nav.append(button("⬅️ "+BY_NUM[n-1][0],cb(v,"s"+str(n-1))))
        if n<114:nav.append(button(BY_NUM[n+1][0]+" ➡️",cb(v,"s"+str(n+1))))
        if nav:rows.append(nav)
        rows.append([button("📚 جميع السور",cb(v,"p"+str((n-1)//PAGE_SIZE))),button("🔎 بحث",cb(v,"search"))])
        if not private_chat:rows.append([Button("🔒 فتح المشغل الخاص",url=await private_url(ctx.bot,n))])
    return text,Markup(rows)
async def show(up,ctx,view=None,page=0,n=None):
    if n is not None and not valid(n):return
    v=view or new_view(up)
    if n:set_last(up.effective_user.id,n)
    text,mk=await panel(up,ctx,v,page,n)
    if view:
        try:
            if v["media"]:await ctx.bot.edit_message_caption(chat_id=v["cid"],message_id=v["mid"],caption=text,reply_markup=mk)
            else:await ctx.bot.edit_message_text(chat_id=v["cid"],message_id=v["mid"],text=text,reply_markup=mk)
            save_view(v);return v
        except BadRequest as exc:
            if "not modified" in str(exc).lower():save_view(v);return v
        except Forbidden:return
        v=new_view(up);text,mk=await panel(up,ctx,v,page,n)
    try:
        raw=await asyncio.to_thread(banner_bytes);photo=io.BytesIO(raw);photo.name="quran.jpg"
        msg=await ctx.bot.send_photo(chat_id=v["cid"],photo=photo,caption=text,reply_markup=mk)
        v["media"]=1
    except (BadRequest,Forbidden,RuntimeError):
        msg=await ctx.bot.send_message(chat_id=v["cid"],text=text,reply_markup=mk);v["media"]=0
    v["mid"]=msg.message_id;save_view(v);return v
async def fallback(up,ctx,n):
    name,_=BY_NUM[n]
    rows=[[stream_button("▶️ استماع كامل لسورة "+name,n,private(up))],
          [Button("المصدر: MP3Quran",url=quran_web.audio_url(n))]]
    if not private(up):rows.append([Button("🔒 فتح المشغل الخاص",url=await private_url(ctx.bot,n))])
    await ctx.bot.send_message(chat_id=up.effective_chat.id,text=f"📖 سورة {name} — الشيخ ماهر المعيقلي\nاستمع إلى التسجيل كاملاً من المشغل المباشر، دون تقطيع.",reply_markup=Markup(rows))
async def send_audio(up,ctx,n):
    cid=up.effective_chat.id
    if not allowed(up):return
    name,size=BY_NUM[n];set_last(up.effective_user.id,n)
    row=db().execute("SELECT file_id FROM tg_quran_audio WHERE surah=?",(n,)).fetchone()
    source=quran_web.audio_url(n)
    mk=Markup([[stream_button("🎧 المشغل الكامل",n,private(up))],[button("📖 جميع السور","svc:q:menu")]])
    if size>URL_LIMIT and not row:return await fallback(up,ctx,n)
    candidates=[row[0],source] if row and size<=URL_LIMIT else ([row[0]] if row else [source])
    for audio in candidates:
        try:
            msg=await ctx.bot.send_audio(chat_id=cid,audio=audio,title="سورة "+name,performer="الشيخ ماهر المعيقلي",
                caption="📖 سورة "+name+"\nحفص عن عاصم - مرتل | المصدر: MP3Quran",reply_markup=mk,read_timeout=45,write_timeout=20,connect_timeout=10)
            fid=getattr(getattr(msg,"audio",None),"file_id",None)
            if fid:
                db().execute("INSERT INTO tg_quran_audio VALUES(?,?) ON CONFLICT(surah) DO UPDATE SET file_id=excluded.file_id",(n,fid));db().commit()
            return
        except BadRequest:
            if row and audio==row[0]:
                db().execute("DELETE FROM tg_quran_audio WHERE surah=?",(n,));db().commit()
            continue
        except Forbidden:return
        except RetryAfter:
            return
        except (TimedOut,NetworkError):
            # A timeout may have delivered the file; offer streaming without re-sending it.
            break
    return await fallback(up,ctx,n)
async def play_request(up,ctx,n):
    q=up.callback_query;cid=up.effective_chat.id
    now=time.monotonic()
    # Avoid repeated group audio spam without blocking the public browsing UI.
    if cid in ACTIVE or now-LAST_REQUEST.get(cid,-1000)<4:
        if q:await ack(q,"انتظر قليلًا قبل إرسال تلاوة أخرى.",show_alert=True)
        return
    if q:await ack(q,"جارٍ تجهيز التلاوة…")
    LAST_REQUEST[cid]=now;ACTIVE.add(cid)
    for k,t in list(LAST_REQUEST.items()):
        if now-t>300:LAST_REQUEST.pop(k,None)
    async def work():
        try:await send_audio(up,ctx,n)
        except (BadRequest,Forbidden,RetryAfter,NetworkError):pass
        except Exception as exc:log.warning("Quran audio request failed: %s",type(exc).__name__)
        finally:ACTIVE.discard(cid)
    app=getattr(ctx,"application",None)
    if app is not None:app.create_task(work(),update=up)
    else:await work()
async def command(up,ctx,n=None):
    if up.effective_chat.type in (ChatType.GROUP,ChatType.SUPERGROUP):CORE["register_group"](up.effective_chat,up.effective_user)
    if not allowed(up):return
    args=getattr(ctx,"args",[]) or []
    if n is None and args:
        raw=" ".join(args)
        n=find_surah(raw)
        if n is None and not raw.startswith("quran"):
            await ctx.bot.send_message(chat_id=up.effective_chat.id,text="لم أجد السورة. يمكنك البحث باسمها أو رقمها من 1 إلى 114، مثل /quran الكهف.")
    return await show(up,ctx,n=n)
def text_intent(text):
    s=norm(text)
    if s in EXACT:return (True,None)
    for prefix in ("القران ","قران ","سوره "):
        if s.startswith(prefix):
            n=find_surah(s[len(prefix):])
            if n:return (True,n)
    return (False,None)
async def handle_text(up,ctx):
    if not up.effective_message:return False
    yes,n=text_intent(up.effective_message.text or "")
    if not yes:return False
    if up.effective_chat.type in (ChatType.GROUP,ChatType.SUPERGROUP):CORE["register_group"](up.effective_chat,up.effective_user)
    if allowed(up):await show(up,ctx,n=n)
    return True
async def callback(up,ctx):
    q=up.callback_query
    if not allowed(up):return await ack(q,"الخدمة غير متاحة حاليًا.",show_alert=True)
    parts=(q.data or "").split(":")
    if parts==["svc","q","menu"]:
        await ack(q);return await show(up,ctx)
    if len(parts)!=5 or parts[:3]!=["svc","q","v"] or not q.message:return await ack(q,"زر غير صالح.")
    vid,act=parts[3:]
    v=get_view(vid,up.effective_chat.id,q.message.message_id)
    if not v:return await ack(q,"اللوحة قديمة. افتح القرآن من /quran.",show_alert=True)
    if act=="noop":return await ack(q)
    if act=="search":return await ack(q,"اكتب /quran ثم اسم السورة أو رقمها. مثال: /quran الكهف أو /quran 18",show_alert=True)
    if act.startswith("a") and act[1:].isdigit():
        n=int(act[1:])
        if valid(n):return await play_request(up,ctx,n)
        return await ack(q,"رقم غير صالح.")
    if act=="last":
        n=read_last(up.effective_user.id)
        if not n:return await ack(q,"لم تختر سورة بعد.",show_alert=True)
        await ack(q,"آخر سورة اخترتها")
        async with vlock(vid):return await show(up,ctx,v if up.effective_user.id==v["uid"] else None,n=n)
    if act.startswith("s") and act[1:].isdigit() and valid(int(act[1:])):
        n=int(act[1:]);await ack(q)
        async with vlock(vid):return await show(up,ctx,v if up.effective_user.id==v["uid"] else None,n=n)
    if act.startswith("p") and act[1:].isdigit() and 0<=int(act[1:])<10:
        await ack(q)
        async with vlock(vid):return await show(up,ctx,v if up.effective_user.id==v["uid"] else None,page=int(act[1:]))
    return await ack(q,"زر غير صالح.")
