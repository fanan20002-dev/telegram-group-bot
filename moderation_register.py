"""Group-local private register for writing restrictions and bans known to the bot."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

RIYADH = ZoneInfo("Asia/Riyadh")
PAGE_SIZE = 8
ABUSE_LABEL = "ألفاظ بذيئة وعدم احترام القروب"


def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS observed_group_penalties(
        chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL, display_name TEXT NOT NULL,
        state TEXT NOT NULL, reason TEXT NOT NULL, occurred_at TEXT NOT NULL,
        until_at TEXT NOT NULL DEFAULT '', PRIMARY KEY(chat_id,user_id)
    )""")
    db.commit()


def state(member):
    if member.status == "kicked":
        return "ban"
    if member.status == "restricted" and getattr(member, "is_member", False) and not getattr(member, "can_send_messages", True):
        return "mute"
    return "clear"


def stamp(value):
    if not isinstance(value, datetime):
        return ""
    return value.astimezone(timezone.utc).isoformat() if value.tzinfo else value.replace(tzinfo=timezone.utc).isoformat()


def observe(db, change):
    old, new = state(change.old_chat_member), state(change.new_chat_member)
    if old == new == "clear":
        return
    member = change.new_chat_member.user
    if member.is_bot:
        return
    changed_at = stamp(change.date)
    if not changed_at:
        return
    ends = stamp(getattr(change.new_chat_member, "until_date", None))
    if ends.startswith("1970-01-01"):
        ends = ""
    reasons = {"ban":"حظر من إدارة القروب؛ لم يُسجّل سبب في تيليجرام",
               "mute":"تقييد كتابة من إدارة القروب؛ لم يُسجّل سبب في تيليجرام", "clear":""}
    db.execute("""INSERT INTO observed_group_penalties VALUES(?,?,?,?,?,?,?)
        ON CONFLICT(chat_id,user_id) DO UPDATE SET display_name=excluded.display_name,
        state=excluded.state, reason=excluded.reason, occurred_at=excluded.occurred_at,
        until_at=excluded.until_at
        WHERE excluded.occurred_at>=observed_group_penalties.occurred_at""",
        (change.chat.id,member.id,member.full_name or "",new,reasons[new],changed_at,ends))
    db.commit()


def page(db, chat_id, tab, offset=0):
    # Only confirmed global bans for this exact chat, recorded local bans,
    # scheduled bot mutes, manual mutes and Telegram moderation events.
    args = {"chat":chat_id, "now":datetime.now(timezone.utc).isoformat(),
            "tab":tab,"limit":PAGE_SIZE+1,"offset":offset}
    return db.execute("""
        WITH recorded AS (
          SELECT user_id,display_name,state,reason,occurred_at,until_at,1 AS specificity
          FROM observed_group_penalties WHERE chat_id=:chat
            AND (until_at='' OR julianday(until_at)>julianday(:now) OR state='clear')
          UNION ALL
          SELECT a.user_id,COALESCE(v.display_name,''),'mute',a.reason,a.created_at,a.muted_until,4
          FROM automatic_mutes a LEFT JOIN member_violations v ON v.chat_id=a.chat_id AND v.user_id=a.user_id
          WHERE a.chat_id=:chat AND a.status='active' AND julianday(a.muted_until)>julianday(:now)
          UNION ALL
          SELECT user_id,'','mute','تقييد كتابة إداري؛ لم يُدوَّن سبب',muted_at,'',3
          FROM group_mutes WHERE chat_id=:chat
          UNION ALL
          SELECT g.user_id,g.display_name,'ban',g.reason,COALESCE(NULLIF(a.attempted_at,''),g.created_at),'',4
          FROM global_bans g JOIN global_ban_attempts a ON a.user_id=g.user_id
          WHERE a.chat_id=:chat AND a.status='success' AND g.active=1
          UNION ALL
          SELECT CAST(details AS INTEGER),'',action,'حظر إداري؛ لم يُدوَّن سبب',created_at,'',3
          FROM logs WHERE chat_id=:chat AND action IN ('ban','unban')
          AND details<>'' AND details NOT GLOB '*[^0-9]*'
        ), filtered AS (
          SELECT c.*,ROW_NUMBER() OVER(PARTITION BY user_id ORDER BY specificity DESC,julianday(occurred_at) DESC) AS pos
          FROM recorded c WHERE c.state=:tab AND NOT EXISTS (
            SELECT 1 FROM recorded n WHERE n.user_id=c.user_id
              AND (n.state='clear' OR (c.state='ban' AND n.state='unban')
                   OR (c.state='mute' AND n.state='ban'))
              AND julianday(n.occurred_at)>=julianday(c.occurred_at)
          )
        )
        SELECT c.user_id,COALESCE(NULLIF(c.display_name,''),NULLIF(p.display_name,''),NULLIF(m.display_name,''), ''),
               c.reason,c.occurred_at,c.until_at FROM filtered c
        LEFT JOIN member_profile_snapshots p ON p.chat_id=:chat AND p.user_id=c.user_id
        LEFT JOIN member_activity m ON m.chat_id=:chat AND m.user_id=c.user_id
        WHERE c.pos=1 ORDER BY julianday(c.occurred_at) DESC,c.user_id LIMIT :limit OFFSET :offset
    """,args).fetchall()


def saudi_date(value):
    if value:
        try:
            dt = datetime.fromisoformat(str(value).replace("Z","+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(RIYADH).strftime("%Y/%m/%d، %H:%M")
        except ValueError:
            pass
    return "غير مسجّل"
