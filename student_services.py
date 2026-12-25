"""Private student utilities and public Saudi prayer panels.

Student records are never sent to group chats, and each SQL access is scoped by
the authenticated Telegram user id. Inputs are intercepted before admin, AI and
broadcast workflows. Prayer settings are scoped to separate chat/user views.
"""
import asyncio
import copy
import json
import logging
import os
import re
import time
import uuid
import weakref
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from datetime import timedelta
from telegram import InlineKeyboardButton as Button, InlineKeyboardMarkup as Markup, InputMediaPhoto, ForceReply, WebAppInfo
from telegram.constants import ChatType
from telegram.error import BadRequest, Forbidden, RetryAfter
import student_art as art
import saudi_prayer as prayer
import student_web
import notes_web

log=logging.getLogger("groupbot.student_services")
CORE=None; SERVICES=None
MAX_PAGES=30
MAX_PRAYER_VIEWS=3
MAX_VALUE=70
LOCKS=weakref.WeakValueDictionary()
NUMTRANS=str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫،","01234567890123456789.,")
META={"name":"الاسم","major":"التخصص","level":"المستوى الدراسي"}
FIELDS={"name":"اسم المادة","lecture":"المحاضرة","discussion":"المناقشة"}
CATEGORIES={"f":("follow","جدول المتابعة",28),"l":("live","المحاضرة المباشرة",3),"w":("homework","الواجبات",3)}
GRADES={
  5:{"A+":"5","A":"4.75","B+":"4.5","B":"4","C+":"3.5","C":"3","D+":"2.5","D":"2","F":"1"},
  4:{"A+":"4","A":"3.75","B+":"3.5","B":"3","C+":"2.5","C":"2","D+":"1.5","D":"1","F":"0"}
}
GRADE_AR={"أ+":"A+","ا+":"A+","أ":"A","ا":"A","ب+":"B+","ب":"B","ج+":"C+","ج":"C","د+":"D+","د":"D","هـ":"F","ه":"F","ه‍":"F","راسب":"F"}
GPA_MODES={"s":"الفصلي","c":"التراكمي","e":"المتوقع"}
PRIVATE_ALIASES={"دفتر الملاحظات":"notes","دفتر ملاحظاتي":"notes","ملاحظاتي":"notes","جدول المتابعة":"study","جدول متابعة":"study","جدول متابعة الأعمال الفصلية":"study","جدولي":"study","حاسبة المعدل":"gpa","حساب المعدل":"gpa","المعدل":"gpa","المعدل التراكمي":"gpa","المعدل الفصلي":"gpa"}
PRAYER_ALIASES={"مواقيت الصلاة","اوقات الصلاة","أوقات الصلاة","وقت الصلاة","الصلاة","مواقيت الصلاه","اوقات الصلاه"}

def panel_lock(pid):
    lock=LOCKS.get(pid)
    if lock is None:lock=asyncio.Lock();LOCKS[pid]=lock
    return lock
def db():return CORE["db"]
def install(core,services):
    global CORE,SERVICES
    CORE=core;SERVICES=services
    db().executescript("""
    CREATE TABLE IF NOT EXISTS tg_student_pages(
       id TEXT PRIMARY KEY, uid INTEGER NOT NULL, created REAL NOT NULL, modified REAL NOT NULL,
       title TEXT NOT NULL, data TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_student_pages_uid ON tg_student_pages(uid,modified);
    CREATE TABLE IF NOT EXISTS tg_student_inputs(
       uid INTEGER PRIMARY KEY, prompt INTEGER NOT NULL, kind TEXT NOT NULL, args TEXT NOT NULL, expires REAL NOT NULL
    );
    CREATE TABLE IF NOT EXISTS tg_prayer_views(
       id TEXT PRIMARY KEY, cid INTEGER NOT NULL, uid INTEGER NOT NULL, mid INTEGER NOT NULL,
       city TEXT NOT NULL, offsets TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1,
       last_key TEXT NOT NULL, last_day TEXT NOT NULL, used REAL NOT NULL, retry REAL NOT NULL DEFAULT 0
    );
    CREATE INDEX IF NOT EXISTS idx_prayer_active ON tg_prayer_views(active,cid,used);
    """);db().commit()
    student_web.install(db())
    notes_web.install(db())
    # Readiness diagnostic: inspect Arabic shaping and the embedded font without exposing any student data.
    try:
        shaped=art.features.check("raqm")
        if shaped:art.font(24)
        log.info("Student services initialized; Arabic image rendering=%s",bool(shaped))
    except Exception:
        log.warning("Student services initialized; Arabic font preflight failed")
