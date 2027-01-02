"""One academic news publication explicitly requested on 30 Dec 2026."""
from contextlib import contextmanager
from datetime import datetime, timezone
import asyncio
import logging

from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.error import BadRequest, Forbidden, RetryAfter

CAMPAIGN_ID = "academic-news-approved-20261230T122040Z"
EXPIRES = datetime(2026, 12, 30, 13, 30, tzinfo=timezone.utc)
LOG = logging.getLogger("groupbot.academic_news")

ANNOUNCEMENT = """🔴 <b>خبر | إعلان صدور التقويم الجامعي</b>

🎓 <b>جامعة الملك فيصل</b>
التعليم عن بُعد – الفصل الدراسي الثاني لعام ١٤٤٨هـ

أُعلن التقويم الجامعي للفصل القادم. إليكم أبرز المواعيد الأكاديمية خلال الشهر المقبل، مرتبة بالتاريخ الميلادي والهجري:

━━━━━━━━━━━━━━━
🟢 <b>المواعيد المتاحة حاليًا</b>

🎓 <b>طلب نقطة الخروج (الدبلوم المشارك)</b>
ميلادي: <b>٢٠٢٦/١٢/٢٠م إلى ٢٠٢٧/٠١/٢٠م</b>
هجري: <b>١٤٤٨/٠٧/١١هـ إلى ١٤٤٨/٠٨/١٢هـ</b>

🔄 <b>طلبات العودة للدراسة</b>
للمؤجلين والمعتذرين والمنقطعين.
ميلادي: <b>٢٠٢٦/١٢/٢٧م إلى ٢٠٢٧/٠١/١٤م</b>
هجري: <b>١٤٤٨/٠٧/١٨هـ إلى ١٤٤٨/٠٨/٠٦هـ</b>

━━━━━━━━━━━━━━━
📅 <b>المواعيد القادمة</b>

📝 <b>تغيير التخصص، وتأجيل الدراسة، وطلب فرصة إضافية لمن لديه ٣ إنذارات أكاديمية</b>
ميلادي: <b>٢٠٢٧/٠١/٠٣م إلى ٢٠٢٧/٠١/١٤م</b>
هجري: <b>١٤٤٨/٠٧/٢٥هـ إلى ١٤٤٨/٠٨/٠٦هـ</b>

📋 <b>تسجيل المقررات الدراسية</b>
ميلادي: <b>٢٠٢٧/٠١/١٠م إلى ٢٠٢٧/٠١/١٤م</b>
هجري: <b>١٤٤٨/٠٨/٠٢هـ إلى ١٤٤٨/٠٨/٠٦هـ</b>
⏰ يبدأ الأحد الساعة ٦ مساءً وينتهي الخميس الساعة ٦ مساءً.

💳 <b>طلب الإعفاء من الرسوم للمشمولين بالضمان الاجتماعي</b>
ميلادي: <b>٢٠٢٧/٠١/١٠م إلى ٢٠٢٧/٠١/١٤م</b>
هجري: <b>١٤٤٨/٠٨/٠٢هـ إلى ١٤٤٨/٠٨/٠٦هـ</b>

📚 <b>بداية الدراسة للفصل الثاني</b>
الأحد
ميلادي: <b>٢٠٢٧/٠١/١٧م</b>
هجري: <b>١٤٤٨/٠٨/٠٩هـ</b>

🔙 <b>طلبات الانسحاب والاعتذار مع استرداد ١٠٠٪ من الرسوم</b>
ميلادي: <b>٢٠٢٧/٠١/١٧م إلى ٢٠٢٧/٠٢/٠٤م</b>
هجري: <b>١٤٤٨/٠٨/٠٩هـ إلى ١٤٤٨/٠٨/٢٧هـ</b>

🏫 <b>اختيار مراكز الاختبارات النهائية</b>
ميلادي: <b>٢٠٢٧/٠١/١٧م إلى ٢٠٢٧/٠٢/٠٧م</b>
هجري: <b>١٤٤٨/٠٨/٠٩هـ إلى ١٤٤٨/٠٨/٣٠هـ</b>

🎓 <b>تعبئة نماذج الخريجين المتوقع تخرجهم</b>
ميلادي: <b>٢٠٢٧/٠١/١٧م إلى ٢٠٢٧/٠٣/٠٤م</b>
هجري: <b>١٤٤٨/٠٨/٠٩هـ إلى ١٤٤٨/٠٩/٢٥هـ</b>

━━━━━━━━━━━━━━━
نتمنى للجميع فصلًا دراسيًا موفقًا ومليئًا بالنجاح 🌷

المصدر: التقويم الرسمي لجامعة الملك فيصل.
يمكن متابعة المواعيد والتحديثات مباشرة من التقويم الجامعي داخل التطبيقات التفاعلية لبوت درع القروبات."""
BUTTONS = InlineKeyboardMarkup([
    [InlineKeyboardButton("📅 التقويم الجامعي الرسمي", url="https://www.kfu.edu.sa/ar/Deans/E-Learning/Documents/Interactive_Calender/calander_1448_term.html")],
    [InlineKeyboardButton("📱 التطبيقات التفاعلية", url="https://t.me/khaled211_bot?start=apps")],
])

