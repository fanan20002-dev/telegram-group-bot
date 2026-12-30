"""Scoped moderation UI: known active mutes and reply-based member identification."""
import time,json,logging
from datetime import datetime,timezone
from telegram import InlineKeyboardButton,InlineKeyboardMarkup,ChatPermissions
from telegram.constants import ChatType
from telegram.error import BadRequest
log=logging.getLogger("groupbot.moderation.panel")
CORE=None
PENDING={}
def install(g):
    global CORE
    CORE=g
def db():return CORE["db"]
def btn(t,d):return InlineKeyboardButton(t,callback_data=d)
def kb(rows):return InlineKeyboardMarkup(rows)
def name(raw,uid):return " ".join(str(raw or f"عضو {uid}").split())[:55]
async def allowed(bot,actor,cid,action="unmute"):
    if not actor or actor<=0:return False
    ext=CORE["external_group_info"](cid)
    if ext and ext[0]:
        # Preserve isolated external workspaces; central game controls do not grant member moderation.
        if not CORE["external_group_active"](cid) or CORE["is_owner"](actor) or CORE["is_deputy_owner"](actor) or CORE["is_delegated_owner"](actor):return False
        if not CORE["external_group_cap_enabled"](cid,"members"):return False
        try:
            member=await bot.get_chat_member(chat_id=cid,user_id=actor)
            if CORE["external_owner_can"](actor,cid,"members"):
                # Verify that the local workspace belongs to the actual group creator.
                owner=db().execute("SELECT added_by FROM external_group_control WHERE chat_id=?",(cid,)).fetchone()
                if owner and (await bot.get_chat_member(chat_id=cid,user_id=int(owner[0]))).status=="creator":
                    return member.status in ("creator","administrator","member") or (member.status=="restricted" and member.is_member)
            return member.status=="creator" or (member.status=="administrator" and (action=="id" or getattr(member,"can_restrict_members",False)))
        except Exception:return False
    if not db().execute("SELECT 1 FROM watched_groups WHERE chat_id=?",(cid,)).fetchone():return False
    if CORE["is_owner"](actor):return True
    if not CORE["external_group_active"](cid) or not CORE["external_group_cap_enabled"](cid,"members"):return False
    if db().execute("SELECT 1 FROM staff_capability_denials WHERE user_id=? AND capability='members' AND chat_id=?",(actor,cid)).fetchone():return False
    if CORE["is_deputy_owner"](actor):
        return bool(CORE["can_use_capability"](actor,"members",cid) and db().execute("SELECT 1 FROM staff_capabilities WHERE user_id=? AND capability='members' AND chat_id IN (0,?) AND granted_by=?",(actor,cid,CORE["OWNER_ID"])).fetchone())
    if CORE["is_external_group_owner"](actor) or CORE["is_external_group_staff"](actor):return False
    if not await CORE["can_access_group"](bot,actor,cid):return False
    if CORE["can_use_capability"](actor,"members",cid) or CORE["has_group_permission"](cid,actor,"unmute"):return True
    # Genuine Telegram administrators need the restriction privilege for unmute.
    try:
        member=await bot.get_chat_member(chat_id=cid,user_id=actor)
        return member.status=="creator" or (member.status=="administrator" and (action=="id" or getattr(member,"can_restrict_members",False)))
    except Exception:return False
def back(cid,private=False):
    ext=CORE["external_group_info"](cid)
    return f"xowner_group:{cid}" if private and ext and ext[0] else f"admin_group:{cid}" if private else f"group_panel_admin:{cid}"
def entries(cid):
    now=int(time.time());items={}
    for uid,when in db().execute("SELECT user_id,muted_at FROM group_mutes WHERE chat_id=?",(cid,)):
        items[int(uid)]={"reason":["كتم إداري"],"expiry":None,"at":when,"manual":True}
    for uid,reason,until,at in db().execute("SELECT user_id,reason,muted_until,created_at FROM automatic_mutes WHERE chat_id=? AND status='active'",(cid,)):
        try:exp=int(datetime.fromisoformat(until.replace("Z","+00:00")).timestamp())
        except Exception:exp=None
        e=items.setdefault(int(uid),{"reason":[],"expiry":exp,"at":at,"manual":False})
        e["reason"].append("حماية: "+(reason or "مخالفة")[:90])
        if not e["manual"]:
            e["expiry"]=max(e["expiry"] or 0,exp or 0) or None
    for uid,exp,game in db().execute("SELECT user_id,expires_at,game FROM tg_arcade_v4_mutes WHERE chat_id=? AND expires_at>?",(cid,now)):
        e=items.setdefault(int(uid),{"reason":[],"expiry":exp,"at":"","manual":False})
        e["reason"].append("لعبة: "+("كرسي الاعتراف" if game=="chair" else "تحدي المتسابقين" if game=="duel" else game))
        if not e["manual"]:e["expiry"]=max(e["expiry"] or 0,int(exp))
    return sorted(items.items(),key=lambda r:(r[1]["expiry"] is None,r[1]["expiry"] or 0,r[0]),reverse=True)
