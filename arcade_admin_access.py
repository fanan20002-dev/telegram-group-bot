"""Verified Telegram bot membership, separate from each group's games preference."""
import asyncio
import time


def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS tg_arcade_bot_role(
        chat_id INTEGER PRIMARY KEY,
        is_admin INTEGER NOT NULL,
        checked_at REAL NOT NULL
    )""")
    db.commit()


def role(db,cid):
    row=db.execute("SELECT is_admin,checked_at FROM tg_arcade_bot_role WHERE chat_id=?",(cid,)).fetchone()
    return (bool(row[0]), float(row[1])) if row else (False,0.0)


def observe(db,cid,status,stamp=None):
    if type(cid) is not int or cid>=0:return
    now=time.time()
    at=now if stamp is None else min(float(stamp),now)
    db.execute("""INSERT INTO tg_arcade_bot_role VALUES(?,?,?)
        ON CONFLICT(chat_id) DO UPDATE SET is_admin=excluded.is_admin,checked_at=excluded.checked_at
        WHERE excluded.checked_at>=tg_arcade_bot_role.checked_at""",
        (cid,int(status in ("administrator","creator")),at))
    db.commit()


def effective(db,cid,configured,blocked=False):
    # This is separate from settings so a promotion cannot undo a manual stop.
    return bool(configured and not blocked and role(db,cid)[0])


async def ensure(db,bot,cid):
    if type(cid) is not int or cid>=0:return False
    verified,last=role(db,cid)
    now=time.time()
    if now-last<120:return verified
    try:
        member=await asyncio.wait_for(bot.get_chat_member(chat_id=cid,user_id=bot.id),4)
        if member.user.id!=bot.id or not member.user.is_bot:return verified
    except Exception:
        # A transient Telegram error is not a demotion; unknown groups stay closed.
        return verified
    observe(db,cid,member.status,now)
    return role(db,cid)[0]
