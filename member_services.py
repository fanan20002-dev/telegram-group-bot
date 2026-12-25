"""Public Saudi clock, combined Gregorian/Umm al-Qura calendar and adhkar.

No network calendar service or new dependencies. Month-start data was generated
from ICU 78.3's islamic-umalqura calendar (Arabic Saudi civil calendar); the finite
range is intentional. All view state is isolated by chat, message and member.
"""
import asyncio
import bisect
import calendar
import logging
import re
import time
import uuid
import weakref
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ChatType
from telegram.error import BadRequest, Forbidden, RetryAfter

log = logging.getLogger("groupbot.member_services")
CORE = None
RIYADH = ZoneInfo("Asia/Riyadh")
G_MONTHS = ("يناير","فبراير","مارس","أبريل","مايو","يونيو","يوليو","أغسطس","سبتمبر","أكتوبر","نوفمبر","ديسمبر")
H_MONTHS = ("محرم","صفر","ربيع الأول","ربيع الآخر","جمادى الأولى","جمادى الآخرة","رجب","شعبان","رمضان","شوال","ذو القعدة","ذو الحجة")
WEEKDAYS = ("الاثنين","الثلاثاء","الأربعاء","الخميس","الجمعة","السبت","الأحد")
WEEK_HEADERS = ("أحد","اثن","ثلا","أرب","خمي","جمع","سبت")
AR = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
HIJRI_FIRST_YEAR=1343
HIJRI_LAST_YEAR=1500
HIJRI_FIRST_GREGORIAN=date.fromisoformat("1924-08-02")
HIJRI_MONTH_LENGTHS=(
    "1001010101101010110010101011101001001011110100100101110110010010110111001001011011010101010011011010"
    "1010010110110101001010111010010101011011010010011011011001010101011100101001011101010100101101101010"
    "0011011101010010101101100101010101101010101010101011010100101011110010010101110101001010110110100101"
    "0101110010101010110101101001010101110100101010111001010010111010101001011011010100101011011010100101"
    "0111010100100111011010001011011101000101101101010101010101011010100101011011010010011101101001001101"
    "1101001001101110100100110110101010101010110101010100110110110010010111010101001011011010100101011011"
    "0100101010111010010101011011010010011011011001001011011100010101101101001010101101011010010101011101"
    "0010010111101001001011101100100101101101010010101110100110010110101101001010101110101001001111010100"
    "1001110110100100110110110010101010111001010010111010101001011011010100101011101010010101101100101010"
    "1011010101010101010111000100101111010010001111011001000111011010100101011011010010101011010110100101"
    "0110110100101011011010010011101101001001101101100101010101101010100101110101010010110110101001010110"
    "1100101010101101010101010101101100101001101110010010101110101001010111010100101011011010010101011010"
    "1010101010110101100101010111010010010111011001001011101010100101101101010010101101101010010101101110"
    "0100110110110010010110110101001010110110101001011010110100101010111010010010111101001001011101100100"
    "1011011010100101011010101100101011010110010101011101010010011101101001001101110100010110110110010101"
    "0101101010100101101101010010110110101001010110110100101011010101100101010110110010100110111001001010"
    "1110101001001111010100101011011010010101011010101010101010110101010010111101001001011101100100101110"
    "1010100101101101010010101101101010010101101101001010101110100101010110110010100110110101010011010110"
    "101010010111010101000111011010010011011101001001101101010101010101101010101001101011010100101011"
)
_HSTART = [HIJRI_FIRST_GREGORIAN.toordinal()]
for bit in HIJRI_MONTH_LENGTHS:
    _HSTART.append(_HSTART[-1] + (30 if bit == "1" else 29))
