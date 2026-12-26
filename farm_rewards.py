"""One-time farm milestone rewards, inside the existing farm savepoint."""
import farm_economy as e

AMOUNT = 6000
TARGET = 1500
WINDOW = 30 * 86400
WELCOME = "هدية بداية المزرعة"
MILESTONE = "الحصاد الأول"
REWARD_LOG = "هدية تشجيعية لإنجاز الحصاد الأول"


def install(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS farm_harvest_proof(
        cid INTEGER NOT NULL, uid INTEGER NOT NULL, PRIMARY KEY(cid,uid));
    CREATE TABLE IF NOT EXISTS farm_first_harvest_rewards(
        uid INTEGER PRIMARY KEY,cid INTEGER NOT NULL,at INTEGER NOT NULL);
    CREATE INDEX IF NOT EXISTS farm_first_open_idx ON farm_log(uid,reason,at);
    INSERT OR IGNORE INTO farm_harvest_proof(cid,uid)
        SELECT DISTINCT cid,uid FROM farm_ops WHERE action='harvest';
    """)


def record_harvest(y):
    y.db.execute("INSERT OR IGNORE INTO farm_harvest_proof(cid,uid) VALUES(?,?)",(y.cid,y.uid))


def evaluate(y, allow_award=True):
    db=y.db
    paid=db.execute("SELECT at FROM farm_first_harvest_rewards WHERE uid=?",(y.uid,)).fetchone()
    if paid:
        return {"status":"received","amount":AMOUNT,"target":TARGET,"at":paid[0]}
    started=db.execute("SELECT MIN(at) FROM farm_log WHERE uid=? AND reason=?",(y.uid,WELCOME)).fetchone()[0]
    due=started+WINDOW if started is not None else None
    if due is None or y.t>due or y.t<started:
        return {"status":"expired","amount":AMOUNT,"target":TARGET}
    harvest=db.execute("SELECT 1 FROM farm_harvest_proof WHERE cid=? AND uid=?",(y.cid,y.uid)).fetchone() is not None
    result={"status":"available","amount":AMOUNT,"target":TARGET,"due":due,"harvested":harvest}
    if not allow_award or not harvest or max(y.s["coins"],y.s.get("highestBalance",0))<TARGET or y.s["coins"]+AMOUNT>e.MAX_COINS:
        return result
    row=db.execute("INSERT OR IGNORE INTO farm_first_harvest_rewards(uid,cid,at) VALUES(?,?,?)",(y.uid,y.cid,y.t))
    if row.rowcount==1:
        e.add(y.s,AMOUNT)
        y.log(AMOUNT,REWARD_LOG)
        y.s["notice"]="🎁 حققت الحصاد الأول خلال ٣٠ يومًا! أُضيفت ٦٬٠٠٠ عملة إلى محفظتك."
        return {"status":"received","amount":AMOUNT,"target":TARGET,"at":y.t}
    return result
