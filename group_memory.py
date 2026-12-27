"""Curated Telegram group library. Telegram membership is checked before every read or write."""
import hashlib
import json
import logging
import os
import re
import sqlite3
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

import httpx
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo
from telegram.error import TelegramError
from telegram.ext import ApplicationHandlerStop

import student_web as web

log = logging.getLogger(__name__)
Problem = web.Problem
BASE = Path(__file__).resolve().parent
ASSETS = {"/memory/": ("memory.html", "text/html"), "/memory/app.css": ("memory.css", "text/css"), "/memory/app.js": ("memory.js", "application/javascript")}
CATEGORIES = {
    "نماذج": "نموذج نماذج استمارة طلب form",
    "مراجعات": "مراجعة اختبارات اختبار كويز ملخص اسئلة quiz مبادئ",
    "ملفات": "محاضرة ملف مقرر واجب pdf docx",
    "روابط": "رابط روابط موقع https telegram",
    "إعلانات": "اعلان تسجيل قبول موعد مواعيد تنبيه",
    "عام": "",
}
KIND_LABELS = {"text":"رسالة / رابط", "photo":"صورة", "document":"ملف"}
TRANSLATE = str.maketrans("أإآٱىؤئ", "اااايوي")


def normalized(s):
    text = unicodedata.normalize("NFKC", s).casefold().translate(TRANSLATE)
    return " ".join(re.findall(r"[^\W_]+", "".join(c for c in text if unicodedata.category(c) != "Mn" and c != "ـ")))


def suggest(text, name, kind):
    hay = normalized(text + " " + name)
    terms = set(hay.split())
    hits = {cat: len(terms.intersection(normalized(keys).split())) for cat, keys in CATEGORIES.items()}
    category = max(hits, key=hits.get) if max(hits.values()) else {"photo":"ملفات","document":"ملفات"}.get(kind,"عام")
    tags = [tag for tag in ("الفصل الأول","الفصل الثاني","اختبار نهائي","اختبار نصفي","التدريب","الإحصاء","التسجيل") if any(f" {prefix}{normalized(tag)} " in f" {hay} " for prefix in ("","ل","ب","و","ف"))]
    title = web.text_field((text.strip().split("\n")[0] if text.strip() and not text.strip().startswith(("https://","http://")) else name or text.strip() or KIND_LABELS[kind])[:90], 90)
    return title or KIND_LABELS[kind], category, "، ".join(tags)


def base_url():
    return os.getenv("RENDER_EXTERNAL_URL","").rstrip("/") or "https://telegram-group-bot-kfba.onrender.com"