MIN_DATE = date.fromordinal(_HSTART[0])
MAX_DATE = date.fromordinal(_HSTART[-1]-1)
MAX_CLOCKS_PER_GROUP = 3
MAX_CALENDARS_PER_GROUP = 20
LOCKS = weakref.WeakValueDictionary()
KINDS = ("clock","calendar","morning","evening")
COMMANDS = {"time":"clock","date":"clock","calendar":"calendar","adhkar":"morning","morning":"morning","evening":"evening"}
AR_COMMANDS = {
    "الوقت":"clock","وقت":"clock","الساعة":"clock","الساعه":"clock","كم الساعة":"clock","كم الساعه":"clock",
    "كم الوقت":"clock","التاريخ":"clock","تاريخ":"clock","تاريخ اليوم":"clock","الوقت والتاريخ":"clock",
    "الساعة والتاريخ":"clock","التقويم":"calendar","تقويم":"calendar","التقويم الهجري":"calendar","التقويم الميلادي":"calendar",
    "أذكار الصباح":"morning","اذكار الصباح":"morning","اذكار صباح":"morning","أذكار صباح":"morning",
    "أذكار المساء":"evening","اذكار المساء":"evening","اذكار مساء":"evening","أذكار مساء":"evening",
    "الأذكار":"morning","الاذكار":"morning"
}
def ar(n):return str(n).translate(AR)
def hijri(d):
    i=bisect.bisect_right(_HSTART,d.toordinal())-1
    if i<0 or i>=len(HIJRI_MONTH_LENGTHS):raise ValueError("outside Umm al-Qura table")
    return HIJRI_FIRST_YEAR+i//12,i%12+1,d.toordinal()-_HSTART[i]+1
def gregorian(y,m,d=1):
    i=(y-HIJRI_FIRST_YEAR)*12+m-1
    if not 1<=m<=12 or not 0<=i<len(HIJRI_MONTH_LENGTHS):raise ValueError("outside Umm al-Qura table")
    if not 1<=d<=_HSTART[i+1]-_HSTART[i]:raise ValueError("invalid Hijri day")
    return date.fromordinal(_HSTART[i]+d-1)
def now_riyadh():return datetime.now(RIYADH)
def time_text(at):
    at=at.astimezone(RIYADH)
    return f"{at.hour%12 or 12:02d}:{at.minute:02d} {'صباحًا' if at.hour<12 else 'مساءً'}"
def hijri_text(d):
    try:
        y,m,n=hijri(d);return f"{ar(n)} {H_MONTHS[m-1]} {ar(y)} هـ"
    except ValueError:return "خارج نطاق تقويم أم القرى"
def gregorian_text(d):return f"{d.day} {G_MONTHS[d.month-1]} {d.year} م"
def full_date(d):
    return f"{WEEKDAYS[d.weekday()]}\n📅 {gregorian_text(d)}\n🌙 {hijri_text(d)}"
def period(anchor,basis):
    if basis=="h":
        y,m,_=hijri(anchor);i=(y-HIJRI_FIRST_YEAR)*12+m-1
        return date.fromordinal(_HSTART[i]),date.fromordinal(_HSTART[i+1]-1)
    return anchor.replace(day=1),anchor.replace(day=calendar.monthrange(anchor.year,anchor.month)[1])
def month_anchor(anchor,basis,direction):
    first,last=period(anchor,basis)
    candidate=first-timedelta(days=1) if direction<0 else last+timedelta(days=1)
    if not MIN_DATE<=candidate<=MAX_DATE:return None
    return candidate
def month_names(first,last,basis):
    names=[]
    for offset in range((last-first).days+1):
        d=first+timedelta(days=offset)
        if basis=="h":
            if not MIN_DATE<=d<=MAX_DATE:continue
            y,m,_=hijri(d);label=f"{H_MONTHS[m-1]} {ar(y)} هـ"
        else:label=f"{G_MONTHS[d.month-1]} {d.year} م"
        if not names or names[-1]!=label:names.append(label)
    return " / ".join(names) or "خارج النطاق"

