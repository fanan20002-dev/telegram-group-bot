"""Scoped group reply creation, storage and delivery. Telegram file IDs, no downloads."""
from dataclasses import dataclass,field
import asyncio
import json
import logging
import re
import time
from telegram import ForceReply, InputMediaPhoto, InputMediaVideo

LOG=logging.getLogger("groupbot.group_reply")
ADD={"اضف رد","اضافة رد","اضافة رد جديد"}
EDIT={"تعديل رد","عدل رد"}
DELETE={"حذف رد","احذف رد"}
LIST={"الردود","قائمة الردود","عرض الردود"}
CANCEL={"الغاء رد","الغاء الرد","الغاء","/cancel"}
COMMANDS=ADD|EDIT|DELETE|LIST|CANCEL
MEDIA={"photo":"صورة","video":"فيديو","animation":"متحركة","voice":"بصمة صوتية","audio":"صوت","document":"ملف","sticker":"ملصق","video_note":"مقطع دائري","album":"ألبوم"}
TTL=300
MAX_PENDING=256
MAX_RULES=500

def install(db):
    cols={r[1] for r in db.execute("PRAGMA table_info(auto_replies)")}
    if "payload_json" not in cols:db.execute("ALTER TABLE auto_replies ADD COLUMN payload_json TEXT NOT NULL DEFAULT ''")
    if "exact_match" not in cols:db.execute("ALTER TABLE auto_replies ADD COLUMN exact_match INTEGER NOT NULL DEFAULT 0")
    db.execute("""CREATE TABLE IF NOT EXISTS group_reply_edits(
        chat_id INTEGER NOT NULL,user_id INTEGER NOT NULL,edit_count INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY(chat_id,user_id)) WITHOUT ROWID""")
    db.execute("""CREATE TABLE IF NOT EXISTS saved_reply_scope_controls(
        scope TEXT PRIMARY KEY CHECK(scope IN ('internal','external')),enabled INTEGER NOT NULL DEFAULT 1)""")
    db.execute("""CREATE TABLE IF NOT EXISTS saved_reply_group_controls(
        chat_id INTEGER PRIMARY KEY,enabled INTEGER NOT NULL DEFAULT 1)""")
    for scope in ("internal","external"):
        db.execute("INSERT OR IGNORE INTO saved_reply_scope_controls VALUES(?,1)",(scope,))
    db.commit()

def saved_scope_enabled(db,scope):
    if scope not in ("internal","external"):return False
    row=db.execute("SELECT enabled FROM saved_reply_scope_controls WHERE scope=?",(scope,)).fetchone()
    return bool(row and row[0])

def set_saved_scope(db,scope,enabled):
    if scope not in ("internal","external"):raise ValueError("invalid scope")
    db.execute("INSERT INTO saved_reply_scope_controls VALUES(?,?) ON CONFLICT(scope) DO UPDATE SET enabled=excluded.enabled",(scope,int(bool(enabled))))
    db.commit()

def saved_group_enabled(db,chat_id):
    row=db.execute("SELECT enabled FROM saved_reply_group_controls WHERE chat_id=?",(chat_id,)).fetchone()
    return bool(row[0]) if row else True

def set_saved_group(db,chat_id,enabled):
    db.execute("INSERT INTO saved_reply_group_controls VALUES(?,?) ON CONFLICT(chat_id) DO UPDATE SET enabled=excluded.enabled",(chat_id,int(bool(enabled))))
    db.commit()

def saved_enabled(db,chat_id):
    row=db.execute("SELECT is_external,enabled,is_member FROM external_group_control WHERE chat_id=?",(chat_id,)).fetchone()
    if not row or not row[1] or not row[2]:return False
    return saved_scope_enabled(db,"external" if row[0] else "internal") and saved_group_enabled(db,chat_id)