MONTH_CAMPAIGN_ID = "academic-month-approved-20270102T081354Z"
MONTH_START = datetime(2027, 1, 2, 8, 13, tzinfo=timezone.utc)
MONTH_EXPIRES = datetime(2027, 1, 2, 9, 30, tzinfo=timezone.utc)
MONTH_ANNOUNCEMENT = """🎓 <b>التقويم الجامعي للدبلوم عن بُعد</b>
جامعة الملك فيصل | الفصل الدراسي الثاني ١٤٤٨هـ
━━━━━━━━━━━━━━

📝 <b>تغيير التخصص وتأجيل الدراسة وطلب فرصة إضافية لمن لديه ٣ إنذارات أكاديمية</b>
<b>03/01/2027م – 14/01/2027م</b>
<b>25/07/1448هـ – 06/08/1448هـ</b>

📚 <b>تسجيل المقررات الدراسية</b>
<b>10/01/2027م – 14/01/2027م</b>
<b>02/08/1448هـ – 06/08/1448هـ</b>
يبدأ وينتهي الساعة ٦ مساءً.

💳 <b>طلب الإعفاء من الرسوم لمستفيدي الضمان الاجتماعي</b>
<b>10/01/2027م – 14/01/2027م</b>
<b>02/08/1448هـ – 06/08/1448هـ</b>

🔄 <b>آخر موعد لطلب العودة للدراسة</b>
<b>14/01/2027م</b>
<b>06/08/1448هـ</b>

🏫 <b>بداية الدراسة</b>
<b>الأحد 17/01/2027م</b>
<b>09/08/1448هـ</b>

🎓 <b>آخر موعد لطلب نقطة الخروج (الدبلوم المشارك)</b>
<b>20/01/2027م</b>
<b>12/08/1448هـ</b>

━━━━━━━━━━━━━━
<b>المواعيد الممتدة إلى الشهر الأول من الدراسة</b>

💰 <b>الاعتذار أو الانسحاب مع استرداد ١٠٠٪ من الرسوم</b>
<b>17/01/2027م – 04/02/2027م</b>
<b>09/08/1448هـ – 27/08/1448هـ</b>

📍 <b>اختيار مراكز الاختبارات النهائية</b>
<b>17/01/2027م – 07/02/2027م</b>
<b>09/08/1448هـ – 30/08/1448هـ</b>

💳 <b>سداد الرسوم الدراسية</b>
<b>07/02/2027م – 14/02/2027م</b>
<b>30/08/1448هـ – 07/09/1448هـ</b>

📝 <b>الاعتذار أو الانسحاب مع استرداد ٥٠٪ من الرسوم</b>
<b>07/02/2027م – 17/02/2027م</b>
<b>30/08/1448هـ – 10/09/1448هـ</b>

🔒 <b>منع دخول الأنظمة لمن لم يسدد الرسوم</b>
<b>15/02/2027م</b>
<b>08/09/1448هـ</b>

📖 <b>الانسحاب من مقرر أو أكثر دون استرداد الرسوم</b>
<b>15/02/2027م – 18/02/2027م</b>
<b>08/09/1448هـ – 11/09/1448هـ</b>

🎓 <b>تعبئة نماذج الخريجين المتوقع تخرجهم</b>
<b>17/01/2027م – 04/03/2027م</b>
<b>09/08/1448هـ – 25/09/1448هـ</b>

━━━━━━━━━━━━━━
🛡️ <b>درع القروبات | حماية وخدمات</b>
📱 جميع المواعيد وتحديثاتها تجدونها في التقويم الجامعي داخل بوت درع القروبات، مع التطبيقات التفاعلية التي تسهّل رحلتكم الدراسية. اكتشفوها من الزر أدناه."""
MONTH_BUTTONS = InlineKeyboardMarkup([
    [InlineKeyboardButton("📱 استفد من التطبيقات التفاعلية", url="https://t.me/khaled211_bot?start=apps")],
    [InlineKeyboardButton("📅 التقويم الجامعي الرسمي", url="https://www.kfu.edu.sa/ar/Deans/E-Learning/Documents/Interactive_Calender/calander_1448_term.html")],
])

