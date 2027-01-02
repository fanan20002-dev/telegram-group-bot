"""One publication approved for the museum launch on 29 Dec 2026."""
from contextlib import contextmanager
from datetime import datetime, timezone
import asyncio
import logging

from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.error import BadRequest, Forbidden

RUN_KEY = "museum-approved-release-20261229T085441Z"
EXPIRES = datetime(2026, 12, 29, 9, 30, tzinfo=timezone.utc)
LOG = logging.getLogger("groupbot.museum_announcement")

ANNOUNCEMENT = """💎 <b>جديد في درع القروبات | حماية وخدمات</b>

📚 <b>موسوعة درع الآن ضمن التطبيقات التفاعلية</b>
تصفّح <b>٩٠٠ موضوع في ١٨ قسمًا</b>، وابحث داخل الموسوعة، وقيّم كل قسم بشكل مستقل. تظهر أسماء المراجع أسفل المواضيع الموثّقة.

<b>وش داخل الموسوعة؟</b>
• <b>العالم والسفر:</b> الدول، العملات، المدن السياحية، المعالم، وعادات الشعوب.
• <b>التاريخ والثقافة:</b> الشخصيات البارزة، القصص التاريخية، «حكاية مثل»، «رحلة كلمة»، و«يوم في حضارة» بـ٤٠ موضوعًا عن الحياة اليومية قديمًا، مع صور مرخّصة في ١٧ موضوعًا.
• <b>العلم والطبيعة:</b> الاختراعات، «كيف تحدث؟»، «كيف يُصنع؟»، عالم الكائنات، و«معلومات تحت المجهر» للتحقق من المقولات الشائعة.
• <b>تصفّح وتفاعل:</b> ٣٠ خريطة تفاعلية في «خرائط تحكي»، و٧٠ لغزًا في «ألغاز المنطق» مع تلميح وحل مشروح، وقسم «توازن نفسي» للقراءة والتثقيف.

📱 <b>التطبيقات التفاعلية</b>
التقويم الجامعي للانتظام وعن بُعد، حاسبة المعدل، جدول المتابعة، «ذكّرني»، الساعة، التقويم الهجري والميلادي، الطقس، مهام اليوم، الملاحظات، مواقيت الصلاة، الأذكار، ختم القرآن، أدوات التحويل، و«بطاقتك» للدعوات والتهاني.

🎮 <b>الألعاب والمسابقات</b>
بنك الأسئلة، مسابقة المليون، إكس أو، بلياردو 8-Ball، الكيرم، سيطرة الألوان، مزرعتي، وهروب الفقمة. العب فرديًا أو ابدأ جولة جماعية في الألعاب التي تدعمها.

🛡️ <b>حماية القروبات وإدارتها</b>
إدارة الأعضاء وطلبات الانضمام، ضبط الحماية، ومراجعة التنبيهات وسجل العمليات بحسب صلاحية كل مشرف.

<b>طريقة الاستخدام:</b> افتح البوت في الخاص واضغط «ابدأ». للموسوعة اختر <b>التطبيقات التفاعلية ← موسوعة درع</b>. وفي القروب، بعد إضافة البوت وتعيينه مشرفًا، استخدم <code>/games</code> للجولات الجماعية أو <code>/panel</code> للإدارة إذا عندك صلاحية.

⭐ تقييمك يهمّنا لتطوير البوت."""
BUTTONS = InlineKeyboardMarkup([
    [InlineKeyboardButton("📱 فتح التطبيقات التفاعلية", url="https://t.me/khaled211_bot?start=apps")],
    [InlineKeyboardButton("🎮 فتح الألعاب التفاعلية", url="https://t.me/khaled211_bot?start=games")],
])


@contextmanager
def _transaction(db):
    # The production SQLite facade forwards methods, not magic methods.
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


def _utc():
    return datetime.now(timezone.utc)


async def publish(bot, db):
    try:
        await _publish(bot, db)
    except Exception as exc:
        LOG.error("Museum launch delivery run=%s stopped error_type=%s", RUN_KEY, type(exc).__name__)
    # The historical campaign cannot be re-sent; the new approval is separate.
    from datetime import datetime as _dt
    if _dt(2026,12,30,12,20,tzinfo=timezone.utc) <= _utc() < _dt(2026,12,30,13,30,tzinfo=timezone.utc):
        from academic_news_announcement import publish as publish_academic_news
        await publish_academic_news(bot, db)
    if _dt(2026,12,30,18,56,tzinfo=timezone.utc) <= _utc() < _dt(2026,12,30,19,45,tzinfo=timezone.utc):
        from exam_results_notice import publish as publish_exam_results_notice
        await publish_exam_results_notice(bot, db)
    # The internal congratulations campaign was completed; do not run it again.
    # External congratulations were completed; do not rerun.
    # Grade table delivery already completed; never rerun it.
    if _dt(2026,12,31,20,28,17,tzinfo=timezone.utc) <= _utc() < _dt(2026,12,31,21,30,tzinfo=timezone.utc):
        from staff_thanks_notice import publish as publish_staff_thanks
        await publish_staff_thanks(bot, db)

    if _dt(2027,1,2,8,13,tzinfo=timezone.utc) <= _utc() < _dt(2027,1,2,9,30,tzinfo=timezone.utc):
        from academic_news_announcement import publish_month
        await publish_month(bot, db)

    from staff_hierarchy_notice import publish as publish_staff_hierarchy
    await publish_staff_hierarchy(bot, db)


