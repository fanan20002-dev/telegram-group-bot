"""Read-only staff directory scope and privileged Telegram launch freshness."""

import time
from urllib.parse import parse_qs

STAFF_AUTH_AGE = 30 * 60
# A global grant for an account-level feature does not imply directory access.
GROUP_SCOPED_CAPABILITIES = frozenset({
    "games", "tag", "publish", "protection", "media_links", "members", "welcome",
    "stats", "settings", "mass_ban", "security_review", "archive", "message_lock",
    "reentry", "join_approval",
})


def staff_user_id(init_data, token, verify, now=None):
    """Reuse the standard Telegram verifier, then apply the staff-only age limit."""
    now = time.time() if now is None else now
    uid = verify(init_data, token, now=now)
    if uid is None:
        return None
    auth_date = int(parse_qs(init_data, max_num_fields=50)["auth_date"][0])
    return uid if now - auth_date <= STAFF_AUTH_AGE else None


def panel_data(db, uid, *, owner, role, labels):
    rows = db.execute(
        "SELECT capability,chat_id FROM staff_capabilities WHERE user_id=? ORDER BY capability,chat_id",
        (uid,),
    ).fetchall()
    if owner:
        directory = db.execute("SELECT chat_id,title FROM watched_groups ORDER BY title,chat_id")
    else:
        # Only active internal groups belong to this directory. External group
        # workspaces have separate owner/staff permissions and entry points.
        capabilities = sorted(GROUP_SCOPED_CAPABILITIES & labels.keys())
        if capabilities:
            marks = ",".join("?" for _ in capabilities)
            directory = db.execute(
                f"""SELECT w.chat_id,w.title FROM watched_groups w
                JOIN external_group_control e ON e.chat_id=w.chat_id
                WHERE e.is_external=0 AND e.enabled=1 AND e.is_member=1
                AND EXISTS (
                    SELECT 1 FROM staff_capabilities c WHERE c.user_id=?
                    AND c.capability IN ({marks}) AND c.chat_id IN (0,w.chat_id)
                    AND NOT EXISTS (
                        SELECT 1 FROM staff_capability_denials d WHERE d.user_id=c.user_id
                        AND d.capability=c.capability AND d.chat_id=w.chat_id
                    )
                ) ORDER BY w.title,w.chat_id""",
                (uid, *capabilities),
            )
        else:
            directory = ()
    titles = {int(cid): title or "" for cid, title in directory}
    return {
        "owner": owner, "role": role, "capabilities": labels,
        "groups": [{"id": cid, "title": title} for cid, title in titles.items()],
        "my_capabilities": [
            {"capability": cap, "chat_id": int(cid), "label": labels.get(cap, cap),
             "group_title": titles.get(int(cid), "")}
            for cap, cid in rows if owner or not cid or cid in titles
        ],
    }