def normalize(text):
    text=(text or "").strip().lower()
    text=re.sub(r"[\u064b-\u065f\u0670ـ]","",text).replace("أ","ا").replace("إ","ا").replace("آ","ا").replace("ى","ي")
    text=re.sub(r"[^\w\s]"," ",text,flags=re.UNICODE)
    return re.sub(r"\s+"," ",text).strip()

def matches(needle,normalized,exact,direct_call=True):
    return bool(needle and (needle!="بوت" or direct_call) and
                (needle==normalized if exact else needle in normalized))

def valid_trigger(text):
    trigger=(text or "").strip()
    return bool(0<len(trigger)<=100 and normalize(trigger) and normalize(trigger) not in COMMANDS and not trigger.startswith("/"))

def find_trigger(db,chat_id,trigger):
    rows=db.execute("SELECT trigger_text FROM auto_replies WHERE chat_id=?",(chat_id,)).fetchall()
    if any(r[0]==trigger for r in rows):return trigger
    matches=[r[0] for r in rows if normalize(r[0])==normalize(trigger)]
    if len(matches)>1:raise ValueError("يوجد أكثر من اسم مطابق؛ استخدم الاسم كما حُفظ.")
    return matches[0] if matches else None

def media_item(msg):
    # Priority handles Telegram's animation document alias correctly.
    for kind in ("photo","video","animation","voice","audio","document","sticker","video_note"):
        obj=getattr(msg,kind,None)
        if not obj:continue
        if kind=="photo":obj=obj[-1]
        fid=getattr(obj,"file_id",None)
        if not isinstance(fid,str) or not fid or len(fid)>1024:return None
        cap=(getattr(msg,"caption",None) or "").strip()
        if len(cap)>1024:raise ValueError("التعليق على الوسائط لا يتجاوز ١٠٢٤ حرفًا.")
        return {"kind":kind,"file_id":fid,"caption":cap}
    return None

TOKENS=re.compile(r"#(?:الاسم|اليوزر|يوزره|الرسائل|الرتبه|الرتبة|النقاط|التعديل|الايدي|الايديـ|الآيدي)(?![\w])")
def render(text,values):
    return TOKENS.sub(lambda m: str(values.get(m[0],"غير متاح")),text or "")

def save_rule(db,chat_id,trigger,mode,text="",items=None):
    if not valid_trigger(trigger):raise ValueError("اسم الرد غير صالح.")
    match=find_trigger(db,chat_id,trigger)
    if mode=="add" and match:raise ValueError("هذا الاسم محفوظ بالفعل. استخدم تعديل رد.")
    if mode=="edit" and not match:raise ValueError("لم أجد اسم الرد للتعديل.")
    if mode=="add" and db.execute("SELECT COUNT(*) FROM auto_replies WHERE chat_id=?",(chat_id,)).fetchone()[0]>=MAX_RULES:
        raise ValueError("بلغ القروب الحد الأقصى للردود.")
    chosen=match or trigger
    if items:
        if not 1<=len(items)<=10:raise ValueError("الألبوم يدعم حتى عشر وسائط.")
        if len(items)>1 and any(x["kind"] not in ("photo","video") for x in items):
            raise ValueError("الألبوم يدعم الصور والفيديو فقط؛ أرسل الملف وحده.")
        payload={"kind":"album" if len(items)>1 else items[0]["kind"],"items":items}
        raw=json.dumps(payload,ensure_ascii=False,separators=(",",":"))
        text="\n".join(x["caption"] for x in items if x["caption"])[:1000]
    else:
        if not isinstance(text,str) or not text.strip() or len(text)>4000:raise ValueError("أرسل نصًا من ١ إلى ٤٠٠٠ حرف.")
        raw=""
    if mode=="edit":
        db.execute("UPDATE auto_replies SET reply_text=?,payload_json=?,exact_match=1,enabled=1 WHERE chat_id=? AND trigger_text=?",(text,raw,chat_id,chosen))
    else:
        db.execute("INSERT INTO auto_replies(chat_id,trigger_text,reply_text,enabled,payload_json,exact_match) VALUES(?,?,?,1,?,1)",(chat_id,chosen,text,raw))
    db.commit()
    return chosen