def time_left(exp):
    if exp is None:return "غير محدد"
    n=max(0,exp-int(time.time()));days,rem=divmod(n,86400);hours,rem=divmod(rem,3600);minutes=rem//60
    if not n:return "انتهت المدة (بانتظار التحقق)"
    return (f"{days} يوم " if days else "")+(f"{hours} ساعة " if hours else "")+f"{max(1,minutes)} دقيقة"
async def list_card(bot,cid,page,private=False):
    rows=entries(cid);page=max(0,min(page,max(0,(len(rows)-1)//8)))
    text=[f"🔇 قائمة المكتومين — {len(rows)} سجل نشط","تعرض الحالات المسجلة لدى البوت في هذا القروب فقط.",""]
    buttons=[]
    for uid,item in rows[page*8:page*8+8]:
        prof=db().execute("SELECT display_name FROM member_activity WHERE chat_id=? AND user_id=?",(cid,uid)).fetchone()
        fallback=prof[0] if prof else None
        member=None
        try:member=await bot.get_chat_member(chat_id=cid,user_id=uid)
        except Exception:pass
        nm=name(getattr(getattr(member,"user",None),"full_name",None) or fallback,uid)
        status=getattr(member,"status",None)
        still= status is None or (status=="restricted" and not getattr(member,"can_send_messages",False))
        text.append(f"👤 {nm}\n🆔 {uid}\nالسبب: {'؛ '.join(item['reason'])}\nالمدة: {time_left(item['expiry'])}"+("\nتقييد الكتابة غير ظاهر حاليًا في Telegram." if not still else "")+"\n")
        if still:buttons.append([btn(f"🔊 فك كتم {nm[:30]}",f"ax:mod:ask:{cid}:{uid}:{page}")])
    if not rows:text.append("لا توجد حالات كتم مسجلة.")
    nav=[]
    if page:nav.append(btn("◀️ السابق",f"ax:mod:list:{cid}:{page-1}"))
    nav.append(btn("🔄 تحديث",f"ax:mod:list:{cid}:{page}"))
    if (page+1)*8<len(rows):nav.append(btn("التالي ▶️",f"ax:mod:list:{cid}:{page+1}"))
    buttons.extend([nav,[btn("⬅️ رجوع",back(cid,private))]])
    return "\n".join(text)[:4000],kb(buttons)
async def release(bot,cid,uid,actor):
    if not await allowed(bot,actor,cid,"unmute"):raise PermissionError("صلاحيتك غير متاحة")
    rec=dict(entries(cid)).get(uid)
    if not rec:raise ValueError("لا يوجد كتم مسجل لهذا العضو أو انتهت مدته.")
    m=await bot.get_chat_member(chat_id=cid,user_id=uid)
    if m.status in ("kicked","left","creator","administrator"):raise ValueError("العضو ليس مكتومًا قابلًا لفك الكتم.")
    # Restore current group defaults, or recorded pre-warning permissions, never global group settings.
    info=await bot.get_chat(cid);permissions=getattr(info,"permissions",None)
    previous=db().execute("SELECT original_permissions_json FROM automatic_mutes WHERE chat_id=? AND user_id=? AND status='active'",(cid,uid)).fetchone()
    if previous and previous[0] and not rec["manual"]:
        try:permissions=ChatPermissions(**json.loads(previous[0]))
        except Exception:pass
    if permissions is None:raise RuntimeError("تعذر التحقق من صلاحيات العضو السابقة.")
    if not await allowed(bot,actor,cid,"unmute"):raise PermissionError("صلاحيتك غير متاحة")
    if m.status=="restricted" and not getattr(m,"can_send_messages",False):
        result=await bot.restrict_chat_member(chat_id=cid,user_id=uid,permissions=permissions,use_independent_chat_permissions=True)
        if result is False:raise RuntimeError("لم يؤكد Telegram فك الكتم.")
    db().execute("DELETE FROM group_mutes WHERE chat_id=? AND user_id=?",(cid,uid))
    db().execute("DELETE FROM tg_arcade_v4_mutes WHERE chat_id=? AND user_id=?",(cid,uid))
    db().execute("UPDATE automatic_mutes SET status='completed',updated_at=? WHERE chat_id=? AND user_id=? AND status='active'",(CORE["now"](),cid,uid))
    # The existing worker restores suspended local roles according to its own policy.
    db().execute("UPDATE automatic_role_suspensions SET restore_at=? WHERE chat_id=? AND user_id=? AND status='active'",(datetime.now(timezone.utc).isoformat(timespec="seconds"),cid,uid))
    db().commit()
    CORE["log_action"](cid,actor,"panel_unmute",str(uid))
async def send_identity_private(bot,actor,target):
    """Deliver a permission-checked member lookup only to the requesting actor."""
    uname="@"+target.username if getattr(target,"username",None) else "غير متوفر"
    try:
        await bot.send_message(chat_id=actor,text=f"🆔 رقم العضو: {target.id}\n👤 الاسم: {name(target.full_name,target.id)}\n🔗 المستخدم: {uname}",
                               reply_markup=kb([[btn("📋 نسخ ID",f"copy_user_id:{target.id}")]]))
        return True
    except Exception as exc:
        log.info("Private member lookup unavailable (%s)",type(exc).__name__)
        return False

async def hide_legacy_group_id_button(q):
    # Telegram inline keyboards are shared. Remove the obsolete button if
    # someone clicks a previously sent bot menu; never republish the menu.
    markup=getattr(getattr(q,"message",None),"reply_markup",None)
    if not markup:return
    rows=[[b for b in row if not (getattr(b,"callback_data",None) or "").startswith("ax:mod:id:")] for row in markup.inline_keyboard]
    rows=[row for row in rows if row]
    if sum(map(len,rows))==sum(map(len,markup.inline_keyboard)):return
    try:await q.edit_message_reply_markup(reply_markup=kb(rows) if rows else None)
    except Exception:pass

async def callback(up,ctx,parts):
    q,user,chat=up.callback_query,up.effective_user,up.effective_chat
    if len(parts)<4 or not chat or not user:return await q.answer("زر غير صالح.")
    act=parts[2]
    try:cid=int(parts[3])
    except ValueError:return await q.answer("بيانات غير صحيحة.")
    private=chat.type==ChatType.PRIVATE
    if not private and (chat.type not in (ChatType.GROUP,ChatType.SUPERGROUP) or chat.id!=cid):return await q.answer("هذا الزر لقروب آخر.",show_alert=True)
    if act=="id" and not private:
        await hide_legacy_group_id_button(q)
    if not await allowed(ctx.bot,user.id,cid,"id" if act=="id" else "unmute"):return await q.answer("لا تملك الصلاحية لهذا القروب.",show_alert=True)
    if act=="id":
        # Per-user per-group request, expires; no public capture of unrelated replies.
        now=time.monotonic()
        for key,exp in list(PENDING.items()):
            if exp<now:PENDING.pop(key,None)
        try:
            await ctx.bot.send_message(chat_id=user.id,text="🪪 انتقل إلى القروب المطلوب، وردّ على رسالة العضو واكتب ID خلال 3 دقائق. يمكنك أيضًا استخدام /id بالرد على رسالته.")
        except Exception:
            return await q.answer("افتح البوت في الخاص واضغط «ابدأ»، ثم أعد المحاولة.",show_alert=True)
        PENDING[(cid,user.id)]=now+180
        return await q.answer("تم تجهيز الاستخراج في الخاص.")
    if act=="list":
        try:page=max(0,int(parts[4])) if len(parts)>4 else 0
        except ValueError:return await q.answer("صفحة غير صالحة.")
        await q.answer()
        text,markup=await list_card(ctx.bot,cid,page,private)
        if not await allowed(ctx.bot,user.id,cid):return
        try:await q.edit_message_text(text,reply_markup=markup)
        except BadRequest as exc:
            if "not modified" not in str(exc).lower():raise
        return
    if act not in ("ask","release") or len(parts)!=6:return await q.answer("إجراء غير صالح.")
    try:uid=int(parts[4]);page=max(0,int(parts[5]))
    except ValueError:return await q.answer("إجراء غير صالح.")
    if act=="ask":
        if uid not in dict(entries(cid)):return await q.answer("انتهت حالة الكتم.",show_alert=True)
        await q.answer()
        return await q.edit_message_text(f"هل تريد فك كتم العضو {uid} في هذا القروب فقط؟",reply_markup=kb([[btn("✅ تأكيد فك الكتم",f"ax:mod:release:{cid}:{uid}:{page}")],[btn("⬅️ إلغاء",f"ax:mod:list:{cid}:{page}")]]))
    try:await release(ctx.bot,cid,uid,user.id)
    except Exception as exc:
        log.warning("Panel unmute failed (%s)",type(exc).__name__);return await q.answer("تعذر فك الكتم؛ تحقق من الصلاحيات وحالة العضو.",show_alert=True)
    await q.answer("تم فك الكتم.",show_alert=True)
    text,markup=await list_card(ctx.bot,cid,page,private);await q.edit_message_text(text,reply_markup=markup)
async def handle_text(up,ctx):
    chat,user,msg=up.effective_chat,up.effective_user,up.effective_message
    if not chat or not user or not msg or chat.type not in (ChatType.GROUP,ChatType.SUPERGROUP):return False
    if (msg.text or "").strip().lower() not in ("id","ايدي","آيدي","استخراج id"):return False
    key=(chat.id,user.id);expiry=PENDING.get(key,0)
    if expiry<time.monotonic():
        PENDING.pop(key,None);return False
    reply=getattr(msg,"reply_to_message",None);target=getattr(reply,"from_user",None)
    if not target or getattr(reply,"sender_chat",None):return True
    if not await allowed(ctx.bot,user.id,chat.id,"id"):
        PENDING.pop(key,None);return True
    PENDING.pop(key,None)
    if not await send_identity_private(ctx.bot,user.id,target):
        await msg.reply_text("افتح البوت في الخاص واضغط «ابدأ»، ثم أعد المحاولة.")
    return True