def ident():return uuid.uuid4().hex[:12]
def button(label,action):return Button(label,callback_data="svc:"+action)
def mini_button(label,tab="study",pid=None):
    # This is only placed on private-chat keyboards.
    base=os.environ.get("RENDER_EXTERNAL_URL","https://telegram-group-bot-kfba.onrender.com").rstrip("/")
    if not base.startswith("https://"):base="https://telegram-group-bot-kfba.onrender.com"
    url=base+("/notes/" if tab=="notes" else "/student/?tab="+("gpa" if tab=="gpa" else "study"))
    if pid:url+="&page="+pid
    return Button(label,web_app=WebAppInfo(url=url))
def markup(rows):return Markup(rows)
def private(up):
    c=up.effective_chat;u=up.effective_user
    return bool(c and u and not u.is_bot and c.type==ChatType.PRIVATE and c.id==u.id)
def group(up):
    c=up.effective_chat;u=up.effective_user
    return bool(c and u and not u.is_bot and c.type in (ChatType.GROUP,ChatType.SUPERGROUP))
def allowed_group(up):return group(up) and SERVICES.allowed(up)
def allowed_prayer(up):return private(up) or allowed_group(up)
async def ack(q,*a,**kw):
    try:await q.answer(*a,**kw)
    except Exception:pass
def clear_input(uid):
    db().execute("DELETE FROM tg_student_inputs WHERE uid=?",(uid,));db().commit()
def pending(uid):
    return db().execute("SELECT prompt,kind,args FROM tg_student_inputs WHERE uid=? AND expires>?",(uid,time.time())).fetchone()
def empty_page():
    return {"name":"","major":"","level":"","subjects":[{"name":"","lecture":"","discussion":"","follow":0,"live":0,"homework":0} for _ in range(6)]}
def read_page(uid,pid):
    row=db().execute("SELECT title,data FROM tg_student_pages WHERE uid=? AND id=?",(uid,pid)).fetchone()
    return (row[0],json.loads(row[1])) if row else None
def write_page(uid,pid,title,data):
    cur=db().execute("UPDATE tg_student_pages SET title=?,data=?,modified=? WHERE uid=? AND id=?",(title,json.dumps(data,ensure_ascii=False),time.time(),uid,pid))
    db().commit();return cur.rowcount==1
def add_page(uid,title=None,data=None):
    n=db().execute("SELECT COUNT(*) FROM tg_student_pages WHERE uid=?",(uid,)).fetchone()[0]
    if n>=MAX_PAGES:return None
    pid=ident();now=time.time()
    if not title:
        i=n+1
        used={r[0] for r in db().execute("SELECT title FROM tg_student_pages WHERE uid=?",(uid,))}
        while "جدول "+str(i) in used:i+=1
        title="جدول "+str(i)
    db().execute("INSERT INTO tg_student_pages VALUES(?,?,?,?,?,?)",(pid,uid,now,now,title,json.dumps(data or empty_page(),ensure_ascii=False)));db().commit()
    return pid
def duplicate_page(uid,pid):
    page=read_page(uid,pid)
    return add_page(uid,(page[0]+" - نسخة")[:MAX_VALUE],copy.deepcopy(page[1])) if page else None
def delete_page(uid,pid):
    cur=db().execute("DELETE FROM tg_student_pages WHERE uid=? AND id=?",(uid,pid));db().commit();return cur.rowcount==1
def clean(s,maxlen=MAX_VALUE):
    s=" ".join(s.split())
    if s=="-":return ""
    # Remove formatting/control characters and private-use characters.
    import unicodedata
    s="".join(c for c in s if unicodedata.category(c)[0]!="C")
    if len(s)>maxlen:raise ValueError(f"الحد الأقصى {maxlen} حرفًا.")
    return s
async def private_link(up,ctx,kind):
    username=getattr(ctx.bot,"username",None) or (await ctx.bot.get_me()).username
    url=f"https://t.me/{username}?start={kind}"
    label={"study":"📋 فتح جدول المتابعة بالخاص","gpa":"🎓 فتح حاسبة المعدل بالخاص","notes":"📒 فتح دفتر ملاحظاتي بالخاص"}[kind]
    if up.callback_query:
        # Telegram answerCallbackQuery supports t.me start deep links. Also
        # offer a normal link if the client does not open it automatically.
        try:await up.callback_query.answer(url=url);return
        except Exception:pass
    await ctx.bot.send_message(chat_id=up.effective_chat.id,text="لحماية بياناتك، استخدم الخدمة في محادثتك الخاصة مع البوت.",reply_markup=Markup([[Button(label,url=url)]]))
async def show_text(up,ctx,text,rows,edit=True):
    q=up.callback_query
    if q and edit:
        try:
            await ctx.bot.edit_message_text(chat_id=up.effective_chat.id,message_id=q.message.message_id,text=text,reply_markup=markup(rows))
            return
        except BadRequest as exc:
            if "not modified" in str(exc).lower():return
    await ctx.bot.send_message(chat_id=up.effective_chat.id,text=text,reply_markup=markup(rows))