def db():return CORE["db"]
def install(g):
    global CORE
    CORE=g
    db().executescript("""
    CREATE TABLE IF NOT EXISTS tg_member_services_views(
        id TEXT PRIMARY KEY, chat_id INTEGER NOT NULL, message_id INTEGER NOT NULL,
        owner_id INTEGER NOT NULL, kind TEXT NOT NULL, basis TEXT NOT NULL DEFAULT 'g',
        anchor TEXT NOT NULL, follow_today INTEGER NOT NULL DEFAULT 1,
        live INTEGER NOT NULL DEFAULT 0, last_key TEXT NOT NULL DEFAULT '',
        last_used REAL NOT NULL, retry_at REAL NOT NULL DEFAULT 0
    );
    CREATE INDEX IF NOT EXISTS idx_member_services_live ON tg_member_services_views(live,chat_id,kind);
    CREATE INDEX IF NOT EXISTS idx_member_services_owner ON tg_member_services_views(chat_id,owner_id,kind);
    """)
    db().commit()

COLS=("id","chat_id","message_id","owner_id","kind","basis","anchor","follow_today","live","last_key","last_used","retry_at")
SELECT="SELECT "+",".join(COLS)+" FROM tg_member_services_views"
def rowdict(row):return dict(zip(COLS,row)) if row else None
def get_view(ident,cid,mid=None):
    if mid is not None:return rowdict(db().execute(SELECT+" WHERE id=? AND chat_id=? AND message_id=?",(ident,cid,mid)).fetchone())
    return rowdict(db().execute(SELECT+" WHERE id=? AND chat_id=?",(ident,cid)).fetchone())
def save(v,activate=False):
    db().execute("""INSERT INTO tg_member_services_views(id,chat_id,message_id,owner_id,kind,basis,anchor,follow_today,live,last_key,last_used,retry_at)
    VALUES(?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET kind=excluded.kind,basis=excluded.basis,anchor=excluded.anchor,
        follow_today=excluded.follow_today,live=excluded.live,last_key=excluded.last_key,last_used=excluded.last_used,retry_at=excluded.retry_at""",
        tuple(v[k] for k in COLS))
    if activate and v["live"]:
        # One live view per owner/type; only a few simultaneously editable clocks
        # and calendars per group, independent of the game enable/disable setting.
        db().execute("UPDATE tg_member_services_views SET live=0 WHERE chat_id=? AND owner_id=? AND kind=? AND id<>?",
            (v["chat_id"],v["owner_id"],v["kind"],v["id"]))
        limit=MAX_CLOCKS_PER_GROUP if v["kind"]=="clock" else MAX_CALENDARS_PER_GROUP
        db().execute("""UPDATE tg_member_services_views SET live=0 WHERE id IN
            (SELECT id FROM tg_member_services_views WHERE chat_id=? AND kind=? AND live=1
             ORDER BY last_used DESC,id DESC LIMIT -1 OFFSET ?)""",(v["chat_id"],v["kind"],limit))
    db().commit()
def lock(ident):
    item=LOCKS.get(ident)
    if item is None:
        item=asyncio.Lock();LOCKS[ident]=item
    return item
def groupchat(chat):return bool(chat and chat.type in (ChatType.GROUP,ChatType.SUPERGROUP))
def active(cid):
    # Respect disabled groups and chat-wide protection, not the games toggle.
    return bool(CORE["game_group_row"](cid) and not CORE["chat_text_lock_enabled"](cid))
def allowed(up):
    return groupchat(up.effective_chat) and up.effective_user and not up.effective_user.is_bot and active(up.effective_chat.id)
def btn(text,data):return InlineKeyboardButton(text,callback_data=data)
def kb(rows):return InlineKeyboardMarkup(rows)
def public_rows():
    return [[btn("🕰️ الساعة الرقمية","svc:open:clock"),btn("📅 التقويم الهجري والميلادي","svc:open:calendar")],
            [btn("☀️ أذكار الصباح","svc:open:morning"),btn("🌙 أذكار المساء","svc:open:evening")]]