async def _publish(bot, db):
    if _utc() >= EXPIRES:
        return
    me = await bot.get_me()
    if (me.username or "").lower() != "khaled211_bot":
        LOG.error("Museum launch delivery run=%s identity_mismatch", RUN_KEY)
        return
    # Match the existing recurring announcement's active group scope, excluding channels.
    candidates = {
        int(cid): int(ext) for cid, ext in db.execute(
            """SELECT e.chat_id, e.is_external
               FROM external_group_control e
               LEFT JOIN watched_groups w ON w.chat_id=e.chat_id
               WHERE e.is_external IN (0,1) AND e.is_member=1 AND e.enabled=1
                 AND (e.is_external=1 OR w.chat_id IS NOT NULL)"""
        ).fetchall() if int(cid) < 0
    }
    if not candidates:
        LOG.info("Museum launch delivery run=%s empty", RUN_KEY)
        return
    # Durable campaign-level claim ensures a restart never resends a possibly received post.
    with _transaction(db):
        db.execute("CREATE TABLE IF NOT EXISTS bot_ad_manual_runs(ad_date TEXT PRIMARY KEY, claimed_at TEXT NOT NULL)")
        claim = db.execute(
            "INSERT OR IGNORE INTO bot_ad_manual_runs(ad_date,claimed_at) VALUES(?,?)",
            (RUN_KEY, _utc().isoformat()),
        )
        if claim.rowcount != 1:
            prior = {}
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='museum_release_receipts'").fetchone():
                prior = {int(cid): (status, mid) for cid, status, mid in db.execute(
                    "SELECT chat_id,status,message_id FROM museum_release_receipts WHERE run_key=?", (RUN_KEY,)
                ).fetchall()}
            inside = sum(1 for cid, (status, mid) in prior.items() if cid in candidates and not candidates[cid] and status == "sent" and mid is not None)
            outside = sum(1 for cid, (status, mid) in prior.items() if cid in candidates and candidates[cid] and status == "sent" and mid is not None)
            LOG.info(
                "Museum launch delivery run=%s prior_receipts intended=%d inside=%d outside=%d failed=%d unknown=%d unreconciled=%d",
                RUN_KEY, len(candidates), inside, outside, sum(x[0]=="failed" for x in prior.values()),
                sum(x[0]=="unknown" for x in prior.values()), len(set(candidates)-set(prior)),
            )
            return
        db.execute("""CREATE TABLE IF NOT EXISTS museum_release_receipts(
            run_key TEXT NOT NULL, chat_id INTEGER NOT NULL, status TEXT NOT NULL, message_id INTEGER,
            PRIMARY KEY(run_key,chat_id)) WITHOUT ROWID""")
    LOG.info("Museum launch delivery run=%s claimed intended=%d", RUN_KEY, len(candidates))
    counts = {"inside": 0, "outside": 0, "failed": 0, "unknown": 0, "skipped": 0}
    for chat_id, outside in sorted(candidates.items()):
        if _utc() >= EXPIRES:
            counts["skipped"] += 1
            continue
        # Actual Telegram posting permission is checked in each selected group.
        try:
            member = await bot.get_chat_member(chat_id=chat_id, user_id=me.id)
            if member.status not in ("administrator", "creator"):
                counts["skipped"] += 1
                continue
        except Exception:
            counts["skipped"] += 1
            continue
        result_id = None
        try:
            result = await bot.send_message(
                chat_id=chat_id, text=ANNOUNCEMENT, parse_mode="HTML",
                disable_web_page_preview=True, reply_markup=BUTTONS,
            )
            result_id = result.message_id
            status = "sent"
            counts["outside" if outside else "inside"] += 1
        except (BadRequest, Forbidden):
            status = "failed"
            counts["failed"] += 1
        except Exception:
            # No retry if transport/result was ambiguous.
            status = "unknown"
            counts["unknown"] += 1
        with _transaction(db):
            db.execute("INSERT INTO museum_release_receipts VALUES(?,?,?,?)",
                       (RUN_KEY, chat_id, status, result_id))
        await asyncio.sleep(.17)
    LOG.info(
        "Museum launch delivery run=%s complete intended=%d inside=%d outside=%d failed=%d unknown=%d skipped=%d",
        RUN_KEY,len(candidates),counts["inside"], counts["outside"], counts["failed"], counts["unknown"], counts["skipped"],
    )