async def student_home(up,ctx,kind):
    if not private(up):
        if allowed_group(up):await private_link(up,ctx,kind)
        elif up.callback_query:await ack(up.callback_query,"الخدمة غير متاحة.",show_alert=True)
        return
    clear_input(up.effective_user.id)
    if up.callback_query:await ack(up.callback_query)
    if kind=="study":await list_pages(up,ctx)
    elif kind=="notes":
        await show_text(up,ctx,"📒 دفتر ملاحظاتي\n\n١٠٠ صفحة خاصة، و١٠٠٠ حرف لكل صفحة. اكتب وعدّل ملاحظاتك مباشرة، وتُحفظ تلقائيًا. تصدير PNG وPDF إلى الخاص.",[[mini_button("📒 فتح الدفتر التفاعلي","notes")],[button("📋 جدول المتابعة","student:study"),button("🎓 حاسبة المعدل","student:gpa")]])
    else:await gpa_menu(up,ctx)
async def list_pages(up,ctx):
    uid=up.effective_user.id;pages=db().execute("SELECT id,title FROM tg_student_pages WHERE uid=? ORDER BY modified DESC",(uid,)).fetchall()
    rows=[[mini_button("✏️ فتح صفحة الجدول التفاعلية")],[button("➕ إنشاء جدول جديد","s:new")]]
    rows.extend([[button("📋 "+title[:40],"s:"+pid+":open")] for pid,title in pages])
    rows.append([button("🎓 حاسبة المعدل","student:gpa"),button("📒 دفتر ملاحظاتي","student:notes")])
    await show_text(up,ctx,"📋 جدول متابعة الأعمال الفصلية\n\nجداولك الخاصة: "+str(len(pages))+"\nتُحفظ التعديلات تلقائيًا. لا تظهر بيانات الجدول في القروبات.",rows)
def page_rows(pid):
    p="s:"+pid+":"
    return [[mini_button("✏️ الكتابة مباشرة داخل الجدول",pid=pid)],
            [button("🖼️ معاينة الجدول",p+"preview"),button("📥 حفظ صورة PNG",p+"export")],
            [button("✏️ بيانات الطالب",p+"meta"),button("📚 تعديل المواد",p+"subjects")],
            [button("✅ متابعة الإنجاز",p+"progress"),button("📑 تكرار الجدول",p+"copy")],
            [button("📝 تغيير اسم الجدول",p+"rename"),button("🗑️ حذف الجدول",p+"remove")],
            [button("⬅️ جداولي", "student:study")]]
async def show_page(up,ctx,pid,edit=True):
    page=read_page(up.effective_user.id,pid)
    if not page:return await show_text(up,ctx,"هذا الجدول غير موجود.",[[button("⬅️ جداولي","student:study")]],edit=edit)
    title,data=page;done=sum(s[k].bit_count() for s in data["subjects"] for k in ("follow","live","homework"))
    text=f"📋 {title}\n\nالاسم: {data['name'] or 'غير محدد'}\nالتخصص: {data['major'] or 'غير محدد'}\nالمستوى الدراسي: {data['level'] or 'غير محدد'}\n\nالمواد: {sum(bool(s['name']) for s in data['subjects'])}/6\nالأعمال المنجزة: {done}/204"
    await show_text(up,ctx,text,page_rows(pid),edit=edit)
async def prompt(up,ctx,kind,args,text):
    uid=up.effective_user.id
    msg=await ctx.bot.send_message(chat_id=uid,text=text+"\n\nرد على هذه الرسالة. للإلغاء اكتب /cancel.",reply_markup=ForceReply(selective=True))
    db().execute("INSERT INTO tg_student_inputs VALUES(?,?,?,?,?) ON CONFLICT(uid) DO UPDATE SET prompt=excluded.prompt,kind=excluded.kind,args=excluded.args,expires=excluded.expires",
        (uid,msg.message_id,kind,json.dumps(args),time.time()+1800));db().commit()
async def subject_list(up,ctx,pid,data,progress=False):
    p="s:"+pid+":"
    rows=[[button(f"{i+1}. {s['name'] or 'مادة غير محددة'}",p+("p" if progress else "r")+str(i))] for i,s in enumerate(data["subjects"])]
    rows.append([button("⬅️ الجدول",p+"open")])
    await show_text(up,ctx,"اختر المادة لمتابعة إنجازك:" if progress else "اختر المادة لتعديل بياناتها:",rows)
async def mark_menu(up,ctx,pid,index,cat=None):
    title,data=read_page(up.effective_user.id,pid);s=data["subjects"][index];p=f"s:{pid}:"
    if cat:
        key,label,count=CATEGORIES[cat];value=s[key]
        labels=[button(("✅" if value&(1<<i) else "○")+str(i+1),p+f"t{index}{cat}{i}") for i in range(count)]
        rows=[labels[i:i+7] for i in range(0,count,7)];rows.append([button("⬅️ أنواع الأعمال",p+"p"+str(index))])
        await show_text(up,ctx,f"{s['name'] or 'المادة '+str(index+1)}\n{label} — {value.bit_count()}/{count}\nاضغط الدائرة لتبديل حالة الإنجاز. يتم الحفظ فورًا.",rows)
    else:
        rows=[[button(f"{label} ({s[key].bit_count()}/{count})",p+f"k{index}{code}")] for code,(key,label,count) in CATEGORIES.items()]
        rows.append([button("⬅️ المواد",p+"progress")])
        await show_text(up,ctx,"✅ "+(s["name"] or "المادة "+str(index+1))+"\nاختر نوع الأعمال:",rows)
