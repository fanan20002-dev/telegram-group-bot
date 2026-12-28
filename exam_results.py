"""Owner-controlled exam card: one authorized broadcast, no calendar guesses."""
import asyncio
import logging
import re
import secrets
import time
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, InputFile, InputMediaAnimation, InputMediaPhoto
from telegram.error import BadRequest, Forbidden, RetryAfter

from exam_clock_media import card_gif, elapsed_label

LOG = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parent
WAIT = ROOT / "exam_wait.mp4"
SUCCESS = ROOT / "exam_congrats.png"
VIEW = ROOT / "exam_results.html"
START = datetime(2026, 12, 28, 8, 55, tzinfo=timezone.utc).timestamp()
END = datetime(2026, 12, 28, 10, 0, tzinfo=timezone.utc).timestamp()
RESET_FROM = datetime(2026, 12, 28, 9, 43, 40, tzinfo=timezone.utc).timestamp()
RESET_UNTIL = datetime(2026, 12, 28, 11, 0, tzinfo=timezone.utc).timestamp()
REBUILD_FROM = datetime(2026, 12, 28, 9, 54, tzinfo=timezone.utc).timestamp()
REBUILD_UNTIL = datetime(2026, 12, 28, 10, 45, tzinfo=timezone.utc).timestamp()
RETIRE_FROM = datetime(2026, 12, 28, 10, 10, tzinfo=timezone.utc).timestamp()
RETIRE_UNTIL = datetime(2026, 12, 28, 11, 30, tzinfo=timezone.utc).timestamp()
TITLE = "نتائج الاختبارات\nترقّبوا الإعلان قريبًا"
CONGRATS = "✅ مبروك النجاح، وفالكم التوفيق"
MEMBER = {"member", "administrator", "creator"}
CODE = re.compile(r"^[A-Za-z0-9_-]{24}$")


