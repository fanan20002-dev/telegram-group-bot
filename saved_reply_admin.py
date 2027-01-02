"""Private, owner/deputy-only authoring of public exact replies in internal groups."""
import asyncio
from contextlib import contextmanager
import time
from telegram import InlineKeyboardButton as Button, InlineKeyboardMarkup as Markup
import group_reply_wizard as rules

PREFIX = "sra:"
KEY = "saved_reply_admin"
PAGE = 12
TTL = 600


def allowed_rows(db, uid, owner_id, rows):
    if uid == owner_id:
        return list(rows)
    if not db.execute("SELECT 1 FROM deputy_owners WHERE user_id=?", (uid,)).fetchone():
        return []
    # An independently granted reply permission or existing owner-granted group
    # settings permission suffices. Explicit group denials always apply per capability.
    grants = db.execute("SELECT capability,chat_id FROM staff_capabilities WHERE user_id=? "
                        "AND granted_by=? AND capability IN ('settings','saved_replies')",
                        (uid, owner_id)).fetchall()
    denials = set(db.execute("SELECT capability,chat_id FROM staff_capability_denials WHERE user_id=? "
                             "AND capability IN ('settings','saved_replies')", (uid,)).fetchall())
    return [(cid, title) for cid, title in rows if any(
        (gid == 0 or gid == cid) and (cap, cid) not in denials for cap, gid in grants)]


def private(update):
    chat, user = update.effective_chat, update.effective_user
    return bool(chat and user and chat.type == "private" and chat.id == user.id and not user.is_bot)


def keyboard(rows):
    return Markup(rows)


def back_button():
    return [Button("⬅️ رجوع إلى القروبات", callback_data=PREFIX+"open")]