def media_label(raw):
    if not raw:return ""
    try:return MEDIA.get(json.loads(raw).get("kind"),"وسائط")
    except (TypeError,ValueError,AttributeError):return "وسائط"

def list_rows(db,chat_id):
    return db.execute("SELECT trigger_text,reply_text,enabled,payload_json FROM auto_replies WHERE chat_id=? ORDER BY trigger_text",(chat_id,)).fetchall()

def describe(reply,raw):
    label=media_label(raw)
    return ("["+label+"] "+(reply or "")[:120]).strip() if label else (reply or "")[:120]

def confirmation(db,chat_id,trigger,mode):
    row=db.execute("SELECT is_external FROM external_group_control WHERE chat_id=?",(chat_id,)).fetchone()
    scope="external" if row and row[0] else "internal"
    first="✅ تمت "+("عملية التعديل" if mode=="edit" else "الإضافة")+"."
    if not saved_scope_enabled(db,scope):
        return first+"\nالرد محفوظ، لكن الردود المحفوظة متوقفة على مستوى القروبات من المالك."
    if not saved_group_enabled(db,chat_id):
        return first+"\nالرد محفوظ، لكن الردود المحفوظة متوقفة في هذا القروب. اطلب تشغيلها من الإدارة."
    return first+"\nاكتب "+trigger+" لتجربة الرد."

async def deliver(msg,reply,raw,values):
    if not raw:
        text=render(reply,values)
        if text:await msg.reply_text(text[:4096],disable_web_page_preview=True)
        return
    data=json.loads(raw)
    items=data["items"]
    if data["kind"]=="album":
        media=[]
        for x in items:
            cls=InputMediaPhoto if x["kind"]=="photo" else InputMediaVideo
            media.append(cls(media=x["file_id"],caption=render(x.get("caption",""),values)[:1024] or None))
        await msg.reply_media_group(media=media)
        return
    item=items[0];kind=item["kind"];fid=item["file_id"]
    methods={"photo":"reply_photo","video":"reply_video","animation":"reply_animation","voice":"reply_voice","audio":"reply_audio","document":"reply_document","sticker":"reply_sticker","video_note":"reply_video_note"}
    method=getattr(msg,methods[kind])
    kwargs={kind:fid}
    if kind not in ("sticker","video_note"):kwargs["caption"]=render(item.get("caption",""),values)[:1024] or None
    await method(**kwargs)

@dataclass
class Pending:
    mode:str
    expires:float
    step:str="trigger"
    trigger:str=""
    album_id:str=""
    album:dict=field(default_factory=dict)
    task:object=None
    generation:int=0