async def publish_month(bot, db):
    if not MONTH_START <= _utc() < MONTH_EXPIRES:
        return
    try:
        await _publish(bot, db, campaign_id=MONTH_CAMPAIGN_ID,
                       expires=MONTH_EXPIRES, announcement=MONTH_ANNOUNCEMENT, buttons=MONTH_BUTTONS)
    except Exception as exc:
        LOG.error("Academic news delivery run=%s stopped error_type=%s", MONTH_CAMPAIGN_ID, type(exc).__name__)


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


async def _rate_limited(call, *, expires=EXPIRES, **kwargs):
    for attempt in range(3):
        try:
            return await call(**kwargs)
        except RetryAfter as exc:
            delay = exc.retry_after
            if hasattr(delay, "total_seconds"):
                delay = delay.total_seconds()
            if attempt == 2 or delay > 60 or _utc().timestamp() + delay + 1 >= expires.timestamp():
                raise
            await asyncio.sleep(float(delay) + 1)


async def publish(bot, db):
    try:
        await _publish(bot, db)
        if datetime(2026,12,30,12,28,tzinfo=timezone.utc) <= _utc() < EXPIRES:
            await _edit_published_news(bot, db)
    except Exception as exc:
        LOG.error("Academic news delivery run=%s stopped error_type=%s", CAMPAIGN_ID, type(exc).__name__)


async def _publish(bot, db, *, campaign_id=CAMPAIGN_ID, expires=EXPIRES, announcement=ANNOUNCEMENT, buttons=BUTTONS):
    if _utc() >= expires:
        return
    me = await bot.get_me()
    if (me.username or "").lower() != "khaled211_bot":
        LOG.error("Academic news delivery run=%s identity_mismatch", campaign_id)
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
        LOG.info("Academic news delivery run=%s empty", campaign_id)
        return
    # Durable campaign-level claim ensures a restart never resends a possibly received post.
    with _transaction(db):
        db.execute("CREATE TABLE IF NOT EXISTS bot_ad_manual_runs(ad_date TEXT PRIMARY KEY, claimed_at TEXT NOT NULL)")
        claim = db.execute(
            "INSERT OR IGNORE INTO bot_ad_manual_runs(ad_date,claimed_at) VALUES(?,?)",
            (campaign_id, _utc().isoformat()),
        )
        if claim.rowcount != 1:
            prior = {}
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='academic_news_receipts'").fetchone():
                prior = {int(cid): (status, mid) for cid, status, mid in db.execute(
                    "SELECT chat_id,status,message_id FROM academic_news_receipts WHERE run_key=?", (campaign_id,)
                ).fetchall()}
            inside = sum(1 for cid, (status, mid) in prior.items() if cid in candidates and not candidates[cid] and status == "sent" and mid is not None)
            outside = sum(1 for cid, (status, mid) in prior.items() if cid in candidates and candidates[cid] and status == "sent" and mid is not None)
            LOG.info(
                "Academic news delivery run=%s prior_receipts intended=%d inside=%d outside=%d failed=%d unknown=%d unreconciled=%d",
                campaign_id, len(candidates), inside, outside, sum(x[0]=="failed" for x in prior.values()),
                sum(x[0]=="unknown" for x in prior.values()), len(set(candidates)-set(prior)),
            )
            return
        db.execute("""CREATE TABLE IF NOT EXISTS academic_news_receipts(
            run_key TEXT NOT NULL, chat_id INTEGER NOT NULL, status TEXT NOT NULL, message_id INTEGER,
            PRIMARY KEY(run_key,chat_id)) WITHOUT ROWID""")
    LOG.info("Academic news delivery run=%s claimed intended=%d", campaign_id, len(candidates))
    counts = {"inside": 0, "outside": 0, "failed": 0, "unknown": 0, "skipped": 0}
    for chat_id, outside in sorted(candidates.items()):
        if _utc() >= expires:
            counts["skipped"] += 1
            continue
        # Actual Telegram posting permission is checked in each selected group.
        try:
            member = await _rate_limited(bot.get_chat_member, expires=expires, chat_id=chat_id, user_id=me.id)
            if member.status not in ("administrator", "creator"):
                counts["skipped"] += 1
                continue
        except Exception:
            counts["skipped"] += 1
            continue
        result_id = None
        try:
            result = await _rate_limited(bot.send_message, expires=expires,
                chat_id=chat_id, text=announcement, parse_mode="HTML",
                disable_web_page_preview=True, reply_markup=buttons,
            )
            result_id = getattr(result, "message_id", None)
            if not result_id:
                raise RuntimeError("unconfirmed message ID")
            status = "sent"
            counts["outside" if outside else "inside"] += 1
        except (BadRequest, Forbidden, RetryAfter):
            status = "failed"
            counts["failed"] += 1
        except Exception:
            # No retry if transport/result was ambiguous.
            status = "unknown"
            counts["unknown"] += 1
        with _transaction(db):
            db.execute("INSERT INTO academic_news_receipts VALUES(?,?,?,?)",
                       (campaign_id, chat_id, status, result_id))
        await asyncio.sleep(.7)
    LOG.info(
        "Academic news delivery run=%s complete intended=%d inside=%d outside=%d failed=%d unknown=%d skipped=%d",
        campaign_id,len(candidates),counts["inside"], counts["outside"], counts["failed"], counts["unknown"], counts["skipped"],
    )