def cb(v,act):return f"svc:v:{v['id']}:{act}"
def nav(v):
    buttons={"clock":"🕰️ الساعة","calendar":"📅 التقويم","morning":"☀️ أذكار الصباح","evening":"🌙 أذكار المساء"}
    rows=[]
    for keys in (("clock","calendar"),("morning","evening")):
        row=[btn(buttons[k],cb(v,k)) for k in keys if k!=v["kind"]]
        if row:rows.append(row)
    rows.append([btn("🔄 تحديث",cb(v,"refresh")),btn("⬅️ الخدمات / إغلاق",cb(v,"close"))])
    return rows

# A selection of supplications from the Qur'an and established hadith collections.
# Sources are printed with each item; no automatic publication is scheduled.
SURAHS=(
    "سورة الإخلاص\nبسم الله الرحمن الرحيم\nقل هو الله أحد ۝ الله الصمد ۝ لم يلد ولم يولد ۝ ولم يكن له كفوا أحد.",
    "سورة الفلق\nبسم الله الرحمن الرحيم\nقل أعوذ برب الفلق ۝ من شر ما خلق ۝ ومن شر غاسق إذا وقب ۝ ومن شر النفاثات في العقد ۝ ومن شر حاسد إذا حسد.",
    "سورة الناس\nبسم الله الرحمن الرحيم\nقل أعوذ برب الناس ۝ ملك الناس ۝ إله الناس ۝ من شر الوسواس الخناس ۝ الذي يوسوس في صدور الناس ۝ من الجنة والناس."
)
AYAT_KURSI="الله لا إله إلا هو الحي القيوم لا تأخذه سنة ولا نوم له ما في السماوات وما في الأرض من ذا الذي يشفع عنده إلا بإذنه يعلم ما بين أيديهم وما خلفهم ولا يحيطون بشيء من علمه إلا بما شاء وسع كرسيه السماوات والأرض ولا يؤوده حفظهما وهو العلي العظيم."
SAYYID="اللهم أنت ربي لا إله إلا أنت، خلقتني وأنا عبدك، وأنا على عهدك ووعدك ما استطعت، أعوذ بك من شر ما صنعت، أبوء لك بنعمتك علي، وأبوء لك بذنبي، فاغفر لي، فإنه لا يغفر الذنوب إلا أنت."
def adhkar(kind):
    morning=kind=="morning"
    title="☀️ أذكار الصباح" if morning else "🌙 أذكار المساء"
    opening=("أصبحنا وأصبح الملك لله، والحمد لله، لا إله إلا الله وحده لا شريك له، له الملك وله الحمد وهو على كل شيء قدير. رب أسألك خير ما في هذا اليوم وخير ما بعده، وأعوذ بك من شر ما في هذا اليوم وشر ما بعده. رب أعوذ بك من الكسل وسوء الكبر، رب أعوذ بك من عذاب في النار وعذاب في القبر."
        if morning else "أمسينا وأمسى الملك لله، والحمد لله، لا إله إلا الله وحده لا شريك له، له الملك وله الحمد وهو على كل شيء قدير. رب أسألك خير ما في هذه الليلة وخير ما بعدها، وأعوذ بك من شر ما في هذه الليلة وشر ما بعدها. رب أعوذ بك من الكسل وسوء الكبر، رب أعوذ بك من عذاب في النار وعذاب في القبر.")
    items=[
      "📖 آية الكرسي (البقرة: 255)\n"+AYAT_KURSI,
      "📖 الإخلاص والمعوذتان — كل سورة ثلاث مرات\n"+"\n\n".join(SURAHS)+"\n(أبو داود 5082، الترمذي 3575)",
      "🤲 ذكر "+("الصباح" if morning else "المساء")+"\n"+opening+"\n(مسلم 2723)",
      "🤲 "+("اللهم بك أصبحنا، وبك أمسينا، وبك نحيا، وبك نموت، وإليك النشور." if morning else "اللهم بك أمسينا، وبك أصبحنا، وبك نحيا، وبك نموت، وإليك المصير.")+"\n(الترمذي 3391)",
      "🤲 سيد الاستغفار\n"+SAYYID+"\n(البخاري 6306)",
      "🔹 ثلاث مرات\nبسم الله الذي لا يضر مع اسمه شيء في الأرض ولا في السماء وهو السميع العليم.\n(أبو داود 5088، الترمذي 3388)",
      "🔹 مائة مرة\nسبحان الله وبحمده.\n(مسلم 2692)"
    ]
    return title+"\n━━━━━━━━━━━━━━\nمختارات من الأذكار المأثورة\n\n"+"\n\n".join(items)