class Wizard:
    def __init__(self):self.pending={}
    def _drop(self,key):
        p=self.pending.pop(key,None)
        if p and p.task and not p.task.done() and p.task is not asyncio.current_task():p.task.cancel()
    def _cleanup(self):
        now=time.monotonic()
        for key,p in list(self.pending.items()):
            if p.expires<now:self._drop(key)
        while len(self.pending)>=MAX_PENDING:self._drop(next(iter(self.pending)))
    async def handle(self,update,context,db,authorize,allowed_content,on_change,ensure):
        msg=getattr(update,"message",None);chat=getattr(update,"effective_chat",None);user=getattr(update,"effective_user",None)
        if not msg or not chat or not user or user.is_bot or getattr(msg,"sender_chat",None) or chat.type not in ("group","supergroup"):return False
        key=(chat.id,user.id);text=(getattr(msg,"text",None) or "").strip();command=normalize(text)
        # Slash cancel is handled separately from normalized Arabic aliases.
        if text=="/cancel":command="/cancel"
        state=self.pending.get(key)
        if state and time.monotonic()>state.expires:self._drop(key);state=None
        action="add" if command in ADD else ("edit" if command in EDIT else ("delete" if command in DELETE else ("list" if command in LIST else "")))
        if command in CANCEL:
            if state:self._drop(key);await msg.reply_text("تم إلغاء إضافة الرد.");return True
            return False
        if not action and not state:return False
        if not action and text.startswith("/"):return False
        if not await authorize(context.bot,user.id,chat.id):
            if state:self._drop(key)
            await msg.reply_text("⛔ إضافة الردود وتعديلها للمخوّلين في هذا القروب فقط.")
            return True if action else False
        if action:
            self._drop(key);ensure(chat.id)
            if action=="list":
                rows=list_rows(db,chat.id);lines=["📚 الردود المحفوظة في هذا القروب"]
                lines.extend(f"{'✅' if enabled else '⏸️'} {trigger} ← {describe(reply,raw)}" for trigger,reply,enabled,raw in rows)
                if not rows:lines.append("لا توجد ردود محفوظة.")
                lines.append("أضف رد | تعديل رد | حذف رد | إلغاء رد")
                await msg.reply_text("\n".join(lines)[:3900]);return True
            self._cleanup();self.pending[key]=Pending(action,time.monotonic()+TTL)
            await msg.reply_text("💬 أرسل اسم الرد الذي تريد "+{"add":"إضافته","edit":"تعديله","delete":"حذفه"}[action]+". مثال: كتاب",reply_markup=ForceReply(selective=True))
            return True
        if not await allowed_content(context.bot,user.id,chat.id,msg):
            self._drop(key);await msg.reply_text("⛔ المحتوى غير مسموح وفق صلاحيات النشر في هذا القروب.")
            return False
        if state.step=="trigger":
            if not valid_trigger(text):
                await msg.reply_text("أرسل اسمًا نصيًا صحيحًا للرد، أو اكتب إلغاء رد.");return True
            try:found=find_trigger(db,chat.id,text)
            except ValueError as exc:await msg.reply_text(str(exc));return True
            if state.mode=="add" and found:
                self._drop(key);await msg.reply_text("هذا الاسم محفوظ. استخدم تعديل رد لتغييره.");return True
            if state.mode in ("edit","delete") and not found:
                self._drop(key);await msg.reply_text("لم أجد ردًا بهذا الاسم.");return True
            if state.mode=="delete":
                db.execute("DELETE FROM auto_replies WHERE chat_id=? AND trigger_text=?",(chat.id,found));db.commit();on_change(chat.id,user.id,"deleted",found)
                self._drop(key);await msg.reply_text("🗑️ تم حذف الرد.");return True
            state.trigger=found or text;state.step="payload";state.expires=time.monotonic()+TTL
            await msg.reply_text("📎 أرسل الآن الرد: نص، صورة وتعليقها، فيديو، ألبوم صور، ملف أو بصمة.\nيمكنك استخدام #الاسم #اليوزر #يوزره #الرتبه #الرسائل #النقاط #التعديل. المعرّفات الرقمية محمية.",reply_markup=ForceReply(selective=True));return True
        try:item=media_item(msg)
        except ValueError as e:await msg.reply_text(str(e));return True
        album=getattr(msg,"media_group_id",None)
        if album and item and item["kind"] in ("photo","video"):
            if state.album_id and state.album_id!=str(album):
                await msg.reply_text("أنتظر اكتمال الألبوم الأول.");return True
            state.album_id=str(album);state.album[getattr(msg,"message_id",len(state.album))]=item
            if len(state.album)>10:
                self._drop(key);await msg.reply_text("الحد الأقصى للألبوم عشر وسائط.");return True
            state.generation+=1;generation=state.generation
            if state.task and not state.task.done():state.task.cancel()
            async def flush():
                try:
                    await asyncio.sleep(1.3)
                    if self.pending.get(key) is not state or state.generation!=generation:return
                    if not await authorize(context.bot,user.id,chat.id):
                        self._drop(key);await msg.reply_text("انتهت صلاحية إدارة الرد.");return
                    if self.pending.get(key) is not state or state.generation!=generation:return
                    saved=save_rule(db,chat.id,state.trigger,state.mode,items=[x[1] for x in sorted(state.album.items())])
                    self._drop(key);on_change(chat.id,user.id,"edited" if state.mode=="edit" else "added",saved)
                    await msg.reply_text(confirmation(db,chat.id,saved,state.mode))
                except asyncio.CancelledError:raise
                except ValueError as exc:self._drop(key);await msg.reply_text(str(exc))
                except Exception: self._drop(key);LOG.warning("Group reply album save failed");await msg.reply_text("تعذر حفظ الألبوم، حاول مرة أخرى.")
            state.task=asyncio.create_task(flush());return True
        if state.album_id:
            await msg.reply_text("أنتظر اكتمال الألبوم.");return True
        if not item and not text:
            await msg.reply_text("أرسل نصًا أو وسائط مدعومة.");return True
        try:
            saved=save_rule(db,chat.id,state.trigger,state.mode,text=text,items=[item] if item else None)
        except ValueError as exc:self._drop(key);await msg.reply_text(str(exc));return True
        except Exception:self._drop(key);LOG.warning("Group reply save failed");await msg.reply_text("تعذر حفظ الرد، حاول مرة أخرى.");return True
        self._drop(key);on_change(chat.id,user.id,"edited" if state.mode=="edit" else "added",saved)
        await msg.reply_text(confirmation(db,chat.id,saved,state.mode))
        return True


