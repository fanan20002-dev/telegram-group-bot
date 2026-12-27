"""Aggregate unique participants, scoped to an enabled Telegram group."""
import logging
import sqlite3

log=logging.getLogger("groupbot.game_usage")
GAMES=("farm","xo","million","pool","carrom","memory","color_control","question_bank")
ROOM_GAMES=("xo","million","pool","carrom","color_control","question_bank")


def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS tg_arcade_game_users(
        chat_id INTEGER NOT NULL,game TEXT NOT NULL,user_id INTEGER NOT NULL,
        PRIMARY KEY(chat_id,game,user_id)) WITHOUT ROWID""")
    # Import only confirmed historical participants available in durable records.
    db.execute("""INSERT OR IGNORE INTO tg_arcade_game_users
        SELECT chat_id,'memory',user_id FROM tg_arcade_memory_best WHERE user_id>0""")
    db.execute("""INSERT OR IGNORE INTO tg_arcade_game_users
        SELECT chat_id,game,user_id FROM tg_arcade_v2_score_events
        WHERE game IN ('xo','million','pool','carrom','color_control') AND user_id>0""")
    db.execute("""INSERT OR IGNORE INTO tg_arcade_game_users
        SELECT p.chat_id,'million',p.user_id FROM tg_million_players p
        JOIN tg_million_games g USING(chat_id,session) WHERE g.round>0 AND p.user_id>0""")
    db.commit()


def record(db,cid,kind,users):
    humans={uid for uid in users if type(uid) is int and uid>0}
    if kind not in GAMES or not humans:return
    db.execute("SAVEPOINT game_usage")
    try:
        db.executemany("INSERT OR IGNORE INTO tg_arcade_game_users VALUES(?,?,?)",
                       [(cid,kind,uid) for uid in humans])
        db.execute("RELEASE SAVEPOINT game_usage")
    except BaseException:
        db.execute("ROLLBACK TO SAVEPOINT game_usage")
        db.execute("RELEASE SAVEPOINT game_usage")
        raise


def total(db,cid,kind):
    if kind=="farm":
        return db.execute("SELECT COUNT(*) FROM farm_yards WHERE cid=?",(cid,)).fetchone()[0]
    if kind not in GAMES:return 0
    return db.execute("SELECT COUNT(*) FROM tg_arcade_game_users WHERE chat_id=? AND game=?",(cid,kind)).fetchone()[0]


def totals(db,cid):
    result=dict.fromkeys(GAMES,0)
    result.update(db.execute("SELECT game,COUNT(*) FROM tg_arcade_game_users WHERE chat_id=? GROUP BY game",(cid,)))
    result["farm"]=total(db,cid,"farm")
    return result


def add_room(db,room,view):
    if room is None or room["cid"]>0 or not isinstance(view,dict) or not view.get("phase"):return
    kind=room["kind"]
    if kind not in ROOM_GAMES:return
    try:
        if kind=="question_bank":
            count=room.get("round",0)
            known=room.setdefault("usage_players",set())
            eligible={u for u,p in room.get("players",{}).items()
                      if p.get("first_round",1)<=count and u not in room.get("departed",())}
            new=eligible-known
            if new:
                record(db,room["cid"],kind,new)
                known.update(new)
        elif not room.get("usage_counted"):
            phase=room.get("phase")
            if kind=="xo":
                players=(room.get("a"),room.get("b")) if room.get("consented") else ()
            elif kind=="million":
                players=room.get("players",{}) if room.get("round",0)>0 else ()
            elif kind=="color_control":
                players=room.get("players",{}) if phase=="playing" else ()
            else:
                players=room.get("players",{}) if phase in ("ready","rolling","simulating","paused") else ()
            if players:
                record(db,room["cid"],kind,players)
                room["usage_counted"]=True
        view["playerCount"]=total(db,room["cid"],kind)
    except sqlite3.Error:
        # A counter must never interrupt a live match.
        log.warning("Live player count unavailable")


def add_lounge(db,cid,uid,action,view):
    if cid is None or not isinstance(view,dict):return
    try:
        if isinstance(view.get("farmState"),dict):
            view["farmState"]["playerCount"]=total(db,cid,"farm")
        elif action in ("state","memory_start","memory_flip","memory_close"):
            memory=view.get("memory")
            if isinstance(memory,dict):
                if action=="memory_start":record(db,cid,"memory",(uid,))
                memory["playerCount"]=total(db,cid,"memory")
            else:
                view["playerCounts"]=totals(db,cid)
    except sqlite3.Error:
        log.warning("Lounge player count unavailable")
