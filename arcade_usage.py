"""Unique game users across modes, alongside existing per-group game counters."""
import logging
import sqlite3

log=logging.getLogger("groupbot.game_usage")
GAMES=("farm","xo","million","pool","carrom","ludo","memory","color_control","question_bank","seal","hazzer")
ROOM_GAMES=("xo","million","pool","carrom","ludo","color_control","question_bank")


def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS tg_arcade_game_users(
        chat_id INTEGER NOT NULL,game TEXT NOT NULL,user_id INTEGER NOT NULL,
        PRIMARY KEY(chat_id,game,user_id)) WITHOUT ROWID""")
    # Import only confirmed historical participants available in durable records.
    db.execute("""INSERT OR IGNORE INTO tg_arcade_game_users
        SELECT chat_id,'memory',user_id FROM tg_arcade_memory_best WHERE user_id>0""")
    db.execute("""INSERT OR IGNORE INTO tg_arcade_game_users
        SELECT chat_id,game,user_id FROM tg_arcade_v2_score_events
        WHERE game IN ('xo','million','pool','carrom','hockey','ludo','color_control') AND user_id>0""")
    db.execute("""INSERT OR IGNORE INTO tg_arcade_game_users
        SELECT p.chat_id,'million',p.user_id FROM tg_million_players p
        JOIN tg_million_games g USING(chat_id,session) WHERE g.round>0 AND p.user_id>0""")
    db.execute("""CREATE TABLE IF NOT EXISTS tg_arcade_unique_players(
        user_id INTEGER PRIMARY KEY CHECK(user_id>0)
    )""")
    # Backfill only players evidenced by persisted records. A visit to the menu is not play.
    db.execute("""INSERT OR IGNORE INTO tg_arcade_unique_players
        SELECT user_id FROM tg_arcade_game_users WHERE user_id>0""")
    db.execute("""INSERT OR IGNORE INTO tg_arcade_unique_players
        SELECT uid FROM farm_yards WHERE typeof(uid)='integer' AND uid>0""")
    db.execute("""INSERT OR IGNORE INTO tg_arcade_unique_players
        SELECT user_id FROM tg_arcade_v2_score_events WHERE typeof(user_id)='integer' AND user_id>0""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS tg_arcade_unique_score_players
        AFTER INSERT ON tg_arcade_v2_score_events
        WHEN typeof(NEW.user_id)='integer' AND NEW.user_id>0
        BEGIN
          INSERT OR IGNORE INTO tg_arcade_unique_players VALUES(NEW.user_id);
        END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS tg_arcade_unique_farm_players
        AFTER INSERT ON farm_yards
        WHEN typeof(NEW.uid)='integer' AND NEW.uid>0
        BEGIN
          INSERT OR IGNORE INTO tg_arcade_unique_players VALUES(NEW.uid);
        END""")
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='tg_arcade_competition_season1'").fetchone():
        db.execute("""CREATE TRIGGER IF NOT EXISTS tg_arcade_unique_season1_players
            AFTER INSERT ON tg_arcade_competition_season1
            BEGIN
              INSERT OR IGNORE INTO tg_arcade_unique_players VALUES(NEW.user_id);
              INSERT OR IGNORE INTO tg_arcade_game_users SELECT NEW.chat_id,NEW.game,NEW.user_id
                WHERE NEW.game IN ('xo','million','pool','carrom','hockey','ludo','color_control','question_bank');
            END""")
    db.commit()


def _record_unique(db, users):
    rows = [(uid,) for uid in users if type(uid) is int and 0<uid<2**63]
    if rows:
        db.executemany("INSERT OR IGNORE INTO tg_arcade_unique_players VALUES(?)",rows)


def unique_total(db):
    return db.execute("SELECT COUNT(*) FROM tg_arcade_unique_players").fetchone()[0]


def record(db,cid,kind,users):
    humans={uid for uid in users if type(uid) is int and 0<uid<2**63}
    if kind not in GAMES or not humans:return
    db.execute("SAVEPOINT game_usage")
    try:
        if cid < 0:
            db.executemany("INSERT OR IGNORE INTO tg_arcade_game_users VALUES(?,?,?)",
                           [(cid,kind,uid) for uid in humans])
        _record_unique(db,humans)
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
    result.update((game,count) for game,count in db.execute("SELECT game,COUNT(*) FROM tg_arcade_game_users WHERE chat_id=? GROUP BY game",(cid,)) if game != "hockey")
    result["farm"]=total(db,cid,"farm")
    return result


def add_room(db,room,view):
    if room is None or not isinstance(view,dict) or not view.get("phase"):return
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
            elif kind in ("color_control","ludo"):
                players=room.get("players",{}) if phase=="playing" else ()
            else:
                players=room.get("players",{}) if phase in ("ready","rolling","simulating","paused") else ()
            if players:
                record(db,room["cid"],kind,players)
                room["usage_counted"]=True
        if room["cid"]<0:
            view["playerCount"]=total(db,room["cid"],kind)
    except sqlite3.Error:
        # A counter must never interrupt a live match.
        log.warning("Live player count unavailable")


def add_lounge(db,cid,uid,action,view):
    if cid is None or not isinstance(view,dict):return
    try:
        private = cid > 0
        if isinstance(view.get("farmState"),dict):
            if not private:
                view["farmState"]["playerCount"]=total(db,cid,"farm")
        elif action in ("state","memory_start","memory_flip","memory_close"):
            memory=view.get("memory")
            if isinstance(memory,dict):
                if action=="memory_start":
                    record(db,cid,"memory",(uid,))
                if not private:
                    memory["playerCount"]=total(db,cid,"memory")
            elif not private:
                view["playerCounts"]=totals(db,cid)
        elif private and action=="xo_practice" and view.get("xoPractice") is True:
            record(db,cid,"xo",(uid,))
        elif private and action=="seal_practice" and view.get("sealPractice") is True:
            record(db,cid,"seal",(uid,))
        if action in ("state","memory_start","xo_practice","seal_practice"):
            view["uniqueGameUsers"]=unique_total(db)
    except sqlite3.Error:
        log.warning("Lounge player count unavailable")
