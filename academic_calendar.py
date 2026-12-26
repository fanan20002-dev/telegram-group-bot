"""Private opt-in academic reminders backed by official KFU calendar snapshots."""
import asyncio
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
import logging
from pathlib import Path
import sqlite3
import time

from telegram.error import Forbidden, RetryAfter
import kfu_calendar_source as official
import student_web

LOG = logging.getLogger("groupbot.academic_calendar")
RIYADH = timezone(timedelta(hours=3))
LEADS = (1440, 60)
MAX_STALE = 45 * 60
REFRESH = 300
TICK = 30


@contextmanager
def database(path):
    db = sqlite3.connect(path, timeout=7)
    try:
        with db:
            yield db
    finally:
        db.close()


def install(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS tg_academic_source (
      id TEXT PRIMARY KEY, checked INTEGER NOT NULL, events TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS tg_academic_subscription (
      uid INTEGER NOT NULL, event_id TEXT NOT NULL, phase TEXT NOT NULL,
      leads TEXT NOT NULL, saved_target INTEGER NOT NULL,
      PRIMARY KEY(uid,event_id)
    );
    CREATE TABLE IF NOT EXISTS tg_academic_release (
      id TEXT PRIMARY KEY, edition TEXT NOT NULL, url TEXT NOT NULL,
      published INTEGER NOT NULL, probed INTEGER NOT NULL
    );
    CREATE TABLE IF NOT EXISTS tg_academic_delivery (
      uid INTEGER NOT NULL, event_id TEXT NOT NULL, phase TEXT NOT NULL,
      target INTEGER NOT NULL, lead INTEGER NOT NULL, claimed INTEGER NOT NULL,
      PRIMARY KEY(uid,event_id,phase,target,lead)
    );
    """)
    # This snapshot contains public dates captured and validated during the build.
    # Never replace newer data, or label these dates as freshly looked up at startup.
    if db.execute("SELECT COUNT(*) FROM tg_academic_source").fetchone()[0] < len(official.SOURCES):
        try:
            seed=json.loads(Path(__file__).with_name("kfu_calendar_seed.json").read_text("utf-8"))
            for sid,events in seed["sources"].items():
                if sid in official.SOURCES and events:
                    db.execute("INSERT OR IGNORE INTO tg_academic_source VALUES(?,?,?)",
                               (sid,seed["captured"],json.dumps(events,ensure_ascii=False)))
            db.commit()
        except (OSError,ValueError,KeyError,TypeError):
            LOG.warning("Academic calendar has no startup snapshot; awaiting official refresh")


def snapshot(db):
    return {key:(checked,[official.normalize_event(e) for e in json.loads(data)]) for key,checked,data in
            db.execute("SELECT id,checked,events FROM tg_academic_source")}


def refresh(path):
    now=int(time.time())
    for sid in official.SOURCES:
        try:
            default=official.SOURCES[sid]
            baseline=official.BASE_EDITIONS[sid]
            with database(path) as db:
                prior=db.execute("SELECT edition,url,published,probed FROM tg_academic_release WHERE id=?",(sid,)).fetchone()
            edition,url,published,probed=prior or (baseline,default,0,0)
            events=None
            try:
                events=official.fetch_source(sid) if url==default else official.fetch_source(sid,url)
            except Exception:
                LOG.warning("Could not refresh the current calendar for %s",sid)
            if now-probed>=3600:
                probed=now
                for candidate in official.next_sources(sid,edition):
                    try:
                        new=official.fetch_source(sid,candidate)
                        latest=max((e.get("edition",baseline) for e in new),default=baseline)
                        if latest>edition and sum(e["edition"]==latest and e["end"]>now for e in new)>=3:
                            events, url = new, candidate
                            break
                    except Exception:
                        continue
            with database(path) as db:
                if events:
                    if (len(events)>500 or any(e["source"]!=sid or e["start"]>=e["end"] for e in events)
                            or len({e["id"] for e in events})!=len(events)):
                        raise ValueError("Invalid official source snapshot")
                    latest=max(e.get("edition",baseline) for e in events)
                    if latest>=edition:
                        if latest>edition and sum(e.get("edition")==latest and e["end"]>now for e in events)>=3:
                            edition,published=latest,now
                        db.execute("INSERT OR REPLACE INTO tg_academic_source VALUES(?,?,?)",
                                   (sid,now,json.dumps(events,ensure_ascii=False)))
                        LOG.info("Academic calendar refreshed: %s (%d events)",sid,len(events))
                db.execute("INSERT OR REPLACE INTO tg_academic_release VALUES(?,?,?,?,?)",
                           (sid,edition,url,published,probed))
        except Exception:
            LOG.warning("Academic calendar source unavailable: %s; preserving last verified dates",sid)


def news(db,now):
    labels={"distance":"التعليم عن بُعد","general":"الانتظام"}
    return [{"id":sid,"edition":edition,"url":url,"label":labels.get(sid,sid),"detectedAt":seen}
            for sid,edition,url,seen in db.execute(
                "SELECT id,edition,url,published FROM tg_academic_release WHERE published>? ORDER BY published DESC",
                (now-14*86400,)) if seen>0 and sid in official.SOURCES]


def reference(event, phase):
    if event.get(phase + "Timed"):
        return int(event[phase])
    return int(datetime.fromisoformat(event[phase + "Date"] + "T09:00:00")
               .replace(tzinfo=RIYADH).timestamp())


def state(db, uid, now, body):
    if body.get("action")=="news":
        return {"ok":True,"news":news(db,now)}
    data = snapshot(db)
    links=dict(db.execute("SELECT id,url FROM tg_academic_release"))
    labels = getattr(official,"SOURCE_LABELS",{})
    sources = [{"id":sid,"label":labels.get(sid,"جامعة الملك فيصل"),"url":links.get(sid,url),
                "checkedAt":data.get(sid,(None,[]))[0]}
               for sid,url in official.SOURCES.items()]
    events = sorted((e for _, records in data.values() for e in records
                     if e["end"] >= now-45*86400), key=lambda e:e["start"])
    action = body.get("action")
    if action == "set":
        if not uid:
            raise student_web.Problem(401, "افتح التقويم من البوت في تيليجرام لتفعيل التنبيهات.")
        eid,leads = body.get("eventId"),body.get("leads")
        if (not isinstance(eid,str) or len(eid)>150 or not isinstance(leads,list)
                or len(leads)>2 or any(type(v) is not int or v not in LEADS for v in leads)):
            raise student_web.Problem(400, "خيارات التنبيه غير صالحة.")
        old = db.execute("SELECT phase,leads FROM tg_academic_subscription WHERE uid=? AND event_id=?",
                         (uid,eid)).fetchone()
        added = set(leads)-set(json.loads(old[1]) if old else [])
        if not leads:
            db.execute("DELETE FROM tg_academic_subscription WHERE uid=? AND event_id=?", (uid,eid))
        elif old and not added:
            db.execute("UPDATE tg_academic_subscription SET leads=? WHERE uid=? AND event_id=?",
                       (json.dumps(sorted(set(leads))),uid,eid))
        else:
            event = next((e for e in events if e["id"]==eid),None)
            if not event or now>=event["end"]:
                raise student_web.Problem(409,"انتهى هذا الموعد أو لم يعد متاحًا.")
            if now-data[event["source"]][0] > MAX_STALE:
                raise student_web.Problem(503,"لم يمكن التحقق من آخر مواعيد الجامعة. جرّب لاحقًا.")
            phase = "start" if event.get("point") else (old[0] if old else ("start" if now<event["start"] else "end"))
            if old and event.get("point") and old[0]=="end":
                db.execute("DELETE FROM tg_academic_subscription WHERE uid=? AND event_id=?", (uid,eid))
            target = reference(event,phase)
            if any(target-v*60<=now for v in added):
                raise student_web.Problem(409,"وقت التنبيه المحدد فات. اختر وقتًا أقرب للموعد إن توفر.")
            db.execute("""INSERT INTO tg_academic_subscription VALUES(?,?,?,?,?)
                       ON CONFLICT(uid,event_id) DO UPDATE SET leads=excluded.leads""",
                       (uid,eid,phase,json.dumps(sorted(set(leads))),target))
    elif action != "list":
        raise student_web.Problem(400,"طلب غير صالح.")
    point_ids={e["id"] for e in events if e.get("point")}
    records = (db.execute("SELECT event_id,phase,leads FROM tg_academic_subscription WHERE uid=?",(uid,))
               .fetchall() if uid else [])
    return {"ok":True,"now":now,"sources":sources,"events":events,"news":news(db,now),
            "subscriptions":{eid:json.loads(v) for eid,phase,v in records if eid not in point_ids or phase=="start"},
            "subscriptionsTargets":{eid:phase for eid,phase,_ in records if eid not in point_ids or phase=="start"}}


def handle_post(handler,path,token,db_path):
    if path != "/api/academic":
        return False
    try:
        if handler.headers.get("Content-Type","").split(";")[0].strip().lower() != "application/json":
            raise student_web.Problem(415,"صيغة الطلب غير صالحة.")
        length = int(handler.headers.get("Content-Length","0"))
        if not 2 <= length <= 32768:
            raise student_web.Problem(413,"حجم الطلب غير صالح.")
        body = json.loads(handler.rfile.read(length).decode("utf-8"))
        if not isinstance(body,dict):
            raise ValueError("invalid body")
        raw = body.get("initData") or handler.headers.get("X-Telegram-Init-Data","")
        uid = student_web.verify_init_data(raw, token)
        if raw and not uid and body.get("action") != "list":
            raise student_web.Problem(401,"افتح التقويم من البوت في تيليجرام من جديد.")
        with database(db_path) as db:
            result = state(db,uid,int(time.time()),body)
        student_web.response(handler,200,result)
    except student_web.Problem as exc:
        student_web.response(handler,exc.status,{"ok":False,"error":exc.message})
    except (ValueError,UnicodeError):
        student_web.response(handler,400,{"ok":False,"error":"بيانات الطلب غير صالحة."})
    except sqlite3.Error:
        student_web.response(handler,503,{"ok":False,"error":"التقويم غير متاح مؤقتًا. حاول مجددًا."})
    return True


def candidates(path, now):
    with database(path) as db:
        data = snapshot(db)
        byid = {e["id"]:e for checked,events in data.values() if now-checked<=MAX_STALE for e in events}
        # Keep delivery keys long enough to cover calendar edits and application restarts.
        db.execute("DELETE FROM tg_academic_delivery WHERE target<?",(now-60*86400,))
        rows = db.execute("SELECT uid,event_id,phase,leads,saved_target FROM tg_academic_subscription"
                          " WHERE saved_target>=? ORDER BY saved_target,uid",
                          (now-90*86400,)).fetchall()
        for uid,eid,phase,leads,saved in rows:
            event = byid.get(eid)
            if not event or (phase=="end" and event.get("point")):
                continue
            target = reference(event,phase)
            if target <= now:
                continue
            if saved != target:
                yield uid,event,phase,target,0
            for lead in json.loads(leads):
                due = target - lead*60
                # Allow short interruption, never backfill old timed reminders.
                if 0 <= now-due < 600:
                    yield uid,event,phase,target,lead


def claim(path, uid, eid, phase, target, lead):
    with database(path) as db:
        active = db.execute("SELECT leads FROM tg_academic_subscription WHERE uid=? AND event_id=? AND phase=?",
                            (uid,eid,phase)).fetchone()
        if not active or (lead and lead not in json.loads(active[0])):
            return False
        return bool(db.execute("INSERT OR IGNORE INTO tg_academic_delivery VALUES(?,?,?,?,?,?)",
                               (uid,eid,phase,target,lead,int(time.time()))).rowcount)


def finish(path, uid, eid, phase, target, lead, done, forbidden=False):
    with database(path) as db:
        if forbidden:
            db.execute("DELETE FROM tg_academic_subscription WHERE uid=?",(uid,))
        elif not done:
            db.execute("DELETE FROM tg_academic_delivery WHERE uid=? AND event_id=? AND phase=? AND target=? AND lead=?",
                       (uid,eid,phase,target,lead))
        elif not lead:
            db.execute("UPDATE tg_academic_subscription SET saved_target=? WHERE uid=? AND event_id=? AND phase=?",
                       (target,uid,eid,phase))


def message(event, phase, target, lead):
    title={0:"تحديث من التقويم الجامعي",60:"باقي ساعة على الموعد",1440:"باقي ٢٤ ساعة على الموعد"}[lead]
    starts = "بداية" if phase=="start" else "نهاية"
    date = event[phase+"Date"]
    if event.get(phase+"Timed"):
        date += datetime.fromtimestamp(target,RIYADH).strftime("، %H:%M بتوقيت السعودية")
    else:
        date += " (الجامعة لم تحدد الساعة؛ وقت التذكير تنظيمي)"
    return f"🔔 {title}\n{event['title']}\n{starts} الموعد: {date}\nالمصدر الرسمي: {event['url']}"


async def worker(app,path):
    next_refresh = 0
    # Separate the network refresh from reminder delivery, so timeouts don't delay subscriptions.
    fetching = None
    try:
        while True:
            try:
                now=int(time.time())
                if now>=next_refresh and (fetching is None or fetching.done()):
                    fetching=asyncio.create_task(asyncio.to_thread(refresh,path))
                    next_refresh=now+REFRESH
                rows = await asyncio.to_thread(lambda:list(candidates(path,now)))
                sent = 0
                for uid,event,phase,target,lead in rows:
                    eid=event["id"]
                    if sent>=350:
                        break
                    if not await asyncio.to_thread(claim,path,uid,eid,phase,target,lead):
                        continue
                    sent += 1
                    try:
                        await app.bot.send_message(chat_id=uid,text=message(event,phase,target,lead),
                                                   disable_web_page_preview=True)
                    except RetryAfter as exc:
                        await asyncio.to_thread(finish,path,uid,eid,phase,target,lead,False)
                        delay=exc.retry_after
                        await asyncio.sleep(delay.total_seconds() if isinstance(delay,timedelta) else int(delay))
                        break
                    except Forbidden:
                        await asyncio.to_thread(finish,path,uid,eid,phase,target,lead,False,True)
                    except Exception:
                        await asyncio.to_thread(finish,path,uid,eid,phase,target,lead,False)
                    else:
                        await asyncio.to_thread(finish,path,uid,eid,phase,target,lead,True)
                    await asyncio.sleep(.065)
            except Exception:
                LOG.warning("Academic reminder worker will retry",exc_info=True)
            await asyncio.sleep(TICK)
    finally:
        if fetching and not fetching.done():
            fetching.cancel()
