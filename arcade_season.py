"""Competitive game season. Earlier records remain separate and untouched."""
START_POINTS = 5
TABLE = "tg_arcade_competition_season1"
SCORING = {-1, 0, 3}


def install(db):
    db.execute(f"""CREATE TABLE IF NOT EXISTS {TABLE}(
        chat_id INTEGER NOT NULL CHECK(chat_id < 0),
        event_id TEXT NOT NULL,
        user_id INTEGER NOT NULL CHECK(user_id > 0),
        display_name TEXT NOT NULL,
        game TEXT NOT NULL,
        points INTEGER NOT NULL CHECK(points IN (-1,0,3)),
        won INTEGER NOT NULL CHECK(won = (points=3)),
        play_date TEXT NOT NULL,
        PRIMARY KEY(chat_id,event_id,user_id))""")
    db.execute(f"""CREATE INDEX IF NOT EXISTS tg_arcade_season1_board
        ON {TABLE}(chat_id,game,play_date,user_id)""")
    db.execute(f"""CREATE INDEX IF NOT EXISTS tg_arcade_season1_account
        ON {TABLE}(chat_id,user_id,play_date)""")
    db.commit()


def record(db,cid,event_id,uid,name,game,points,day):
    if type(uid) is not int or uid<=0 or type(cid) is not int or cid>=0 or points not in SCORING:
        return False
    result=db.execute(f"""INSERT OR IGNORE INTO {TABLE}
        (chat_id,event_id,user_id,display_name,game,points,won,play_date)
        VALUES(?,?,?,?,?,?,?,?)""",(cid,event_id,uid,str(name)[:80] or "لاعب",game,points,int(points==3),day))
    db.commit()
    return result.rowcount==1


def total(db,cid,uid,game=None):
    extra=" AND game=?" if game is not None else ""
    args=(cid,uid,game) if game is not None else (cid,uid)
    points=db.execute(f"""SELECT COALESCE(SUM(points),0) FROM {TABLE}
        WHERE chat_id=? AND user_id=?{extra}""",args).fetchone()[0]
    return START_POINTS+int(points)


def rankings(db,cid,*,game=None,uid=None,start="0001-01-01",excluded=0):
    filters=["e.chat_id=?","e.play_date>=?"]
    args=[cid,start]
    if excluded:
        filters.append("e.user_id<>?");args.append(excluded)
    recent_game="AND recent.game=e.game" if game is not None else ""
    if game is not None:
        filters.append("e.game=?");args.append(game)
    if uid is not None:
        filters.append("e.user_id=?");args.append(uid)
    return db.execute(f"""SELECT e.user_id, {START_POINTS}+SUM(e.points), COUNT(*),SUM(e.won),
        (SELECT display_name FROM {TABLE} recent WHERE recent.chat_id=e.chat_id AND
            recent.user_id=e.user_id {recent_game} ORDER BY recent.rowid DESC LIMIT 1)
        FROM {TABLE} e WHERE {' AND '.join(filters)} GROUP BY e.user_id
        ORDER BY SUM(e.points) DESC,SUM(e.won) DESC,e.user_id LIMIT 10""",args).fetchall()


def board(db,cid,game,uid,label,excluded=0):
    return {"rows":[{"name":name,"points":points,"wins":wins,"title":label(total(db,cid,player))}
                     for player,points,_,wins,name in rankings(db,cid,game=game,excluded=excluded)],
            "mine":None if uid==excluded else {"points":total(db,cid,uid,game),"title":label(total(db,cid,uid))}}
