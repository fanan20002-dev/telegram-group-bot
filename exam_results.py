"""Owner-controlled exam card: one authorized broadcast, no calendar guesses."""
import asyncio
import logging
import re
import secrets
import time
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, InputMediaPhoto

LOG = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parent
WAIT = ROOT / "exam_wait.mp4"
SUCCESS = ROOT / "exam_congrats.png"
VIEW = ROOT / "exam_results.html"
START = datetime(2026, 12, 28, 8, 55, tzinfo=timezone.utc).timestamp()
END = datetime(2026, 12, 28, 10, 0, tzinfo=timezone.utc).timestamp()
TITLE = "نتائج الاختبارات\nترقّبوا الإعلان قريبًا"
CONGRATS = "✅ مبروك النجاح، وفالكم التوفيق"
MEMBER = {"member", "administrator", "creator"}
CODE = re.compile(r"^[A-Za-z0-9_-]{24}$")


class ExamCard:
    def __init__(self, db, owner_id, base, groups):
        self.db, self.owner_id, self.base, self.groups = db, owner_id, base, groups
        self.bot = self.loop = None
        self.cache = OrderedDict()
        db.execute("""CREATE TABLE IF NOT EXISTS exam_results_2026_state(
            id INTEGER PRIMARY KEY CHECK(id=1), started REAL NOT NULL, released REAL NOT NULL DEFAULT 0)""")
        db.execute("""CREATE TABLE IF NOT EXISTS exam_results_2026_deliveries(
            chat_id INTEGER PRIMARY KEY, code TEXT UNIQUE NOT NULL, phase TEXT NOT NULL,
            message_id INTEGER NOT NULL DEFAULT 0)""")
        db.commit()

    def authorized(self, update):
        user, chat = update.effective_user, update.effective_chat
        return bool(self.owner_id and user and chat and chat.type == "private"
                    and user.id == self.owner_id and chat.id == user.id)

    def active(self, chat_id):
        return bool(self.db.execute("""SELECT 1 FROM watched_groups w
            JOIN external_group_control e ON e.chat_id=w.chat_id
            WHERE w.chat_id=? AND e.is_external=0
              AND COALESCE(e.enabled,1)=1 AND COALESCE(e.is_member,1)=1""",
            (chat_id,)).fetchone())

    def audience(self, code):
        if not isinstance(code, str) or not CODE.fullmatch(code):
            return None
        row = self.db.execute("""SELECT chat_id FROM exam_results_2026_deliveries
            WHERE code=? AND phase='sent'""", (code,)).fetchone()
        return row[0] if row and self.active(row[0]) else None

    def state(self):
        return self.db.execute("SELECT started,released FROM exam_results_2026_state WHERE id=1").fetchone()

    @staticmethod
    def markup(bot, code):
        return InlineKeyboardMarkup([[InlineKeyboardButton("عرض عدّاد النتائج",
            url=f"https://t.me/{bot.username}?start=exam_{code}")]])

    async def member(self, bot, chat_id, uid, fresh=False):
        key = (chat_id, uid)
        cached = self.cache.get(key)
        if not fresh and cached and cached[0] > time.monotonic():
            return cached[1]
        try:
            member = await bot.get_chat_member(chat_id, uid, read_timeout=4, connect_timeout=4, pool_timeout=3)
            ok = member.status in MEMBER or (member.status == "restricted" and getattr(member, "is_member", False))
        except Exception:
            ok = False
        self.cache[key] = (time.monotonic() + 45, ok)
        self.cache.move_to_end(key)
        if len(self.cache) > 1024:
            self.cache.popitem(last=False)
        return ok

    async def launch(self, update, context, code):
        from telegram import WebAppInfo
        chat_id = self.audience(code)
        if not chat_id or not await self.member(context.bot, chat_id, update.effective_user.id, fresh=True):
            return await update.effective_message.reply_text("هذه البطاقة متاحة لأعضاء القروب الداخلي فقط.")
        return await update.effective_message.reply_text("افتح بطاقة نتائج الاختبارات:",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("فتح البطاقة",
                web_app=WebAppInfo(url=f"{self.base}/exam-results/?room={code}"))]]))

    async def read(self, uid, code):
        chat_id = self.audience(code)
        if not chat_id or not await self.member(self.bot, chat_id, uid):
            return None
        if not self.active(chat_id):
            return None
        row = self.state()
        return {"start": row[0], "released": bool(row[1]), "now": time.time()} if row else None

    def serve(self, handler, path):
        if path != "/exam-results/":
            return False
        data = VIEW.read_bytes()
        handler.send_response(200)
        handler.send_header("Content-Type", "text/html; charset=utf-8")
        handler.send_header("Cache-Control", "no-store")
        handler.send_header("X-Content-Type-Options", "nosniff")
        handler.send_header("Referrer-Policy", "no-referrer")
        handler.send_header("Content-Length", str(len(data)))
        handler.end_headers()
        handler.wfile.write(data)
        return True

    def api(self, handler, verify, token):
        uid = verify(handler.headers.get("X-Telegram-Init-Data", ""), token)
        if not uid:
            return handler._json(401, {"error": "افتح البطاقة من زر البوت في تيليجرام."})
        try:
            body = handler._body()
        except (ValueError, TypeError, UnicodeError, RecursionError):
            return handler._json(400, {"error": "الطلب غير صالح."})
        if not self.loop or not self.loop.is_running():
            return handler._json(503, {"error": "تعذّر الاتصال مؤقتًا."})
        future = asyncio.run_coroutine_threadsafe(self.read(uid, body.get("room")), self.loop)
        try:
            data = future.result(timeout=8)
        except Exception:
            future.cancel()
            return handler._json(503, {"error": "تعذّر الاتصال مؤقتًا."})
        return handler._json(200, data) if data else handler._json(403, {"error": "هذه البطاقة لأعضاء القروب الداخلي فقط."})

    async def send_once(self, bot, stamp):
        if not self.owner_id or not START <= stamp < END:
            return
        claim = self.db.execute("INSERT OR IGNORE INTO exam_results_2026_state(id,started) VALUES(1,?)", (stamp,))
        self.db.commit()
        if claim.rowcount != 1:
            return
        sent = skipped = unsure = 0
        me = await bot.get_me()
        for chat_id, _ in self.groups():
            if not self.active(chat_id):
                continue
            try:
                m = await bot.get_chat_member(chat_id, me.id, read_timeout=5, connect_timeout=4, pool_timeout=3)
            except Exception:
                skipped += 1
                continue
            if m.status not in {"administrator", "creator"} or not self.active(chat_id):
                skipped += 1
                continue
            code = secrets.token_urlsafe(18)
            self.db.execute("INSERT INTO exam_results_2026_deliveries(chat_id,code,phase) VALUES(?,?,'attempted')",
                (chat_id, code))
            self.db.commit()
            try:
                with WAIT.open("rb") as animation:
                    msg = await bot.send_animation(chat_id, animation, caption=TITLE,
                        reply_markup=self.markup(bot, code), protect_content=True, read_timeout=12, write_timeout=10)
            except Exception as err:
                unsure += 1
                LOG.warning("Exam card delivery uncertain (%s)", type(err).__name__)
            else:
                sent += 1
                self.db.execute("UPDATE exam_results_2026_deliveries SET phase='sent', message_id=? WHERE chat_id=?",
                    (msg.message_id, chat_id))
                self.db.commit()
            await asyncio.sleep(.15)
        LOG.info("Exam results card broadcast: confirmed=%s skipped=%s unconfirmed=%s", sent, skipped, unsure)
        try:
            await bot.send_message(self.owner_id,
                f"نتائج الاختبارات: تم إرسال بطاقة الانتظار إلى {sent} قروب داخلي.\n"
                f"المستثناة: {skipped}، غير المؤكدة: {unsure}.\n"
                "بعد تأكيد صدور النتائج، افتح /exam_results في خاص البوت.")
        except Exception:
            LOG.info("Exam results card owner receipt unavailable")

    async def worker(self, app):
        self.bot = app.bot
        self.loop = asyncio.get_running_loop()
        try:
            await self.send_once(app.bot, time.time())
        except Exception:
            LOG.exception("Exam results startup workflow did not complete")

    async def control(self, update, context):
        if not self.authorized(update):
            return
        row = self.state()
        count = self.db.execute("SELECT COUNT(*) FROM exam_results_2026_deliveries WHERE phase='sent'").fetchone()[0]
        if not row or not count:
            return await update.effective_message.reply_text("لا توجد بطاقة نتائج منشورة.")
        if row[1]:
            return await update.effective_message.reply_text("حالة النتائج: تم تفعيل شاشة التهنئة.")
        return await update.effective_message.reply_text(
            "هل تأكدت من صدور نتائج الاختبارات؟ سيستبدل البوت بطاقة الانتظار بشاشة التهنئة في القروبات الداخلية.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("✅ تأكيد صدور النتائج", callback_data="exam:release")]]))

    async def release(self, update, context):
        q = update.callback_query
        if not self.authorized(update):
            return await q.answer("هذا الإجراء لمالك البوت فقط.", show_alert=True)
        await q.answer()
        sent = self.db.execute("""SELECT chat_id,code,message_id FROM exam_results_2026_deliveries
            WHERE phase='sent' ORDER BY chat_id""").fetchall()
        if not any(self.active(cid) for cid, _, _ in sent):
            return await q.edit_message_text("لا توجد بطاقات نتائج فعالة.")
        claim = self.db.execute("UPDATE exam_results_2026_state SET released=? WHERE id=1 AND released=0",
            (time.time(),))
        self.db.commit()
        if claim.rowcount != 1:
            return await q.edit_message_text("تم تفعيل شاشة التهنئة سابقًا.")
        confirmed = missed = 0
        for chat_id, code, mid in sent:
            if not self.active(chat_id):
                continue
            try:
                with SUCCESS.open("rb") as image:
                    await context.bot.edit_message_media(chat_id=chat_id, message_id=mid,
                        media=InputMediaPhoto(image, caption=CONGRATS), reply_markup=self.markup(context.bot, code),
                        write_timeout=10, read_timeout=12)
                confirmed += 1
            except Exception as err:
                LOG.warning("Exam results post edit unavailable (%s)", type(err).__name__)
                missed += 1
            await asyncio.sleep(.15)
        return await q.edit_message_text(f"ظهرت شاشة التهنئة داخل البطاقة. حُدّثت {confirmed} رسالة في القروبات، وتعذّر تحديث {missed}.")