def scope_page(rows, all_count, page=0):
    pages = max(1, (len(rows)+PAGE-1)//PAGE)
    page = max(0, min(page,pages-1))
    buttons = []
    if rows and len(rows)==all_count:
        buttons.append([Button(f"🏠 جميع القروبات الداخلية · {len(rows)}",callback_data=PREFIX+"scope:all")])
    for cid, title in rows[page*PAGE:(page+1)*PAGE]:
        buttons.append([Button("💬 "+str(title or "قروب داخلي")[:50],callback_data=PREFIX+f"scope:{cid}")])
    nav=[]
    if page: nav.append(Button("⬅️ السابق",callback_data=PREFIX+f"page:{page-1}"))
    if page+1<pages: nav.append(Button("التالي ➡️",callback_data=PREFIX+f"page:{page+1}"))
    if nav:buttons.append(nav)
    buttons.append([Button("⬅️ لوحة الإدارة",callback_data="home")])
    return keyboard(buttons)


def active_state(context):
    state=context.user_data.get(KEY)
    if state and state["expires"]>time.monotonic():
        return state
    if state:
        clear(context)
    return None


def clear(context):
    state=context.user_data.pop(KEY,None)
    task=state.get("task") if state else None
    if task and not task.done() and task is not asyncio.current_task():
        task.cancel()


def exact_row(db,cid,trigger):
    match=rules.find_trigger(db,cid,trigger)
    if match is None:return None
    row=db.execute("SELECT exact_match FROM auto_replies WHERE chat_id=? AND trigger_text=?",(cid,match)).fetchone()
    return (match,bool(row and row[0]))


@contextmanager
def transaction(db):
    # Production uses a thread-local SQLite facade; special methods are not forwarded.
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


def apply(db,targets,mode,trigger,text="",items=None):
    """Save only targeted groups. Never replace an existing rule on add or touch
    legacy rules on edit/delete. Commit the entire batch once before invalidation."""
    done=[];skips=0;disabled=0
    with transaction(db):
        for cid in targets:
            try:found=exact_row(db,cid,trigger)
            except ValueError:
                skips+=1;continue
            if (mode=="add" and found) or (mode!="add" and (not found or not found[1])):
                skips+=1;continue
            if mode=="delete":
                db.execute("DELETE FROM auto_replies WHERE chat_id=? AND trigger_text=? AND exact_match=1",(cid,found[0]))
                done.append((cid,found[0]))
            else:
                try:saved=rules.save_rule(db,cid,trigger,mode,text=text,items=items,commit=False)
                except ValueError:
                    skips+=1;continue
                done.append((cid,saved))
                disabled+=not rules.saved_enabled(db,cid)
    return done,skips,disabled


class Admin:
    def __init__(self,db,owner_id,group_rows,on_change,answer):
        self.db=db;self.owner_id=owner_id;self.group_rows=group_rows
        self.on_change=on_change;self.answer=answer

    def rows(self,uid):
        return allowed_rows(self.db,uid,self.owner_id,self.group_rows())

    def targets(self,uid,state):
        current={cid for cid,_ in self.rows(uid)}
        # Do not silently modify partially authorized groups after a revocation.
        return list(state["targets"]) if set(state["targets"])<=current and current else None

    async def callback(self,update,context):
        q=update.callback_query
        if not private(update):
            await self.answer(q,"إدارة الردود المحفوظة من خاص البوت فقط.",show_alert=True);return
        uid=update.effective_user.id
        rows=self.rows(uid)
        if not rows:
            clear(context);await self.answer(q,"هذه الخدمة للمالك والنائب الحاصل على صلاحية الردود.",show_alert=True);return
        action=q.data[len(PREFIX):]
        await self.answer(q)
        if action=="open" or action.startswith("page:"):
            clear(context)
            context.user_data.pop("owner_autoreply_state",None)
            try:page=int(action.split(":")[1]) if action.startswith("page:") else 0
            except ValueError:page=0
            await q.edit_message_text("💬 مركز الردود المحفوظة\n\nاختر القروب الداخلي أو جميع القروبات الداخلية. الرد يظهر عند كتابة اسمه فقط داخل القروب، ولا يُرسل مسبقًا.",
                                      reply_markup=scope_page(rows,len(self.group_rows()),page));return
        if action.startswith("scope:"):
            clear(context);scope=action.split(":",1)[1];titles=dict(rows)
            if scope=="all":
                if len(rows)!=len(self.group_rows()):
                    await q.edit_message_text("ليس لديك صلاحية جميع القروبات الداخلية.",reply_markup=keyboard([back_button()]));return
                ids=list(titles);label=f"جميع القروبات الداخلية · {len(ids)}"
            else:
                try:cid=int(scope)
                except ValueError:return
                if cid not in titles:
                    await q.edit_message_text("القروب غير متاح لك.",reply_markup=keyboard([back_button()]));return
                ids=[cid];label=str(titles[cid])
            context.user_data[KEY]={"targets":ids,"label":label,"step":"choose","expires":time.monotonic()+TTL}
            buttons=[[Button("➕ أضف رد",callback_data=PREFIX+"mode:add")],
                     [Button("✏️ تعديل رد",callback_data=PREFIX+"mode:edit"),Button("🗑️ حذف رد",callback_data=PREFIX+"mode:delete")],
                     [Button("📋 عرض الردود المحفوظة",callback_data=PREFIX+"list")],back_button()]
            await q.edit_message_text(f"💬 الردود المحفوظة\n📍 {label}\n\nاختر الإجراء المطلوب.",reply_markup=keyboard(buttons));return
        state=active_state(context)
        if not state or not self.targets(uid,state):
            clear(context);await q.edit_message_text("انتهت العملية أو تغيّرت الصلاحية. اختر القروب مرة أخرى.",reply_markup=keyboard([back_button()]));return
        if action=="list":
            counts={}
            for cid in state["targets"]:
                for trigger,enabled in self.db.execute("SELECT trigger_text,enabled FROM auto_replies WHERE chat_id=? AND exact_match=1 ORDER BY trigger_text",(cid,)):
                    counts[trigger]=counts.get(trigger,0)+int(bool(enabled))
            lines=[f"📋 الردود المحفوظة\n📍 {state['label']}"]
            lines += [f"• {name} — {count} قروب مفعّل" for name,count in sorted(counts.items())] or ["لا توجد ردود محفوظة."]
            await q.edit_message_text("\n".join(lines)[:3900],reply_markup=keyboard([back_button()]));return
        if action.startswith("mode:"):
            mode=action.split(":",1)[1]
            if mode not in ("add","edit","delete"):return
            task=state.pop("task",None)
            if task and not task.done():task.cancel()
            state.pop("album_id",None);state.pop("album",None)
            state.update(mode=mode,step="trigger",expires=time.monotonic()+TTL)
            await q.edit_message_text(f"📍 {state['label']}\n\nأرسل اسم الرد الذي تريد "+{"add":"إضافته","edit":"تعديله","delete":"حذفه"}[mode]+". مثال: تقويم جامعي",
                                      reply_markup=keyboard([back_button()]));return
        if action=="confirm_delete" and state.get("step")=="confirm_delete":
            await self.finish(update.effective_message,context,uid,state);return

    async def input(self,update,context):
        state=active_state(context)
        if not state or state["step"] not in ("trigger","payload","confirm_delete") or not private(update):return False
        msg=update.effective_message;uid=update.effective_user.id
        if not self.targets(uid,state):
            clear(context);await msg.reply_text("انتهت صلاحية إحدى القروبات. أعد اختيار النطاق.");return True
        text=(msg.text or "").strip()
        if rules.normalize(text) in rules.CANCEL:
            clear(context);await msg.reply_text("تم إلغاء العملية.");return True
        if state["step"]=="confirm_delete":
            await msg.reply_text("اضغط زر تأكيد الحذف أو إلغاء العملية.");return True
        if state["step"]=="trigger":
            if not rules.valid_trigger(text):
                await msg.reply_text("أرسل اسمًا نصيًا صحيحًا للرد.");return True
            state.update(trigger=text,expires=time.monotonic()+TTL)
            if state["mode"]=="delete":
                state["step"]="confirm_delete"
                await msg.reply_text(f"حذف الرد {text} من {state['label']}؟",reply_markup=keyboard([
                    [Button("🗑️ تأكيد الحذف",callback_data=PREFIX+"confirm_delete")],back_button()]));return True
            state["step"]="payload"
            await msg.reply_text("📎 أرسل الآن الرد: نص، صورة مع تعليق، فيديو، ألبوم صور، ملف أو بصمة صوتية.\nيمكنك إرسال الرد مباشرة، وسيُحفظ في القروبات المحددة.",reply_markup=keyboard([back_button()]));return True
        try:item=rules.media_item(msg)
        except ValueError as exc:await msg.reply_text(str(exc));return True
        album=getattr(msg,"media_group_id",None)
        if album and item and item["kind"] in ("photo","video"):
            if state.get("album_id") and state["album_id"]!=str(album):
                await msg.reply_text("انتظر اكتمال الألبوم الأول.");return True
            state["album_id"]=str(album);state.setdefault("album",{})[msg.message_id]=item
            if len(state["album"])>10:
                clear(context);await msg.reply_text("الحد الأقصى للألبوم عشر وسائط.");return True
            old=state.get("task")
            if old and not old.done():old.cancel()
            async def flush():
                try:
                    await asyncio.sleep(1.3)
                    if active_state(context) is state:
                        await self.finish(msg,context,uid,state,items=[x[1] for x in sorted(state["album"].items())])
                except asyncio.CancelledError:raise
            state["task"]=asyncio.create_task(flush());return True
        if state.get("album_id"):
            await msg.reply_text("انتظر اكتمال الألبوم.");return True
        if not item and (not text or len(text)>4000):
            await msg.reply_text("أرسل نصًا من ١ إلى ٤٠٠٠ حرف أو وسائط مدعومة.");return True
        await self.finish(msg,context,uid,state,text=text,items=[item] if item else None)
        return True

    async def finish(self,msg,context,uid,state,text="",items=None):
        targets=self.targets(uid,state)
        if not targets:
            clear(context);await msg.reply_text("تغيّرت الصلاحية أو حالة قروب. لم يُحفظ أي رد.");return
        try:done,skips,disabled=apply(self.db,targets,state["mode"],state["trigger"],text,items)
        except Exception:
            clear(context);await msg.reply_text("تعذر حفظ الرد. لم تُطبّق التغييرات.");return
        clear(context)
        event={"add":"added","edit":"edited","delete":"deleted"}[state["mode"]]
        for cid,trigger in done:self.on_change(cid,uid,event,trigger)
        lines=[f"✅ تم { {'add':'حفظ','edit':'تعديل','delete':'حذف'}[state['mode']] } الرد في {len(done)} قروبًا." if done else "لم يُغيّر أي رد.",
               f"📍 {state['label']}","اسم الرد: "+state["trigger"]]
        if skips:lines.append(f"تجاوز {skips} قروبًا: الاسم موجود مسبقًا أو غير موجود للإجراء المختار.")
        if disabled:lines.append(f"الرد محفوظ لكن ميزة الردود المحفوظة متوقفة في {disabled} قروبًا.")
        if done and state["mode"]!="delete":lines.append("اكتب الاسم فقط داخل القروب لاستدعاء الرد.")
        await msg.reply_text("\n".join(lines),reply_markup=keyboard([back_button()]))