class ExamCard:
    def __init__(self, db, owner_id, base, groups, *, retired=True):
        self.retired = retired
        self.db, self.owner_id, self.base, self.groups = db, owner_id, base, groups
        self.bot = self.loop = None
        self.cache = OrderedDict()
        self.caption_lock = asyncio.Lock()
        self.clock_media_logged = False
        db.execute("""CREATE TABLE IF NOT EXISTS exam_results_2026_state(
            id INTEGER PRIMARY KEY CHECK(id=1), started REAL NOT NULL, released REAL NOT NULL DEFAULT 0)""")
        db.execute("""CREATE TABLE IF NOT EXISTS exam_results_2026_deliveries(
            chat_id INTEGER PRIMARY KEY, code TEXT UNIQUE NOT NULL, phase TEXT NOT NULL,
            message_id INTEGER NOT NULL DEFAULT 0)""")
        db.execute("""CREATE TABLE IF NOT EXISTS exam_results_2026_clock_animation(
            chat_id INTEGER PRIMARY KEY, minute INTEGER NOT NULL, disabled INTEGER NOT NULL DEFAULT 0)""")
        db.execute("""CREATE TABLE IF NOT EXISTS exam_results_2026_owner_reset(
            reset_key TEXT PRIMARY KEY, old_start REAL NOT NULL, new_start REAL NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS exam_results_2026_rebuild_run(
            id INTEGER PRIMARY KEY CHECK(id=1), planned REAL NOT NULL, previous REAL NOT NULL,
            activated INTEGER NOT NULL DEFAULT 0, completed INTEGER NOT NULL DEFAULT 0)""")
        db.execute("""CREATE TABLE IF NOT EXISTS exam_results_2026_rebuild_posts(
            chat_id INTEGER PRIMARY KEY, old_mid INTEGER NOT NULL, new_mid INTEGER NOT NULL DEFAULT 0,
            phase TEXT NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS exam_results_2026_removals(
            chat_id INTEGER NOT NULL, message_id INTEGER NOT NULL, result TEXT NOT NULL,
            PRIMARY KEY(chat_id,message_id))""")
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
        if self.retired or not isinstance(code, str) or not CODE.fullmatch(code):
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
        if self.retired:
            return await update.effective_message.reply_text("بطاقة نتائج الاختبارات غير متاحة.")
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
        if self.retired:
            handler._json(410, {"error": "بطاقة نتائج الاختبارات غير متاحة."})
            return True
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
        if self.retired:
            return handler._json(410, {"error": "بطاقة نتائج الاختبارات غير متاحة."})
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
        if self.retired or not self.owner_id or not START <= stamp < END:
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
        if not self.retired:
            return
        try:
            await self.remove_old_cards(app.bot, time.time())
        except asyncio.CancelledError:
            raise
        except Exception:
            LOG.exception("Exam card retirement cleanup did not complete; exam functions remain disabled")

    async def remove_old_cards(self, bot, stamp):
        # A one-time, time-bounded cleanup of exact message IDs, never a history scan.
        if not self.retired or not self.owner_id or not RETIRE_FROM <= stamp < RETIRE_UNTIL:
            return
        rows = self.db.execute("""SELECT chat_id,message_id FROM exam_results_2026_deliveries
            WHERE phase='sent' AND message_id>0
            UNION SELECT chat_id,old_mid FROM exam_results_2026_rebuild_posts
            WHERE phase IN ('sent','cleanup_pending_for_owner') AND new_mid>0 AND old_mid>0""").fetchall()
        deleted = absent = failed = skipped = 0
        for chat_id, msg_id in rows:
            if not self.active(chat_id):
                skipped += 1
                continue
            if self.db.execute("SELECT 1 FROM exam_results_2026_removals WHERE chat_id=? AND message_id=?",
                               (chat_id,msg_id)).fetchone():
                continue
            result = None
            for attempt in range(2):
                if not self.active(chat_id):
                    break
                try:
                    ok = await bot.delete_message(chat_id=chat_id,message_id=msg_id,read_timeout=7,
                                                  connect_timeout=4,pool_timeout=3)
                    result = "deleted" if ok else None
                    break
                except BadRequest as err:
                    if "message to delete not found" in str(err).lower():
                        result = "already_absent"
                    break
                except Forbidden:
                    break
                except RetryAfter as err:
                    delay = err.retry_after
                    delay = delay.total_seconds() if hasattr(delay,"total_seconds") else float(delay)
                    if attempt or delay>20:
                        break
                    await asyncio.sleep(delay+1)
                except Exception as err:
                    LOG.info("Exam card removal not confirmed (%s)",type(err).__name__)
                    if not attempt:
                        await asyncio.sleep(.75)
            if result:
                self.db.execute("INSERT OR IGNORE INTO exam_results_2026_removals VALUES(?,?,?)",
                                (chat_id,msg_id,result))
                self.db.execute("""UPDATE exam_results_2026_deliveries SET phase='withdrawn'
                    WHERE chat_id=? AND message_id=?""",(chat_id,msg_id))
                self.db.commit()
                if result=="deleted":
                    deleted += 1
                else:
                    absent += 1
            else:
                failed += 1
            await asyncio.sleep(.28)
        LOG.info("Exam card retirement: deleted=%s already_absent=%s failed=%s skipped=%s; timer disabled",
                 deleted,absent,failed,skipped)

    async def rebuild_once(self, bot, stamp):
        """Send a fresh zero card only to original internal recipients, then remove the old post."""
        if self.retired or not self.owner_id or not REBUILD_FROM <= stamp < REBUILD_UNTIL:
            return
        async with self.caption_lock:
            row = self.state()
            if not row or row[1]:
                return
            run = self.db.execute("SELECT planned, completed FROM exam_results_2026_rebuild_run WHERE id=1").fetchone()
            if run and run[1]:
                return
            if not run:
                self.db.execute("INSERT INTO exam_results_2026_rebuild_run(id,planned,previous) VALUES(1,?,?)", (stamp,row[0]))
                self.db.commit()
                planned = stamp
            else:
                planned = run[0]
        me = await bot.get_me()
        gif = file_id = None
        rows = self.db.execute("""SELECT d.chat_id,d.code,d.message_id, p.old_mid,p.new_mid,p.phase
            FROM exam_results_2026_deliveries d LEFT JOIN exam_results_2026_rebuild_posts p ON d.chat_id=p.chat_id
            WHERE d.phase='sent' AND d.message_id>0 ORDER BY d.chat_id""").fetchall()
        skipped = 0
        for chat_id, code, current_mid, old_mid, new_mid, phase in rows:
            if phase in {"replaced", "already_absent", "attempted", "cleanup_pending_for_owner"}:
                continue
            if not self.active(chat_id):
                skipped += 1
                continue
            try:
                m = await bot.get_chat_member(chat_id, me.id, read_timeout=5, connect_timeout=4, pool_timeout=3)
            except Exception:
                skipped += 1; continue
            if m.status not in {"administrator", "creator"}:
                skipped += 1; continue
            if phase is None:
                async with self.caption_lock:
                    state = self.state()
                    if not state or state[1]:
                        break
                    if not self.active(chat_id):
                        continue
                    minute = max(0,int((stamp-planned)//60))
                    if not file_id and gif is None:
                        gif = card_gif(minute)
                    upload = file_id or InputFile(gif, filename="exam-clock.gif")
                    self.db.execute("""INSERT INTO exam_results_2026_rebuild_posts(chat_id,old_mid,phase)
                        VALUES(?,?,'attempted')""", (chat_id,current_mid))
                    self.db.commit()
                    try:
                        msg = await bot.send_animation(chat_id, upload, caption=self.waiting_caption(minute), parse_mode="HTML",
                            reply_markup=self.markup(bot,code), protect_content=True, write_timeout=12, read_timeout=12)
                    except Exception as err:
                        LOG.info("Exam replacement send not confirmed (%s)", type(err).__name__)
                        await asyncio.sleep(.28)
                        continue
                    old_mid, new_mid = current_mid, msg.message_id
                    animation = getattr(msg,"animation",None)
                    candidate = getattr(animation,"file_id",None)
                    if not file_id and isinstance(candidate,str):
                        file_id = candidate
                    first = self.db.execute("UPDATE exam_results_2026_rebuild_run SET activated=1 WHERE id=1 AND activated=0")
                    if first.rowcount:
                        self.db.execute("UPDATE exam_results_2026_state SET started=? WHERE id=1 AND released=0", (planned,))
                    self.db.execute("UPDATE exam_results_2026_deliveries SET message_id=? WHERE chat_id=? AND message_id=?",
                        (new_mid,chat_id,old_mid))
                    self.db.execute("DELETE FROM exam_results_2026_clock_animation WHERE chat_id=?",(chat_id,))
                    self.db.execute("UPDATE exam_results_2026_rebuild_posts SET phase='sent',new_mid=? WHERE chat_id=?", (new_mid,chat_id))
                    self.db.commit()
            if old_mid == new_mid or not self.active(chat_id):
                continue
            cleanup = "cleanup_pending_for_owner"
            try:
                if await bot.delete_message(chat_id,old_mid,read_timeout=6,connect_timeout=4,pool_timeout=3):
                    cleanup = "replaced"
            except BadRequest as err:
                if "message to delete not found" in str(err).lower():
                    cleanup = "already_absent"
            except Exception as err:
                LOG.info("Exam original removal not confirmed (%s)",type(err).__name__)
            self.db.execute("UPDATE exam_results_2026_rebuild_posts SET phase=? WHERE chat_id=?",(cleanup,chat_id))
            self.db.commit()
            await asyncio.sleep(.28)
        self.db.execute("UPDATE exam_results_2026_rebuild_run SET completed=1 WHERE id=1")
        self.db.commit()
        tally = dict(self.db.execute("SELECT phase,COUNT(*) FROM exam_results_2026_rebuild_posts GROUP BY phase"))
        sent = sum(tally.get(x,0) for x in ("sent","replaced","already_absent","cleanup_pending_for_owner"))
        LOG.info("Exam fresh-card replacement: confirmed=%s deleted=%s absent=%s still_old=%s unconfirmed=%s skipped=%s",
            sent,tally.get("replaced",0),tally.get("already_absent",0),
            tally.get("cleanup_pending_for_owner",0)+tally.get("sent",0),tally.get("attempted",0),skipped)

    def reset_once(self, stamp):
        if self.retired or not self.owner_id or not RESET_FROM <= stamp < RESET_UNTIL:
            return False
        row = self.state()
        if not row or row[1] or not any(self.active(c) for (c,) in self.db.execute(
            "SELECT chat_id FROM exam_results_2026_deliveries WHERE phase='sent'")):
            return False
        claim = self.db.execute("""INSERT OR IGNORE INTO exam_results_2026_owner_reset
            (reset_key,old_start,new_start) VALUES('dec28-redesign',?,?)""", (row[0],stamp))
        if claim.rowcount != 1:
            self.db.commit()
            return False
        self.db.execute("UPDATE exam_results_2026_state SET started=? WHERE id=1 AND released=0", (stamp,))
        self.db.execute("DELETE FROM exam_results_2026_clock_animation WHERE disabled=0")
        self.db.commit()
        return True

    @staticmethod
    def waiting_caption(minute):
        elapsed = elapsed_label(minute)
        # Keep Latin digits and colon ordered in the Arabic caption.
        return f"<b>{TITLE}</b>\n\n⏱ الوقت المنقضي: <code>{elapsed}</code> (ساعات:دقائق)"

    def record_caption(self, chat_id, minute, *, disabled=False):
        self.db.execute("""INSERT INTO exam_results_2026_clock_animation(chat_id,minute,disabled) VALUES(?,?,?)
            ON CONFLICT(chat_id) DO UPDATE SET minute=excluded.minute, disabled=excluded.disabled""",
            (chat_id, minute, int(disabled)))
        self.db.commit()

    async def refresh_clock_media(self, bot, stamp):
        if self.retired:
            return 0
        row = self.state()
        if not row or row[1]:
            return 0
        minute = max(0, int((stamp-row[0]) // 60))
        rows = self.db.execute("""SELECT d.chat_id,d.code,d.message_id
            FROM exam_results_2026_deliveries d
            LEFT JOIN exam_results_2026_clock_animation c ON c.chat_id=d.chat_id
            WHERE d.phase='sent' AND d.message_id>0 AND COALESCE(c.disabled,0)=0
              AND COALESCE(c.minute,-1) < ? ORDER BY d.chat_id""", (minute,)).fetchall()
        changed = fallback = unavailable = 0
        problems = set()
        image_bytes = file_id = None
        for chat_id, code, msg_id in rows:
            async with self.caption_lock:
                current = self.state()
                if not current or current[1]:
                    break
                if not self.active(chat_id):
                    continue
                try:
                    if not file_id and image_bytes is None:
                        image_bytes = card_gif(minute)
                    media = InputMediaAnimation(file_id or InputFile(image_bytes, filename="exam-clock.gif", attach=True),
                        caption=self.waiting_caption(minute), parse_mode="HTML")
                    try:
                        edited = await bot.edit_message_media(chat_id=chat_id, message_id=msg_id,
                            media=media, reply_markup=self.markup(bot, code),
                            read_timeout=9, write_timeout=9, connect_timeout=4, pool_timeout=3)
                    except BadRequest as err:
                        reason = str(err).lower()
                        if any(x in reason for x in ("message is not modified", "message to edit not found",
                                                       "message can't be edited", "message cannot be edited", "chat not found")):
                            raise
                        problem = next((tag for tag in ("media", "file", "document", "animation",
                            "caption", "url", "photo", "authorization", "entity") if tag in reason), "other")
                        problems.add(problem)
                        try:
                            await bot.edit_message_caption(chat_id=chat_id, message_id=msg_id,
                                caption=self.waiting_caption(minute), parse_mode="HTML",
                                reply_markup=self.markup(bot, code), read_timeout=7)
                        except BadRequest as caption_error:
                            if "message is not modified" not in str(caption_error).lower():
                                raise
                        self.record_caption(chat_id, minute)
                        fallback += 1
                        await asyncio.sleep(.32)
                        continue
                    animation = getattr(edited, "animation", None)
                    if not file_id and animation:
                        fid = getattr(animation, "file_id", None)
                        if isinstance(fid, str):
                            file_id = fid
                except RetryAfter as err:
                    wait = err.retry_after
                    return float(wait.total_seconds() if hasattr(wait,"total_seconds") else wait) + 1
                except Forbidden:
                    unavailable += 1
                    self.record_caption(chat_id, minute, disabled=True)
                except BadRequest as err:
                    reason = str(err).lower()
                    if "message is not modified" in reason:
                        self.record_caption(chat_id, minute)
                        changed += 1
                    elif any(x in reason for x in ("message to edit not found","message can't be edited",
                                                   "message cannot be edited","chat not found")):
                        self.record_caption(chat_id, minute, disabled=True)
                        unavailable += 1
                    else:
                        unavailable += 1
                except Exception:
                    unavailable += 1
                else:
                    self.record_caption(chat_id, minute)
                    changed += 1
            await asyncio.sleep(.32)
        if not self.clock_media_logged and (changed or fallback or unavailable):
            LOG.info("Exam room redesign clock: verified=%s fallback=%s unavailable=%s minute=%s issues=%s",
                     changed, fallback, unavailable, minute, ",".join(sorted(problems)) or "none")
            self.clock_media_logged = bool(changed)
        return 0

    async def control(self, update, context):
        if self.retired or not self.authorized(update):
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
        if self.retired:
            return await q.answer("بطاقة نتائج الاختبارات غير متاحة.", show_alert=True)
        if not self.authorized(update):
            return await q.answer("هذا الإجراء لمالك البوت فقط.", show_alert=True)
        await q.answer()
        # Wait for any in-flight edit or replacement before selecting the current message IDs.
        async with self.caption_lock:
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