async def _edit_published_news(bot, db):
    """Edit only confirmed messages from the authorized news campaign, once per message."""
    with _transaction(db):
        db.execute("""CREATE TABLE IF NOT EXISTS academic_news_edit_receipts(
            edit_id TEXT NOT NULL, chat_id INTEGER NOT NULL, message_id INTEGER NOT NULL,
            status TEXT NOT NULL, PRIMARY KEY(edit_id,chat_id,message_id)) WITHOUT ROWID""")
    edit_id = "title-icons-20261230"
    rows = db.execute("""SELECT a.chat_id,a.message_id,COALESCE(e.is_external,0)
        FROM academic_news_receipts a LEFT JOIN external_group_control e ON e.chat_id=a.chat_id
        WHERE a.run_key=? AND a.status='sent' AND a.message_id IS NOT NULL ORDER BY a.chat_id""",
        (CAMPAIGN_ID,)).fetchall()
    counts = {"inside":0,"outside":0,"failed":0,"unknown":0,"pending":0}
    for cid,mid,external in rows:
        prior = db.execute("SELECT status FROM academic_news_edit_receipts WHERE edit_id=? AND chat_id=? AND message_id=?",
                           (edit_id,cid,mid)).fetchone()
        if prior:
            counts[("outside" if external else "inside") if prior[0]=="updated" else prior[0]] += 1
            continue
        if _utc() >= EXPIRES:
            counts["pending"]+=1
            continue
        status="updated"
        try:
            await _rate_limited(bot.edit_message_text,chat_id=cid,message_id=mid,text=ANNOUNCEMENT,
                                parse_mode="HTML",disable_web_page_preview=True,reply_markup=BUTTONS)
        except BadRequest as exc:
            if "message is not modified" not in str(exc).lower():
                status="failed"
        except (Forbidden, RetryAfter):
            status="failed"
        except Exception:
            status="unknown"
        with _transaction(db):
            db.execute("INSERT OR IGNORE INTO academic_news_edit_receipts VALUES(?,?,?,?)",
                       (edit_id,cid,mid,status))
        counts[("outside" if external else "inside") if status=="updated" else status]+=1
        await asyncio.sleep(.7)
    LOG.info("Academic news title icons complete intended=%d inside=%d outside=%d failed=%d unknown=%d pending=%d",
             len(rows),counts["inside"],counts["outside"],counts["failed"],counts["unknown"],counts["pending"])
