"""Saudi-time weekly announcements with a bounded recovery window."""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

ZONE = ZoneInfo("Asia/Riyadh")
MOVED = date(2026, 12, 27)
EXTRA = date(2026, 12, 31)
GRACE = timedelta(minutes=30)


def next_slot(now, done):
    now = now.astimezone(ZONE)
    sunday = now.date() + timedelta(days=(6 - now.weekday()) % 7)
    dates = {sunday, sunday + timedelta(days=7), sunday + timedelta(days=14), EXTRA}
    for day in sorted(dates - {MOVED}):
        slot = datetime.combine(day, time(21), ZONE)
        if now < slot + GRACE and not done(day.isoformat()):
            return slot
    raise RuntimeError("Unable to determine a weekly announcement slot")