def render_key(v,at):
    at=at.astimezone(RIYADH)
    return at.strftime("%Y-%m-%d %H:%M") if v["kind"]=="clock" else at.date().isoformat() if v["kind"]=="calendar" else ""
def render(v,at=None):
    at=(at or now_riyadh()).astimezone(RIYADH);today=at.date()
    if v["kind"]=="clock":
        text=f"🕰️ الساعة الرقمية | توقيت السعودية 🇸🇦\n━━━━━━━━━━━━━━\n\n{time_text(at)}\n\n{full_date(today)}\n\nيتجدد الوقت كل دقيقة في آخر {MAX_CLOCKS_PER_GROUP} لوحات وقت نشطة بالقروب. اضغط تحديث لإعادة تنشيط اللوحة."
        return text,kb(nav(v))
    if v["kind"] in ("morning","evening"):return adhkar(v["kind"]),kb(nav(v))
    anchor=today if v["follow_today"] else date.fromisoformat(v["anchor"])
    anchor=max(MIN_DATE,min(MAX_DATE,anchor))
    basis=v["basis"];first,last=period(anchor,basis)
    text=(f"📅 التقويم الهجري والميلادي\n━━━━━━━━━━━━━━\n"
          f"📅 {month_names(first,last,'g')}\n🌙 {month_names(first,last,'h')}\n\n"
          f"اليوم: {full_date(today)}\n\n"
          "كل خانة: الميلادي (123) · الهجري (١٢٣)\n★ اليوم الحالي | اضغط أي تاريخ لعرضه كاملاً.\n"
          f"التصفح بالشهر {'الميلادي' if basis=='g' else 'الهجري'}؛ وفق تقويم أم القرى.\n"
          f"آخر {MAX_CALENDARS_PER_GROUP} لوحة تقويم نشطة تتحدث عند تغير اليوم؛ اضغط تحديث لإعادة تنشيط لوحتك.")
    rows=[[btn(w,cb(v,"noop")) for w in WEEK_HEADERS]]
    days=[None]*((first.weekday()+1)%7)+[first+timedelta(days=i) for i in range((last-first).days+1)]
    days += [None]*((-len(days))%7)
    for j in range(0,len(days),7):
        row=[]
        for d in days[j:j+7]:
            if d is None:row.append(btn("·",cb(v,"noop")));continue
            try:hd=ar(hijri(d)[2])
            except ValueError:hd="—"
            # Western and Arabic-Indic digits distinguish the two calendars.
            shown=("★" if d==today else "")+f"{d.day}·{hd}"
            row.append(btn(shown,cb(v,"d"+d.strftime("%Y%m%d"))))
        rows.append(row)
    rows.append([btn("⬅️ السابق",cb(v,"prev")),btn("📍 اليوم",cb(v,"today")),btn("التالي ➡️",cb(v,"next"))])
    rows.append([btn("🌙 التنقل بالشهر الهجري" if basis=="g" else "📅 التنقل بالشهر الميلادي",cb(v,"switch"))])
    rows+=nav(v)
    return text,kb(rows)
def new_view(cid,uid,kind,at=None):
    at=at or now_riyadh()
    return {"id":uuid.uuid4().hex[:16],"chat_id":cid,"message_id":0,"owner_id":uid,"kind":kind,"basis":"g",
            "anchor":at.astimezone(RIYADH).date().isoformat(),"follow_today":1,"live":int(kind in ("clock","calendar")),
            "last_key":"","last_used":time.time(),"retry_at":0}