async def track_callback(up,ctx,parts):
    q=up.callback_query
    if not private(up):return await ack(q,"الجداول خاصة بصاحبها فقط.",show_alert=True)
    uid=up.effective_user.id
    if len(parts)==3 and parts[2]=="new":
        await ack(q);clear_input(uid);pid=add_page(uid)
        if not pid:return await ctx.bot.send_message(chat_id=uid,text=f"وصلت إلى الحد الأقصى ({MAX_PAGES} جدولًا).")
        return await show_page(up,ctx,pid)
    if len(parts)!=4:return await ack(q,"زر غير صالح.")
    pid,act=parts[2:];page=read_page(uid,pid)
    if not page:return await ack(q,"الجدول غير متاح.",show_alert=True)
    title,data=page;p=f"s:{pid}:"
    await ack(q);clear_input(uid)
    if act=="open":return await show_page(up,ctx,pid)
    if act=="meta":
        return await show_text(up,ctx,"✏️ تعديل البيانات الشخصية:",[[button(label,p+"m"+key)] for key,label in META.items()]+[[button("⬅️ الجدول",p+"open")]])
    if act.startswith("m") and act[1:] in META:
        return await prompt(up,ctx,"meta",[pid,act[1:]],"اكتب "+META[act[1:]]+" أو - لمسح القيمة.")
    if act=="rename":return await prompt(up,ctx,"rename",[pid],"اكتب اسمًا للجدول.")
    if act in ("subjects","progress"):return await subject_list(up,ctx,pid,data,act=="progress")
    match=re.fullmatch(r"r([0-5])",act)
    if match:
        i=int(match[1]);s=data["subjects"][i]
        rows=[[button(label,p+f"e{i}{key}")] for key,label in FIELDS.items()]+[[button("⬅️ المواد",p+"subjects")]]
        return await show_text(up,ctx,f"المادة {i+1}\nالاسم: {s['name'] or '—'}\nالمحاضرة: {s['lecture'] or '—'}\nالمناقشة: {s['discussion'] or '—'}",rows)
    match=re.fullmatch(r"e([0-5])(name|lecture|discussion)",act)
    if match:return await prompt(up,ctx,"field",[pid,int(match[1]),match[2]],"اكتب "+FIELDS[match[2]]+" أو - لمسح القيمة.")
    match=re.fullmatch(r"p([0-5])",act)
    if match:return await mark_menu(up,ctx,pid,int(match[1]))
    match=re.fullmatch(r"k([0-5])([flw])",act)
    if match:return await mark_menu(up,ctx,pid,int(match[1]),match[2])
    match=re.fullmatch(r"t([0-5])([flw])(\d{1,2})",act)
    if match:
        i,cat,n=int(match[1]),match[2],int(match[3]);key,_,limit=CATEGORIES[cat]
        if n>=limit:return
        data["subjects"][i][key]^=1<<n;write_page(uid,pid,title,data)
        return await mark_menu(up,ctx,pid,i,cat)
    if act in ("preview","export"):
        try:
            photo=await asyncio.to_thread(art.tracker_image,data,act=="export")
            if act=="export":await ctx.bot.send_document(chat_id=uid,document=photo,caption="📋 "+title)
            else:await ctx.bot.send_photo(chat_id=uid,photo=photo,caption="📋 "+title,reply_markup=markup([[mini_button("✏️ الكتابة مباشرة داخل الجدول",pid=pid)],[button("✏️ تعديل بالأزرار",p+"open"),button("📥 حفظ PNG",p+"export")]]))
        except RuntimeError:
            await ctx.bot.send_message(chat_id=uid,text="تعذر إنشاء الصورة حاليًا. بياناتك محفوظة.")
        return
    if act=="copy":
        new=duplicate_page(uid,pid)
        if not new:return await ctx.bot.send_message(chat_id=uid,text=f"وصلت إلى الحد الأقصى ({MAX_PAGES} جدولًا).")
        return await show_page(up,ctx,new)
    if act=="remove":
        return await show_text(up,ctx,"هل تريد حذف هذا الجدول نهائيًا؟",[[button("نعم، حذف",p+"confirm"),button("إلغاء",p+"open")]])
    if act=="confirm":
        delete_page(uid,pid);return await list_pages(up,ctx)

def number(raw):
    try:n=Decimal(raw.translate(NUMTRANS).replace(",","."))
    except (InvalidOperation,AttributeError):raise ValueError("أدخل رقمًا صالحًا.")
    if not n.is_finite():raise ValueError("أدخل رقمًا صالحًا.")
    return n