def install(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS memory_groups(
      gid INTEGER PRIMARY KEY, name TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS memory_opened(
      uid INTEGER NOT NULL, gid INTEGER NOT NULL, visited REAL NOT NULL,
      PRIMARY KEY(uid,gid)
    );
    CREATE TABLE IF NOT EXISTS memory_items(
      id INTEGER PRIMARY KEY AUTOINCREMENT, gid INTEGER NOT NULL, mid INTEGER NOT NULL,
      uid INTEGER NOT NULL, created REAL NOT NULL, state TEXT NOT NULL DEFAULT 'pending',
      title TEXT NOT NULL, category TEXT NOT NULL, tags TEXT NOT NULL, kind TEXT NOT NULL,
      body TEXT NOT NULL, filename TEXT NOT NULL, fid TEXT NOT NULL, fingerprint TEXT NOT NULL,
      pinned INTEGER NOT NULL DEFAULT 0, UNIQUE(gid,fingerprint)
    );
    CREATE INDEX IF NOT EXISTS memory_by_group ON memory_items(gid,state,pinned DESC,created DESC);
    CREATE INDEX IF NOT EXISTS memory_recent ON memory_opened(uid,visited DESC);
    """)


def connection(path):
    conn = sqlite3.connect(path, timeout=6)
    conn.row_factory = sqlite3.Row
    return conn


def role(data):
    if data.get("status") in ("creator","administrator"): return "admin"
    if data.get("status") == "member" or (data.get("status") == "restricted" and data.get("is_member") is True):
        return "member"
    return ""


async def telegram_role(bot, gid, uid):
    try:
        member = await bot.get_chat_member(gid, uid)
        return role(member.to_dict())
    except TelegramError:
        return ""


def api(client, token, method, **data):
    try:
        r = client.post(f"https://api.telegram.org/bot{token}/{method}", json=data)
        body = r.json()
        if r.status_code != 200 or not body.get("ok"):
            raise Problem(502,"تعذّر التحقّق أو الإرسال عبر تيليجرام. جرّب مرة ثانية.")
        return body["result"]
    except (httpx.HTTPError, ValueError, KeyError):
        raise Problem(502,"تعذّر الاتصال بتيليجرام. جرّب مرة ثانية.") from None


def bind_group(db, cid, title, uid=None):
    db.execute("INSERT INTO memory_groups VALUES(?,?) ON CONFLICT(gid) DO UPDATE SET name=excluded.name", (cid,title[:120]))
    if uid:
        db.execute("INSERT INTO memory_opened VALUES(?,?,?) ON CONFLICT(uid,gid) DO UPDATE SET visited=excluded.visited", (uid,cid,time.time()))


def saved_content(message):
    if message.has_protected_content or getattr(message.chat, "has_protected_content", False):
        return None
    body = (message.text or message.caption or "").replace("\x00","")
    if message.document:
        d = message.document
        return "document", d.file_id, d.file_unique_id, d.file_name or "ملف", body
    if message.photo:
        d = message.photo[-1]
        return "photo", d.file_id, d.file_unique_id, "", body
    if message.text and message.text.strip():
        return "text", "", hashlib.sha256(body.strip().encode()).hexdigest(), "", body
    return None


def add_item(db, cid, mid, uid, content, admin):
    kind, fid, fingerprint, filename, body = content
    title, category, tags = suggest(body, filename, kind)
    db.execute("BEGIN IMMEDIATE")
    duplicate = db.execute("SELECT id,state FROM memory_items WHERE gid=? AND fingerprint=?", (cid,fingerprint)).fetchone()
    if duplicate: return duplicate[0], duplicate[1], True
    if db.execute("SELECT count(*) FROM memory_items WHERE gid=?", (cid,)).fetchone()[0] >= 3000:
        raise Problem(409,"المكتبة ممتلئة. احذف بعض العناصر أولًا.")
    if not admin and db.execute("SELECT count(*) FROM memory_items WHERE gid=? AND uid=? AND created>?", (cid,uid,time.time()-86400)).fetchone()[0] >= 5:
        raise Problem(429,"تقدر تقترح خمس إضافات خلال اليوم.")
    rec = db.execute("INSERT INTO memory_items(gid,mid,uid,created,title,category,tags,kind,body,filename,fid,fingerprint) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
       (cid,mid,uid,time.time(),title,category,tags,kind,body,filename[:200],fid,fingerprint))
    return rec.lastrowid, "pending", False


def group_link(username, cid, entry=None):
    return f"https://t.me/{username}?start=memory_{abs(cid)}" + (f"_{entry}" if entry else "")


async def launch(update, context, path, arg=None):
    msg, chat, user = update.effective_message, update.effective_chat, update.effective_user
    if arg is None:
        button = InlineKeyboardButton("📚 افتح ذاكرة القروب", web_app=WebAppInfo(base_url()+"/memory/"))
    else:
        match = re.fullmatch(r"memory_([1-9]\d{0,17})(?:_([1-9]\d{0,17}))?", arg)
        if not match: return await msg.reply_text("رابط المكتبة غير صالح.")
        gid = -int(match[1])
        with closing(connection(path)) as db:
            group = db.execute("SELECT name FROM memory_groups WHERE gid=?", (gid,)).fetchone()
        if not group or not await telegram_role(context.bot,gid,user.id):
            return await msg.reply_text("هذه المكتبة متاحة حاليًا لأعضاء القروب فقط.")
        with closing(connection(path)) as db, db:
            bind_group(db,gid,group[0],user.id)
        href = base_url()+f"/memory/?group={gid}"+(f"&review={int(match[2])}" if match[2] else "")
        button = InlineKeyboardButton("📚 افتح مكتبة القروب", web_app=WebAppInfo(href))
    await msg.reply_text("📚 ذاكرة القروب\nمكتبة للرسائل والملفات اللي اعتمدها المشرفون.", reply_markup=InlineKeyboardMarkup([[button]]))


async def group_command(update, context, path, capture=False):
    msg, chat, user = update.effective_message, update.effective_chat, update.effective_user
    if not msg or not chat or not user or user.is_bot or msg.sender_chat: return
    if chat.type == "private":
        if not capture:return await launch(update, context, path)
        return
    if chat.type not in ("group","supergroup"):return
    permission = await telegram_role(context.bot, chat.id, user.id)
    if not permission:
        await msg.reply_text("تعذّر التحقّق من العضوية. تأكد أن البوت مشرف في القروب.")
        return
    if await telegram_role(context.bot,chat.id,context.bot.id) != "admin":
        return await msg.reply_text("خلّ البوت مشرف في القروب عشان يتحقّق من عضوية اللي يفتح المكتبة.")
    if not capture:
        with closing(connection(path)) as db, db:
            exists = db.execute("SELECT 1 FROM memory_groups WHERE gid=?", (chat.id,)).fetchone()
            if not exists and permission != "admin":
                await msg.reply_text("يقدر مشرف القروب يفتح المكتبة أول مرة بالأمر /memory.")
                return
            bind_group(db,chat.id,chat.title or "القروب",user.id)
        return await msg.reply_text("📚 ذاكرة القروب\nللحفظ أو الاقتراح، ردّ على رسالة أو ملف واكتب «احفظ» أو /save_memory.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("افتح مكتبة القروب",url=group_link(context.bot.username,chat.id))]]))
    original = msg.reply_to_message
    if not original or original.chat.id != chat.id or not (content := saved_content(original)):
        return await msg.reply_text("ردّ على رسالة أو رابط أو صورة أو ملف مسموح بمشاركته داخل القروب.")
    try:
        group_info = await context.bot.get_chat(chat.id)
        if group_info.has_protected_content:
            return await msg.reply_text("القروب مفعّل حماية المحتوى، فما ننسخ رسائله وملفاته إلى المكتبة.")
    except TelegramError:
        return await msg.reply_text("تعذّر التحقّق من إعدادات القروب. حاول مرة ثانية.")
    try:
        with closing(connection(path)) as db:
            enabled = db.execute("SELECT 1 FROM memory_groups WHERE gid=?", (chat.id,)).fetchone()
            if not enabled and permission != "admin":
                return await msg.reply_text("يقدر المشرف يفعّل ذاكرة القروب بالأمر /memory أولًا.")
            with db:
                ident, state, duplicate = add_item(db,chat.id,original.message_id,user.id,content,permission=="admin")
                bind_group(db,chat.id,chat.title or "القروب",user.id)
    except Problem as exc:
        return await msg.reply_text(exc.message)
    admin = permission=="admin"
    status = ("هذا المحتوى محفوظ من قبل." if state=="live" else "هذا المحتوى بانتظار الاعتماد.") if duplicate else ("جاهز للمراجعة. عدّل التصنيف إن احتجت ثم اضغط «اعتماد»." if admin else "وصل اقتراحك. ما يظهر في المكتبة إلا بعد اعتماد مشرف.")
    label = "راجع الحفظ" if admin and state=="pending" else "افتح ذاكرة القروب"
    await msg.reply_text("📚 "+status,reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(label,url=group_link(context.bot.username,chat.id,ident if label=="راجع الحفظ" else None))]]))


def register(application,path):
    from telegram.ext import CommandHandler, MessageHandler, filters
    async def library(update,context):await group_command(update,context,path)
    async def save(update,context):await group_command(update,context,path,True)
    async def save_ar(update,context):
        await save(update,context)
        raise ApplicationHandlerStop
    application.add_handler(CommandHandler("memory",library))
    application.add_handler(CommandHandler("save_memory",save))
    application.add_handler(MessageHandler(filters.ChatType.GROUPS & filters.UpdateType.MESSAGE & filters.REPLY & filters.Regex(r"^\s*(?:احفظ|أحفظ|اقترح للحفظ)\s*$"),save_ar),group=5)


def article(row, admin=False, full=False):
    out = {key:row[key] for key in ("id","title","category","tags","kind","pinned","created","state")}
    if full:
        out.update(body=row["body"], filename=row["filename"])
        # Telegram private original link, only generated for supergroups.
        gid = str(row["gid"])
        out["original"] = f"https://t.me/c/{gid[4:]}/{row['mid']}" if gid.startswith("-100") and len(gid)>4 and row["state"]=="live" else ""
    return out


def group_id(payload):
    val = payload.get("group")
    if not isinstance(val,str) or not re.fullmatch(r"-[1-9]\d{0,17}",val):
        raise Problem(400,"اختر القروب أولًا.")
    return int(val)


def require_item(db, gid, key, admin):
    if type(key) is not int or not 0<key<2**53: raise Problem(404,"العنصر غير موجود.")
    row = db.execute("SELECT * FROM memory_items WHERE gid=? AND id=?", (gid,key)).fetchone()
    if not row or (row["state"]!="live" and not admin):
        raise Problem(404,"العنصر غير موجود.")
    return row


def operation(db, uid, action, payload, member, send_file):
    if action=="groups":
        groups = db.execute("SELECT g.* FROM memory_groups g JOIN memory_opened o USING(gid) WHERE o.uid=? ORDER BY o.visited DESC LIMIT 24", (uid,)).fetchall()
        def check(row):
            try:return {"id":str(row["gid"]),"name":row["name"]} if member(row["gid"],uid) else None
            except Problem:return None
        with ThreadPoolExecutor(max_workers=6) as pool:
            return {"groups":[x for x in pool.map(check,groups) if x]}
    gid = group_id(payload)
    group = db.execute("SELECT name FROM memory_groups WHERE gid=?", (gid,)).fetchone()
    permission = member(gid,uid) if group else ""
    if not permission:raise Problem(403,"هذه المكتبة لأعضاء القروب الحاليين فقط.")
    admin = permission=="admin"
    if action=="list":
        with db:
            bind_group(db,gid,group[0],uid)
        category=payload.get("category","")
        query=normalized(web.text_field(payload.get("query",""),120))
        pending=payload.get("pending") is True and admin
        page=payload.get("page",0)
        if type(page) is not int or not 0<=page<=150:raise Problem(400,"الصفحة غير صالحة.")
        rows=[]
        for r in db.execute("SELECT id,gid,title,category,tags,kind,pinned,created,state,body,filename FROM memory_items WHERE gid=? AND state=? ORDER BY pinned DESC,created DESC,id DESC",(gid,"pending" if pending else "live")):
            if category and r["category"]!=category:continue
            if query and not all(word in normalized(" ".join(r[key] for key in ("title","tags","body","filename","category"))) for word in query.split()):continue
            rows.append(r)
        return {"items":[article(r) for r in rows[page*20:page*20+20]],"total":len(rows),"name":group[0],"admin":admin,"categories":list(CATEGORIES),
                "pending":db.execute("SELECT count(*) FROM memory_items WHERE gid=? AND state='pending'",(gid,)).fetchone()[0] if admin else 0}
    key=payload.get("id")
    if action=="open":return {"item":article(require_item(db,gid,key,admin),admin,True)}
    if action=="file":
        row=require_item(db,gid,key,admin)
        if row["kind"] not in ("photo","document"):raise Problem(404,"هذا العنصر ليس ملفًا.")
        send_file(uid, row)
        return {"ok":True}
    if action not in ("approve","edit","pin","delete"):raise Problem(404,"الإجراء غير موجود.")
    if not admin:raise Problem(403,"هذا الإجراء للمشرفين فقط.")
    db.execute("BEGIN IMMEDIATE")
    with db:
        row=require_item(db,gid,key,admin)
        if action=="delete":db.execute("DELETE FROM memory_items WHERE id=? AND gid=?",(key,gid))
        elif action=="pin":
            if row["state"]!="live":raise Problem(409,"اعتمد المحتوى قبل تثبيته.")
            db.execute("UPDATE memory_items SET pinned=? WHERE id=? AND gid=?",(not row["pinned"],key,gid))
        else:
            title=web.text_field(payload.get("title",""),90).strip()
            tags=web.text_field(payload.get("tags",""),130).strip()
            category=payload.get("category")
            if not title or not isinstance(category,str) or category not in CATEGORIES:
                raise Problem(400,"اكتب عنوانًا واختر قسمًا.")
            db.execute("UPDATE memory_items SET title=?,category=?,tags=?,state=? WHERE id=? AND gid=?",
                       (title,category,tags,"live" if action=="approve" else row["state"],key,gid))
    return {"ok":True}


def handle_get(handler,path):
    if path=="/memory":path="/memory/"
    spec=ASSETS.get(path)
    if not spec:return False
    web.send(handler,200,(BASE/spec[0]).read_bytes(),spec[1]+"; charset=utf-8")
    return True


def handle_post(handler,path,token,db_path):
    if not path.startswith("/api/memory/"):return False
    uid=web.verify_init_data(handler.headers.get("X-Telegram-Init-Data",""),token)
    if not uid:
        web.response(handler,401,{"error":"افتح ذاكرة القروب من زر البوت في تيليجرام."})
        return True
    try:
        length=int(handler.headers.get("Content-Length","0"))
        if not 2<=length<=8192:raise Problem(413,"حجم الطلب غير صالح.")
        if handler.headers.get("Content-Type","").split(";")[0].strip().lower()!="application/json":raise Problem(415,"صيغة الطلب غير صالحة.")
        payload=json.loads(handler.rfile.read(length).decode("utf-8"))
        if not isinstance(payload,dict):raise Problem(400,"طلب غير صالح.")
        with closing(connection(db_path)) as db, httpx.Client(timeout=5,trust_env=False) as client:
            def send_file(who,row):
                web.reserve_export(who)
                kind=row["kind"]
                api(client, token, "sendPhoto" if kind=="photo" else "sendDocument",
                    **{"chat_id":who,kind:row["fid"],"caption":"📚 "+row["title"],"protect_content":True})
            data=operation(db,uid,path.rsplit("/",1)[-1],payload,
                lambda gid,who:role(api(client,token,"getChatMember",chat_id=gid,user_id=who)),send_file)
        web.response(handler,200,data)
    except Problem as exc:web.response(handler,exc.status,{"error":exc.message})
    except (ValueError,UnicodeError):web.response(handler,400,{"error":"بيانات الطلب غير صالحة."})
    except Exception as exc:
        log.warning("Group memory: %s",type(exc).__name__)
        web.response(handler,503,{"error":"تعذّر فتح المكتبة الآن. حاول مجددًا."})
    return True