def apply(v,action,at):
    today=at.astimezone(RIYADH).date()
    if action in KINDS:
        v["kind"]=action
        if action=="calendar":v.update(anchor=today.isoformat(),follow_today=1)
    elif action=="close":v["live"]=0;return True
    elif action=="refresh":pass
    elif v["kind"]=="calendar":
        anchor=today if v["follow_today"] else date.fromisoformat(v["anchor"])
        anchor=max(MIN_DATE,min(MAX_DATE,anchor))
        if action=="today":v.update(anchor=today.isoformat(),follow_today=1)
        elif action=="switch":v.update(basis="h" if v["basis"]=="g" else "g",anchor=anchor.isoformat())
        elif action in ("prev","next"):
            target=month_anchor(anchor,v["basis"],-1 if action=="prev" else 1)
            if target is None:return False
            # Returning to the actual current month resumes daily auto-follow.
            v.update(anchor=target.isoformat(),follow_today=int(period(target,v["basis"])[0]==period(max(MIN_DATE,min(MAX_DATE,today)),v["basis"])[0]))
        else:return False
    else:return False
    v.update(live=int(v["kind"] in ("clock","calendar")),last_used=time.time(),retry_at=0)
    return True
async def send_view(bot,v):
    at=now_riyadh();text,markup=render(v,at)
    msg=await bot.send_message(chat_id=v["chat_id"],text=text,reply_markup=markup)
    v.update(message_id=msg.message_id,last_key=render_key(v,at))
    save(v,activate=True)
    return v
async def open_view(up,ctx,kind):
    return await send_view(ctx.bot,new_view(up.effective_chat.id,up.effective_user.id,kind))
async def ack(q,*args,**kw):
    try:await q.answer(*args,**kw)
    except Exception:pass
async def command(up,ctx):
    if not groupchat(up.effective_chat):
        if up.effective_message:await up.effective_message.reply_text("الخدمة متاحة داخل القروبات.")
        return
    CORE["register_group"](up.effective_chat,up.effective_user)
    if not allowed(up):return
    cmd=up.effective_message.text.split()[0].split("@")[0].lstrip("/").lower()
    if cmd in COMMANDS:return await open_view(up,ctx,COMMANDS[cmd])
async def handle_text(up,ctx):
    msg=up.effective_message
    if not msg or not groupchat(up.effective_chat) or not up.effective_user or up.effective_user.is_bot:return False
    if getattr(up,"edited_message",None) or getattr(msg,"reply_to_message",None):return False
    text=re.sub(r"[؟?!،,.]+$","",(msg.text or "").strip()).strip()
    kind=AR_COMMANDS.get(text)
    if not kind:return False
    CORE["register_group"](up.effective_chat,up.effective_user)
    if allowed(up):await open_view(up,ctx,kind)
    return True
async def edit_view(bot,v,at,activate=False):
    text,markup=render(v,at)
    try:
        await bot.edit_message_text(chat_id=v["chat_id"],message_id=v["message_id"],text=text,reply_markup=markup)
    except BadRequest as exc:
        if "not modified" not in str(exc).lower():raise
    v.update(last_key=render_key(v,at),retry_at=0)
    save(v,activate=activate)