def weighted_gpa(raw,scale,mode):
    lines=[ln.strip() for ln in raw.splitlines() if ln.strip()]
    if len(lines)>31:raise ValueError("الحد الأقصى 30 مادة.")
    if not lines:raise ValueError("أدخل مادة واحدة على الأقل.")
    previous_hours=Decimal(0);previous_gpa=Decimal(0)
    if mode!="s":
        fields=lines.pop(0).split()
        if len(fields)!=2:raise ValueError("السطر الأول يجب أن يحتوي على المعدل السابق ثم الساعات السابقة.")
        previous_gpa,previous_hours=map(number,fields)
        if not 0<=previous_gpa<=scale or not 0<=previous_hours<=1000 or previous_hours!=previous_hours.to_integral_value():raise ValueError("المعدل السابق أو الساعات السابقة غير صحيحة.")
    if not 1<=len(lines)<=30:raise ValueError("أدخل من 1 إلى 30 مادة.")
    hours=Decimal(0);points=Decimal(0)
    for i,line in enumerate(lines,1):
        parts=line.rsplit(maxsplit=2)
        if len(parts)<2:raise ValueError(f"السطر {i}: اكتب الساعات ثم التقدير.")
        h=number(parts[-2]);g=parts[-1].upper();g=GRADE_AR.get(g,g)
        if g in GRADES[scale]:v=Decimal(GRADES[scale][g])
        else:v=number(g)
        if not 1<=h<=30 or h!=h.to_integral_value() or not 0<=v<=scale:raise ValueError(f"الساعات أو التقدير غير صحيح في السطر {i}.")
        hours+=h;points+=h*v
    semester=points/hours;cumulative=(previous_gpa*previous_hours+points)/(previous_hours+hours)
    return semester,cumulative,hours,previous_hours+hours
def fmt_gpa(n):return str(n.quantize(Decimal(".01"),rounding=ROUND_HALF_UP))
async def gpa_menu(up,ctx):
    await show_text(up,ctx,"🎓 حاسبة المعدل الجامعي\n\nافتح صفحة الفصول الأربعة؛ ست مواد لكل فصل، وحساب فصلي وتراكمي تلقائي مع حفظ بياناتك. ويمكنك إدخال معدل فصل سابق.",[[mini_button("🎓 صفحة المعدل لأربعة فصول","gpa")],[button("📘 المعدل الفصلي","g:s"),button("📚 المعدل التراكمي","g:c")],[button("📈 المعدل المتوقع","g:e")],[button("📋 جدول المتابعة","student:study"),button("📒 دفتر ملاحظاتي","student:notes")]])
async def gpa_callback(up,ctx,parts):
    q=up.callback_query
    if not private(up):return await ack(q,"الخدمة الشخصية متاحة بالخاص فقط.",show_alert=True)
    if len(parts)<3 or parts[2] not in GPA_MODES:return await ack(q,"زر غير صالح.")
    mode=parts[2];await ack(q);clear_input(up.effective_user.id)
    if len(parts)==3:
        return await show_text(up,ctx,"اختر سلم المعدل:",[[button("من 5","g:"+mode+":5"),button("من 4","g:"+mode+":4")],[button("⬅️ رجوع","student:gpa")]])
    if len(parts)==4 and parts[3] in ("4","5"):
        scale=int(parts[3]);legend=" | ".join(f"{k}={v}" for k,v in GRADES[scale].items())
        example=("3.50 45\n" if mode!="s" else "")+"رياضيات 3 A+\nإنجليزي 2 B\nحاسب 3 4" if scale==5 else ("3.00 45\n" if mode!="s" else "")+"رياضيات 3 A+\nإنجليزي 2 B\nحاسب 3 3.5"
        head="في السطر الأول: المعدل السابق ثم مجموع الساعات المحتسبة.\n" if mode!="s" else ""
        return await prompt(up,ctx,"gpa",[scale,mode],f"حساب المعدل {GPA_MODES[mode]} من {scale}\n{head}أكتب كل مادة في سطر: اسم اختياري، الساعات، التقدير (حرف أو رقم).\n\nسلم التقديرات: {legend}\nيمكن إدخال قيمة رقمية وفق سلم جامعتك. استبعد المواد التي لا تدخل في المعدل.\n\nمثال:\n{example}")
