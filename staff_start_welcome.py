"""Private /start greeting; this does not grant or alter any permissions."""
import asyncio
import html
import time
from datetime import datetime
from zoneinfo import ZoneInfo

_RIYADH = ZoneInfo("Asia/Riyadh")
_DAYS = ("الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد")
_MONTHS = ("يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر")
_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
_TTL = 360  # The existing directory synchronizes every five minutes.
_ADMIN_STATES = {"creator", "administrator"}


# Only native Telegram rights with a positive flag are displayed. The creator
# status identifies owners for the greeting without inventing individual grants.
_TELEGRAM_RIGHTS = (
    ("can_delete_messages", "حذف الرسائل"),
    ("can_restrict_members", "تقييد الأعضاء وحظرهم"),
    ("can_invite_users", "دعوة الأعضاء"),
    ("can_pin_messages", "تثبيت الرسائل"),
    ("can_promote_members", "تعيين المشرفين"),
    ("can_change_info", "تعديل معلومات القروب"),
    ("can_manage_topics", "إدارة المواضيع"),
    ("can_manage_video_chats", "إدارة المحادثات المرئية"),
    ("can_manage_tags", "تعديل ألقاب الأعضاء"),
)

def safe_text(value, default, limit):
    return html.escape((" ".join(str(value or "").split()) or default)[:limit])


def dated_heading(user, opened_at=None):
    local = (opened_at or datetime.now(_RIYADH)).astimezone(_RIYADH)
    name = safe_text(user.first_name, "ضيفنا", 120)
    date = f"{_DAYS[local.weekday()]}، {local.day} {_MONTHS[local.month-1]} {local.year}".translate(_DIGITS)
    return (f"🛡️ <b>أهلًا بك يا {name} في درع القروبات | حماية وخدمات</b>\n\n"
            f"📅 <b>التاريخ:</b> {date}")


def greeting(user, rights, opened_at=None):
    groups = []
    for label, permissions in rights:
        allowed = list(dict.fromkeys(p for p in permissions if p))
        if allowed:
            joined = "، ".join(safe_text(p, "", 100) for p in allowed)
            groups.append(f"<b>{safe_text(label, 'القروب', 65)}:</b> {joined}")
    details = ""
    if groups:
        lines = []
        size = 0
        for line in groups:
            if len(lines) >= 6 or size + len(line) > 1200:
                lines.append("باقي الصلاحيات تظهر في لوحة الإدارة.")
                break
            lines.append(line)
            size += len(line)
        details = "\n\n🔐 <b>صلاحياتك الحالية</b>\n" + "\n".join(lines)
    return (
        dated_heading(user, opened_at) + "\n\n"
        "يسعدنا وجودك ضمن فريق الإدارة والإشراف. من لوحة التحكم، تقدر تدير قروباتك "
        "وتتابع التنبيهات والسجلات حسب الصلاحيات الممنوحة لك."
        + details + "\n\n⚙️ اضغط <b>فتح اللوحة</b> أدناه، أو أرسل /panel."
    )


class AdminIndex:
    def __init__(self):
        self._groups = {}
        self._lock = asyncio.Lock()

    def remember(self, chat_id, members):
        rights = {m.user.id: tuple(label for key, label in _TELEGRAM_RIGHTS
                                   if m.status == "administrator" and getattr(m, key, False) is True)
                  for m in members if m.status in _ADMIN_STATES and not getattr(m.user, "is_bot", False)}
        self._groups[chat_id] = (time.monotonic(), rights)

    def invalidate(self, chat_id):
        self._groups.pop(chat_id, None)

    async def matches(self, bot, uid, groups):
        def check():
            cutoff = time.monotonic() - _TTL
            found, missing = {}, []
            for chat_id in groups:
                cached = self._groups.get(chat_id)
                if not cached or cached[0] < cutoff:
                    missing.append(chat_id)
                elif uid in cached[1]:
                    found[chat_id] = cached[1][uid]
            return found, missing

        found, missing = check()
        if not missing:
            return found
        # Only a cold start or expired entries require network calls. A bounded
        # wait keeps /start responsive even when the Telegram API is slow.
        try:
            async with asyncio.timeout(1.6):
                async with self._lock:
                    _, missing = check()
                    limit = asyncio.Semaphore(12)

                    async def refresh(chat_id):
                        async with limit:
                            try:
                                self.remember(chat_id, await bot.get_chat_administrators(chat_id))
                            except Exception:
                                pass

                    await asyncio.gather(*(refresh(chat_id) for chat_id in missing))
        except TimeoutError:
            pass
        return check()[0]