def diagnose_test_reply_once(db,now=None):
    """Owner-reported test group only; no messages or raw content. Preserve global off switches."""
    from datetime import datetime,timezone
    now=now or datetime.now(timezone.utc)
    if not datetime(2027,1,2,9,27,tzinfo=timezone.utc)<=now<datetime(2027,1,2,10,30,tzinfo=timezone.utc):
        return "expired"
    # The reported keyword disambiguates groups named تجربة; the existing
    # test quiz job is an additional verified binding, never a guessed ID.
    rows=db.execute("""SELECT e.chat_id,e.is_external,e.title,w.title
        FROM external_group_control e LEFT JOIN watched_groups w ON w.chat_id=e.chat_id
        WHERE e.enabled=1 AND e.is_member=1""").fetchall()
    titled={cid:scope for cid,scope,title,old_title in rows
            if any(normalize(t) in ("تجربه","تجربة") for t in (title,old_title) if t)}
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='scheduled_quiz_jobs'").fetchone():
        past=db.execute("SELECT chat_id FROM scheduled_quiz_jobs WHERE id=?",("4c299f22-bbe6-4e78-9e63-1ed238983fe7",)).fetchone()
        if past:
            for cid,scope,_title,_old in rows:
                if cid==past[0]:titled[cid]=scope
    matches=[]
    for cid,scope in titled.items():
        found=[r for r in db.execute("SELECT trigger_text,enabled,exact_match,LENGTH(reply_text),LENGTH(payload_json) FROM auto_replies WHERE chat_id=?",(cid,)).fetchall()
               if normalize(r[0])==normalize("تقويم جامعي") and r[2]]
        if len(found)==1:matches.append((cid,scope,found[0]))
    if len(matches)!=1:return f"test_rule_not_unique named_candidates={len(titled)} exact_candidates={len(matches)}"
    cid,scope,rule=matches[0]
    found=[rule]
    _,enabled,exact,text_len,payload_len=found[0]
    local=db.execute("SELECT enabled FROM auto_reply_settings WHERE chat_id=?",(cid,)).fetchone()
    global_row=db.execute("SELECT enabled FROM owner_global_feature_controls WHERE scope=? AND feature='auto_replies'",
                         ("external" if scope else "internal",)).fetchone()
    global_on=bool(not global_row or global_row[0]);local_on=bool(local and local[0])
    current=saved_enabled(db,cid)
    return f"scope={'external' if scope else 'internal'} rule_enabled={bool(enabled)} exact={bool(exact)} content_present={bool(text_len or payload_len)} legacy_local={local_on} legacy_global={global_on} saved_enabled={current}"