async def handle_private_text(up,ctx):
    if not private(up) or not up.effective_message:return False
    uid=up.effective_user.id;msg=up.effective_message;raw=(msg.text or "").strip()
    item=pending(uid)
    is_reply=bool(item and getattr(getattr(msg,"reply_to_message",None),"message_id",None)==item[0])
    kind=PRIVATE_ALIASES.get(raw)
    if kind and not is_reply:
        await student_home(up,ctx,kind);return True
    for token in PRAYER_ALIASES:
        if not is_reply and (raw==token or (raw.startswith(token+" ") and prayer.city_key(raw[len(token):].strip()))):
            clear_input(uid);await prayer_menu(up,ctx,prayer.city_key(raw[len(token):].strip()));return True
    if not item:return False
    mid,kind,args=item;args=json.loads(args)
    if raw=="/cancel":
        clear_input(uid);await ctx.bot.send_message(chat_id=uid,text="تم إلغاء الإدخال.");return True
    if not raw or getattr(getattr(msg,"reply_to_message",None),"message_id",None)!=mid:
        await ctx.bot.send_message(chat_id=uid,text="رد على رسالة طلب البيانات الأخيرة، أو استخدم /cancel للإلغاء.")
        return True
    try:
        if kind=="gpa":
            scale,mode=args
            sem,cum,hrs,total=weighted_gpa(raw,scale,mode)
            clear_input(uid)
            text=f"🎓 نتيجة المعدل {GPA_MODES[mode]}\n\nالمعدل الفصلي: {fmt_gpa(sem)} / {scale}\nساعات الفصل: {hrs}"
            if mode!="s":text+=f"\nالمعدل {GPA_MODES[mode]}: {fmt_gpa(cum)} / {scale}\nإجمالي الساعات: {total}"
            text+="\n\nالنتيجة تقريبية وقد تختلف بحسب نظام جامعتك."
            await show_text(up,ctx,text,[[button("🔄 حساب جديد","student:gpa")],[button("📋 جدول المتابعة","student:study")]],edit=False)
            return True
        pid=args[0];page=read_page(uid,pid)
        if not page:
            clear_input(uid);await ctx.bot.send_message(chat_id=uid,text="الجدول غير متاح.");return True
        title,data=page;value=clean(raw)
        if kind=="rename":
            if not value:raise ValueError("اسم الجدول لا يمكن أن يكون فارغًا.")
            title=value
        elif kind=="meta" and args[1] in META:data[args[1]]=value
        elif kind=="field" and 0<=args[1]<6 and args[2] in FIELDS:data["subjects"][args[1]][args[2]]=value
        else:raise ValueError("الحقل غير صالح.")
        write_page(uid,pid,title,data);clear_input(uid);await show_page(up,ctx,pid,edit=False)
    except ValueError as exc:
        await prompt(up,ctx,kind,args,str(exc)+"\nحاول مرة أخرى.")
    return True

# Prayer panels: no personal content; each viewer controls only their own panel.
def ramadan(day):
    try:return SERVICES.hijri(day)[1]==9
    except ValueError:return False
def prayer_at():return SERVICES.now_riyadh()
def prayer_key(at):return at.strftime("%Y-%m-%d %H:%M")
def get_prayer(pid,cid,mid=None):
    query="SELECT id,cid,uid,mid,city,offsets,active,last_key,last_day,used,retry FROM tg_prayer_views WHERE id=? AND cid=?"
    args=(pid,cid)
    if mid is not None:query+=" AND mid=?";args+=(mid,)
    row=db().execute(query,args).fetchone()
    if not row:return None
    v=dict(zip(("id","cid","uid","mid","city","offsets","active","last_key","last_day","used","retry"),row));v["offsets"]=json.loads(v["offsets"]);return v
def save_prayer(v,activate=False):
    db().execute("""INSERT INTO tg_prayer_views VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
    mid=excluded.mid,city=excluded.city,offsets=excluded.offsets,active=excluded.active,last_key=excluded.last_key,last_day=excluded.last_day,used=excluded.used,retry=excluded.retry""",
    (v["id"],v["cid"],v["uid"],v["mid"],v["city"],json.dumps(v["offsets"]),v["active"],v["last_key"],v["last_day"],v["used"],v["retry"]))
    if activate:
        db().execute("UPDATE tg_prayer_views SET active=0 WHERE cid=? AND uid=? AND id<>?",(v["cid"],v["uid"],v["id"]))
        db().execute("""UPDATE tg_prayer_views SET active=0 WHERE id IN (SELECT id FROM tg_prayer_views WHERE cid=? AND active=1 ORDER BY used DESC LIMIT -1 OFFSET ?)""",(v["cid"],MAX_PRAYER_VIEWS))
    db().commit()
def city_rows():
    opts=[button(n,"p:city:"+k) for k,(n,_,_) in prayer.CITIES.items()]
    return [opts[i:i+3] for i in range(0,len(opts),3)]
async def prayer_menu(up,ctx,city=None):
    if not allowed_prayer(up):
        if up.callback_query:await ack(up.callback_query,"الخدمة غير متاحة.",show_alert=True)
        return
    if city in prayer.CITIES:
        if up.callback_query:await ack(up.callback_query)
        return await open_prayer(up,ctx,city)
    if up.callback_query:await ack(up.callback_query)
    await ctx.bot.send_message(chat_id=up.effective_chat.id,text="🕋 مواقيت الصلاة السعودية\nاختر مدينتك من القائمة. الحساب فلكي وفق طريقة أم القرى، والإقامة تقديرية حسب المسجد. يمكنك أيضًا كتابة /prayer اسم المدينة.",reply_markup=markup(city_rows()))