async def callback(up,ctx):
    q=up.callback_query;chat=up.effective_chat;user=up.effective_user
    if not allowed(up):return await ack(q,"الخدمة غير متاحة حاليًا.",show_alert=True)
    parts=(q.data or "").split(":")
    if len(parts)==3 and parts[1]=="open" and parts[2] in KINDS:
        await ack(q);return await open_view(up,ctx,parts[2])
    if len(parts)!=4 or parts[1]!="v" or not q.message:return await ack(q,"زر غير صالح.")
    ident,action=parts[2],parts[3]
    v=get_view(ident,chat.id,q.message.message_id)
    if not v:return await ack(q,"اللوحة قديمة. افتح الخدمة من /start.",show_alert=True)
    if action=="noop":return await ack(q)
    if re.fullmatch(r"d\d{8}",action):
        try:d=datetime.strptime(action[1:],"%Y%m%d").date()
        except ValueError:return await ack(q,"تاريخ غير صالح.")
        return await ack(q,full_date(d),show_alert=True)
    if user.id!=v["owner_id"]:
        if action=="close":return await ack(q,"إغلاق اللوحة لمن فتحها فقط.",show_alert=True)
        # A second member receives their own copy instead of modifying the first.
        new=new_view(chat.id,user.id,v["kind"]);new.update(basis=v["basis"],anchor=v["anchor"],follow_today=v["follow_today"])
        if not apply(new,action,now_riyadh()):return await ack(q,"لا يوجد شهر آخر ضمن نطاق التقويم.",show_alert=True)
        await ack(q,"فتحت لك لوحة مستقلة.");return await send_view(ctx.bot,new)
    async with lock(ident):
        v=get_view(ident,chat.id,q.message.message_id)
        if not v or not active(chat.id):return await ack(q,"اللوحة غير متاحة.")
        at=now_riyadh()
        if action=="close":
            v.update(live=0,last_used=time.time());save(v)
            await ack(q)
            try:await ctx.bot.edit_message_text(chat_id=chat.id,message_id=v["message_id"],text="📚 خدمات الوقت والتقويم والأذكار",reply_markup=kb(public_rows()+[[btn("⬅️ مركز الأعضاء","public:back")]]))
            except BadRequest:pass
            return
        if not apply(v,action,at):return await ack(q,"لا يوجد شهر آخر ضمن نطاق التقويم.",show_alert=True)
        await ack(q)
        try:await edit_view(ctx.bot,v,at,activate=True)
        except BadRequest:
            v.update(live=0);save(v)
            replacement=new_view(chat.id,user.id,v["kind"],at)
            replacement.update(basis=v["basis"],anchor=v["anchor"],follow_today=v["follow_today"])
            await send_view(ctx.bot,replacement)
        return
async def refresh_due(bot,at=None):
    at=at or now_riyadh()
    for row in db().execute(SELECT+" WHERE live=1 AND retry_at<=? ORDER BY last_used",(time.time(),)).fetchall():
        v=rowdict(row)
        if v["last_key"]==render_key(v,at):continue
        async with lock(v["id"]):
            v=get_view(v["id"],v["chat_id"])
            if not v or not v["live"] or v["last_key"]==render_key(v,at):continue
            if not active(v["chat_id"]):
                v["live"]=0;save(v);continue
            try:await edit_view(bot,v,at)
            except Forbidden:
                v["live"]=0;save(v)
            except BadRequest as exc:
                detail=str(exc).lower()
                if any(x in detail for x in ("message to edit not found","message can't be edited","message_id_invalid","chat not found")):
                    v["live"]=0
                else:v["retry_at"]=time.time()+120
                save(v)
            except RetryAfter as exc:
                wait=exc.retry_after.total_seconds() if hasattr(exc.retry_after,"total_seconds") else float(exc.retry_after)
                v["retry_at"]=time.time()+max(10,wait);save(v)
                # Respect a server rate limit before editing the next view.
                await asyncio.sleep(min(max(1,wait),60))
            except Exception as exc:
                v["retry_at"]=time.time()+120;save(v)
                log.warning("Member services refresh deferred (%s)",type(exc).__name__)
        await asyncio.sleep(0.12)
async def worker(app):
    # Live views survive a restart; previously superseded views remain navigable.
    while True:
        try:
            await refresh_due(app.bot)
            db().execute("DELETE FROM tg_member_services_views WHERE live=0 AND last_used<?",(time.time()-90*86400,));db().commit()
        except asyncio.CancelledError:raise
        except Exception:log.exception("Member services refresh worker")
        await asyncio.sleep(10)