def prayer_caption(v,at):
    name,mins=prayer.countdown(at,v["city"],ramadan)
    lead=f"🔔 الآن موعد أذان {name} تقريبًا." if mins==0 else f"⏳ الصلاة القادمة: {name} — {mins//60} ساعة و {mins%60} دقيقة"
    return lead+"\n📍 "+prayer.CITIES[v["city"]][0]+" | توقيت السعودية\nالأوقات محسوبة فلكيًا بطريقة أم القرى؛ الإقامة تقديرية. راجع توقيت مسجدك.\nالتحديث التلقائي لآخر ثلاث لوحات نشطة في المحادثة."
def prayer_markup(v,settings=False):
    p="p:v:"+v["id"]+":"
    if settings:
        rows=[]
        for i,idx in enumerate(prayer.PRAY_INDEX):
            rows.append([button("−5",p+"m"+str(i)),button(prayer.NAMES[idx]+" "+str(v["offsets"][i])+" د",p+"noop"),button("+5",p+"a"+str(i))])
        rows.append([button("⬅️ المواقيت",p+"refresh")])
    else:
        rows=[[button("📍 تغيير المدينة",p+"choose"),button("🕌 إعداد الإقامة",p+"settings")],[button("🔄 تحديث",p+"refresh"),button("⏹️ إيقاف التحديث",p+"close")]]
    return markup(rows)
async def prayer_photo(v,at):
    day=at.date();times=prayer.timings(day,v["city"],ramadan(day))
    return await asyncio.to_thread(art.prayer_image,prayer.CITIES[v["city"]][0],SERVICES.gregorian_text(day),SERVICES.hijri_text(day),prayer.rows(times,v["offsets"]))
def group_active(cid):return cid>0 or SERVICES.active(cid)
async def open_prayer(up,ctx,city):
    uid=up.effective_user.id;cid=up.effective_chat.id;at=prayer_at()
    prev=db().execute("SELECT offsets FROM tg_prayer_views WHERE cid=? AND uid=? ORDER BY used DESC LIMIT 1",(cid,uid)).fetchone()
    offsets=json.loads(prev[0]) if prev else list(prayer.DEFAULT_OFFSETS)
    v=dict(id=ident(),cid=cid,uid=uid,mid=0,city=city,offsets=offsets,active=1,last_key=prayer_key(at),last_day=at.date().isoformat(),used=time.time(),retry=0)
    try:
        photo=await prayer_photo(v,at)
        msg=await ctx.bot.send_photo(chat_id=cid,photo=photo,caption=prayer_caption(v,at),reply_markup=prayer_markup(v))
    except (BadRequest,Forbidden,RuntimeError):
        text=prayer_caption(v,at)+"\n\n"+"\n".join(f"{n}: {a} | الإقامة {i}" for n,a,i in prayer.rows(prayer.timings(at.date(),city,ramadan(at.date())),offsets))
        # If media is forbidden, show readable text, but do not activate photo edits.
        await ctx.bot.send_message(chat_id=cid,text=text,reply_markup=markup([[button("📍 اختيار مدينة","p:menu")]]));return
    v["mid"]=msg.message_id;save_prayer(v,activate=True)
async def edit_prayer(bot,v,at,settings=False,force_photo=False,activate=False):
    caption=prayer_caption(v,at);day=at.date().isoformat();mk=prayer_markup(v,settings)
    try:
        if force_photo or v["last_day"]!=day:
            photo=await prayer_photo(v,at)
            await bot.edit_message_media(chat_id=v["cid"],message_id=v["mid"],media=InputMediaPhoto(photo,caption=caption),reply_markup=mk)
        else:await bot.edit_message_caption(chat_id=v["cid"],message_id=v["mid"],caption=caption,reply_markup=mk)
    except BadRequest as exc:
        if "not modified" not in str(exc).lower():raise
    if not activate and v["active"]:
        current=get_prayer(v["id"],v["cid"])
        if current and not current["active"]:v["active"]=0
    v.update(last_day=day,last_key=prayer_key(at),retry=0)
    save_prayer(v,activate)
async def prayer_callback(up,ctx,parts):
    q=up.callback_query
    if not allowed_prayer(up):return await ack(q,"الخدمة غير متاحة.",show_alert=True)
    if parts[2:]==["menu"]:return await prayer_menu(up,ctx)
    if len(parts)==4 and parts[2]=="city" and parts[3] in prayer.CITIES:return await prayer_menu(up,ctx,parts[3])
    if len(parts)!=5 or parts[2]!="v":return await ack(q,"زر غير صالح.")
    pid,act=parts[3:]
    async with panel_lock(pid):
        return await prayer_action(up,ctx,pid,act)
async def prayer_action(up,ctx,pid,act):
    q=up.callback_query
    v=get_prayer(pid,up.effective_chat.id,q.message.message_id)
    if not v:return await ack(q,"افتح مواقيت الصلاة مجددًا.",show_alert=True)
    if act=="noop":return await ack(q,"مدة الإقامة بالدقائق بعد الأذان.")
    if act=="choose":return await prayer_menu(up,ctx)
    if up.effective_user.id!=v["uid"]:
        if act=="close":return await ack(q,"يوقف التحديث من فتح اللوحة فقط.",show_alert=True)
        await ack(q,"فتحت لك لوحة مستقلة.");return await open_prayer(up,ctx,v["city"])
    # A settings view is paused while changing offsets, and refreshed on exit.
    await ack(q);at=prayer_at()
    if act=="close":
        v["active"]=0;save_prayer(v)
        try:await ctx.bot.edit_message_caption(chat_id=v["cid"],message_id=v["mid"],caption=prayer_caption(v,at)+"\n⏸ التحديث متوقف.",reply_markup=markup([[button("🔄 إعادة التحديث","p:v:"+pid+":refresh")]]))
        except BadRequest:pass
        return
    if act=="settings":
        v["active"]=0;return await edit_prayer(ctx.bot,v,at,settings=True)
    match=re.fullmatch(r"([am])([0-4])",act)
    if match:
        i=int(match[2]);v["offsets"][i]=max(0,min(90,v["offsets"][i]+(5 if match[1]=="a" else -5)))
        v["active"]=0;return await edit_prayer(ctx.bot,v,at,settings=True,force_photo=True)
    if act=="refresh":
        v.update(active=1,used=time.time());return await edit_prayer(ctx.bot,v,at,activate=True)
async def refresh_prayers(bot,at=None):
    at=at or prayer_at()
    ids=db().execute("SELECT id,cid FROM tg_prayer_views WHERE active=1 AND retry<=? AND last_key<>? ORDER BY used",(time.time(),prayer_key(at))).fetchall()
    for pid,cid in ids:
        async with panel_lock(pid):
            v=get_prayer(pid,cid)
            if not v or not v["active"] or v["last_key"]==prayer_key(at):continue
            if not group_active(cid):v["active"]=0;save_prayer(v);continue
            try:await edit_prayer(bot,v,at)
            except Forbidden:v["active"]=0;save_prayer(v)
            except RetryAfter as exc:
                delay=exc.retry_after.total_seconds() if hasattr(exc.retry_after,"total_seconds") else float(exc.retry_after)
                v["retry"]=time.time()+max(delay,15);save_prayer(v);break
            except BadRequest as exc:
                if any(t in str(exc).lower() for t in ("not found","can't be edited","message_id_invalid")):v["active"]=0
                else:v["retry"]=time.time()+120
                save_prayer(v)
            except Exception:
                v["retry"]=time.time()+120;save_prayer(v);log.warning("Prayer panel refresh deferred")
        await asyncio.sleep(.15)
    db().execute("DELETE FROM tg_student_inputs WHERE expires<?",(time.time(),))
    db().execute("DELETE FROM tg_prayer_views WHERE active=0 AND used<?",(time.time()-90*86400,));db().commit()

async def command(up,ctx,kind):
    if group(up):CORE["register_group"](up.effective_chat,up.effective_user)
    if kind=="prayer":
        raw=" ".join(getattr(ctx,"args",[]) or [])
        key=prayer.city_key(raw) if raw else None
        if raw and not key:
            if allowed_prayer(up):await ctx.bot.send_message(chat_id=up.effective_chat.id,text="المدينة غير موجودة في القائمة. اختر من مدن السعودية:")
        return await prayer_menu(up,ctx,key)
    return await student_home(up,ctx,kind)
async def handle_group_text(up,ctx):
    if not group(up) or not up.effective_message:return False
    raw=(up.effective_message.text or "").strip()
    if raw in PRIVATE_ALIASES:
        await command(up,ctx,PRIVATE_ALIASES[raw]);return True
    for token in PRAYER_ALIASES:
        if raw==token or raw.startswith(token+" "):
            city=raw[len(token):].strip()
            # Only accept exact commands or recognized city names.
            if city and not prayer.city_key(city):continue
            CORE["register_group"](up.effective_chat,up.effective_user)
            await prayer_menu(up,ctx,prayer.city_key(city));return True
    return False
async def callback(up,ctx):
    q=up.callback_query;parts=(q.data or "").split(":")
    if len(parts)<3:return await ack(q)
    if parts[1]=="student" and len(parts)==3 and parts[2] in ("study","gpa","notes"):return await student_home(up,ctx,parts[2])
    if parts[1]=="s":return await track_callback(up,ctx,parts)
    if parts[1]=="g":return await gpa_callback(up,ctx,parts)
    if parts[1]=="p":return await prayer_callback(up,ctx,parts)
    return await ack(q,"زر غير صالح.")
