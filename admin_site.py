"""Owner-only web console, using the existing bot and persistent database.

No separate hosting, Telegram calls on page loads, or access to external group
member data. Destructive actions remain in the existing Telegram workflows.
"""
import hashlib
import json
import os
import secrets
import sqlite3
import threading
import time
from contextlib import closing
from datetime import datetime, timezone
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import urlparse

import runtime_memory
import quiz_scheduler

ROOT = Path(__file__).resolve().parent
COOKIE = "durr_admin_session"
LOGIN_TTL = 300
SESSION_TTL = 1800
BASE = "https://telegram-group-bot-kfba.onrender.com"
# The UI can only request these existing, separately authorized workflows.
SECTIONS = {
    "home": ("لوحة الإدارة الرئيسية", "home"),
    "groups": ("القروبات الداخلية", "internal_groups_controls"),
    "staff": ("إدارة الأعضاء والإشراف", "administration"),
    "join": ("طلبات الانضمام والمحظورون", "restricted_members"),
    "security": ("الحماية والرادار الأمني", "security"),
    "publish": ("الإعلانات والنشر", "campaign_center"),
    "games": ("الألعاب والترفيه", "ga:list:0"),
    "settings": ("إعدادات القروبات", "settings"),
    "stats": ("الإحصائيات", "statistics"),
    "health": ("صحة البوت", "health"),
}
RATING_TABLES = ("tg_dir3_section_ratings", "tg_dir3_extended_section_ratings",
                 "tg_dir3_interactive_section_ratings", "tg_dir3_culture_section_ratings",
                 "tg_dir3_room_section_ratings", "tg_dir3_novel_section_ratings")
GAMES = ("farm","xo","million","pool","carrom","ludo","memory","color_control","question_bank","seal","hazzer")
SCOPE = """external_group_control e JOIN watched_groups w ON w.chat_id=e.chat_id
              WHERE e.is_external=0 AND e.enabled=1 AND e.is_member=1"""

def digest(token):
    return hashlib.sha256(token.encode("ascii")).digest()

class Access:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.Lock()
        self.code = None
        self.sessions = {}
        self.last_issue = -1e9

    def issue(self, uid, owner):
        if not owner or uid != owner: return None
        with self.lock:
            t = self.clock()
            if t - self.last_issue < 3: return None
            token = secrets.token_urlsafe(24)
            self.code = (digest(token), uid, t + LOGIN_TTL)
            self.last_issue = t
            return token

    def exchange(self, code, owner):
        if not owner or not isinstance(code, str) or len(code) != 32 or not code.isascii():
            return None
        with self.lock:
            t = self.clock()
            challenge = self.code
            if not challenge or challenge[1] != owner or t >= challenge[2] or                     not secrets.compare_digest(challenge[0], digest(code)):
                return None
            self.code = None
            self.sessions = {key: val for key,val in self.sessions.items() if val[0] == owner and val[1] > t}
            while len(self.sessions) >= 8:
                self.sessions.pop(next(iter(self.sessions)))
            token = secrets.token_urlsafe(32)
            self.sessions[digest(token)] = (owner, t + SESSION_TTL)
            return token

    def valid(self, token, owner):
        if not owner or not isinstance(token, str) or len(token) != 43 or not token.isascii():
            return False
        with self.lock:
            key = digest(token)
            val = self.sessions.get(key)
            if not val: return False
            if val[0] != owner or self.clock() >= val[1]:
                self.sessions.pop(key, None)
                return False
            return True

    def revoke(self, token):
        if isinstance(token, str) and token.isascii():
            with self.lock: self.sessions.pop(digest(token), None)

access = Access()
query_slots = threading.BoundedSemaphore(2)

def base_url():
    return os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/") or BASE

def rows(db, sql, args=()):
    return [dict(r) for r in db.execute(sql, args)]

def snapshot(path, ready, section, chat=None, offset=0):
    # Read-only connection; do not accidentally create/modify a production DB.
    if section not in ("overview","group","staff","joins","protection","ratings","games","health"):
        raise ValueError("unknown section")
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True, timeout=1)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        deadline = time.monotonic()+2
        db.set_progress_handler(lambda: int(time.monotonic() > deadline), 10000)
        db.execute("BEGIN")
        scoped = f"SELECT e.chat_id FROM {SCOPE}"
        if section == "overview":
            counts = db.execute("""SELECT SUM(CASE WHEN is_external=0 THEN 1 ELSE 0 END),
                SUM(CASE WHEN is_external=1 THEN 1 ELSE 0 END) FROM external_group_control
                WHERE enabled=1 AND is_member=1""").fetchone()
            n,avg = db.execute("SELECT COUNT(*),AVG(score) FROM bot_ratings").fetchone()
            return {"internal":counts[0] or 0,"external":counts[1] or 0,
                    "users":db.execute("SELECT COUNT(*) FROM bot_unique_users").fetchone()[0],
                    "players":db.execute("SELECT COUNT(*) FROM tg_arcade_unique_players").fetchone()[0],
                    "rating":{"count":n,"average":avg},
                    "pending":db.execute(f"SELECT COUNT(*) FROM join_request_events WHERE status='pending' AND chat_id IN ({scoped})").fetchone()[0],
                    "warnings":db.execute(f"SELECT COUNT(*) FROM member_violations WHERE warning_count>0 AND chat_id IN ({scoped})").fetchone()[0],
                    "groups":rows(db, """SELECT CAST(e.chat_id AS TEXT) id, COALESCE(NULLIF(w.title,''),'قروب دون اسم') title,
                        e.bot_status status,e.last_checked_at checked,d.member_count members,d.last_updated_at updated
                        FROM external_group_control e JOIN watched_groups w ON w.chat_id=e.chat_id
                        LEFT JOIN group_link_directory d ON d.chat_id=e.chat_id
                        WHERE e.is_external=0 AND e.enabled=1 AND e.is_member=1
                        ORDER BY w.title,e.chat_id LIMIT 500""")}
        if section == "group":
            if type(chat) is not int or not db.execute(f"SELECT 1 FROM ({scoped}) WHERE chat_id=?",(chat,)).fetchone():
                raise PermissionError("not an internal group")
            return {"members":rows(db,"""SELECT display_name, username, message_count, stars FROM member_activity
                        WHERE chat_id=? ORDER BY message_count DESC,user_id LIMIT 50 OFFSET ?""",(chat,offset)),
                    "roles":rows(db,"""SELECT CAST(r.user_id AS TEXT) id,COALESCE(NULLIF(a.display_name,''),'غير مسجل') name,
                        r.role FROM group_roles r LEFT JOIN member_activity a ON a.chat_id=r.chat_id AND a.user_id=r.user_id
                        WHERE r.chat_id=? ORDER BY r.role,r.user_id LIMIT 200""",(chat,)),
                    "features":rows(db,"SELECT capability,enabled FROM internal_group_capabilities WHERE chat_id=? ORDER BY capability",(chat,))}
        if section == "staff":
            # Recorded bot grants, not a claim that Telegram's live admin roster is complete.
            return {"roles":rows(db,f"""SELECT CAST(r.user_id AS TEXT) id,COALESCE(NULLIF(a.display_name,''),'غير مسجل') name,
                   r.role,w.title group_title FROM group_roles r JOIN watched_groups w ON w.chat_id=r.chat_id
                   LEFT JOIN member_activity a ON a.chat_id=r.chat_id AND a.user_id=r.user_id
                   WHERE r.chat_id IN ({scoped}) ORDER BY w.title,r.user_id LIMIT 200 OFFSET ?""",(offset,)),
                   "grants":rows(db,f"""SELECT CAST(c.user_id AS TEXT) id,c.capability,
                   CASE WHEN c.chat_id=0 THEN 'عام وفق صلاحية البوت' ELSE w.title END group_title
                   FROM staff_capabilities c LEFT JOIN watched_groups w ON w.chat_id=c.chat_id
                   WHERE c.chat_id=0 OR c.chat_id IN ({scoped}) ORDER BY c.user_id,c.capability LIMIT 200 OFFSET ?""",(offset,)),
                   "denials":rows(db,f"""SELECT CAST(c.user_id AS TEXT) id,c.capability,w.title group_title
                   FROM staff_capability_denials c JOIN watched_groups w ON w.chat_id=c.chat_id
                   WHERE c.chat_id IN ({scoped}) ORDER BY c.user_id,c.capability LIMIT 200 OFFSET ?""",(offset,)),
                   "deputies":rows(db,"SELECT CAST(user_id AS TEXT) id,display_name name FROM deputy_owners ORDER BY user_id LIMIT 100"),
                   "delegated":rows(db,"SELECT CAST(user_id AS TEXT) id,display_name name FROM delegated_owners ORDER BY user_id LIMIT 100"),
                   "managers":rows(db,"SELECT CAST(user_id AS TEXT) id FROM managers ORDER BY user_id LIMIT 100"),
                   "protection_managers":rows(db,"SELECT CAST(user_id AS TEXT) id FROM protection_managers ORDER BY user_id LIMIT 100")}
        if section == "joins":
            return {"items":rows(db,f"""SELECT CAST(j.user_id AS TEXT) id,j.display_name name,j.username,w.title group_title,j.requested_at requested
                    FROM join_request_events j JOIN watched_groups w ON w.chat_id=j.chat_id
                    WHERE j.status='pending' AND j.chat_id IN ({scoped})
                    ORDER BY j.requested_at DESC LIMIT 100 OFFSET ?""",(offset,))}
        if section == "protection":
            return {"violations":rows(db,f"""SELECT CAST(v.user_id AS TEXT) id,v.display_name name,w.title group_title,v.warning_count count,v.last_reason reason,v.last_at at
                       FROM member_violations v JOIN watched_groups w ON w.chat_id=v.chat_id
                       WHERE v.warning_count>0 AND v.chat_id IN ({scoped})
                       ORDER BY v.last_at DESC LIMIT 100 OFFSET ?""",(offset,)),
                    "mutes":rows(db,f"""SELECT CAST(m.user_id AS TEXT) id,COALESCE(NULLIF(a.display_name,''),'غير مسجل') name,w.title group_title,m.reason,m.muted_until until
                       FROM automatic_mutes m JOIN watched_groups w ON w.chat_id=m.chat_id
                       LEFT JOIN member_activity a ON a.chat_id=m.chat_id AND a.user_id=m.user_id
                       WHERE m.status='active' AND m.chat_id IN ({scoped})
                       ORDER BY m.muted_until LIMIT 100 OFFSET ?""",(offset,))}
        if section == "ratings":
            scores = rows(db,"SELECT score,COUNT(*) count FROM bot_ratings GROUP BY score ORDER BY score DESC")
            categories = []
            for table in RATING_TABLES:
                categories += rows(db,f"SELECT category,COUNT(*) count,AVG(score) average FROM {table} GROUP BY category")
            return {"scores":scores,"sections":categories}
        if section == "games":
            marks = ",".join("?" for _ in GAMES)
            return {"total":db.execute("SELECT COUNT(*) FROM tg_arcade_unique_players").fetchone()[0],
                    "games":rows(db,f"SELECT game,COUNT(DISTINCT user_id) count FROM tg_arcade_game_users WHERE game IN ({marks}) GROUP BY game",GAMES)}
        mem = runtime_memory.read_usage()
        audit = rows(db,"SELECT completed_at,status FROM system_audit_runs ORDER BY id DESC LIMIT 5")
        return {"ready":bool(ready),"memory":list(mem) if mem else None,"audits":audit,
                "at":datetime.now(timezone.utc).isoformat()}

def session_token(handler):
    try:
        raw=handler.headers.get("Cookie","")
        if len(raw)>4096: return ""
        cookie=SimpleCookie(); cookie.load(raw)
        return cookie[COOKIE].value if COOKIE in cookie else ""
    except Exception:
        return ""

def response(h, status, body, content_type="application/json; charset=utf-8", cookie=None):
    raw=body if isinstance(body,bytes) else json.dumps(body,ensure_ascii=False).encode()
    h.send_response(status)
    for name,value in (("Content-Type",content_type),("Content-Length",str(len(raw))),
        ("Cache-Control","no-store"),("X-Content-Type-Options","nosniff"),
        ("X-Frame-Options","DENY"),("Referrer-Policy","no-referrer"),
        ("Content-Security-Policy","default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")):
        h.send_header(name,value)
    if cookie is not None:
        h.send_header("Set-Cookie",f"{COOKIE}={cookie}; Path=/admin/; Secure; HttpOnly; SameSite=Strict; Max-Age={SESSION_TTL if cookie else 0}")
    h.end_headers(); h.wfile.write(raw)

def handle_get(h,path):
    if path == "/admin": 
        h.send_response(303); h.send_header("Location","/admin/"); h.send_header("Cache-Control","no-store"); h.end_headers(); return True
    files={"/admin/":("admin_site.html","text/html; charset=utf-8"),
           "/admin/site.css":("admin_site.css","text/css; charset=utf-8"),
           "/admin/site.js":("admin_site.js","application/javascript; charset=utf-8")}
    if path not in files: return False
    name,kind=files[path]; response(h,200,(ROOT/name).read_bytes(),kind); return True

def handle_post(h,path,db_path,owner,ready,labels=None):
    if not path.startswith("/admin/"): return False
    # Mutations (including session establishment) are same-origin JSON only.
    if h.headers.get("Origin","") != base_url() or h.headers.get_content_type()!="application/json":
        response(h,403,{"error":"طلب غير مصرح"}); return True
    if path.startswith("/admin/quiz/") and not access.valid(session_token(h),owner):
        h.close_connection=True
        response(h,401,{"error":"يلزم تسجيل الدخول."});return True
    try:
        length=int(h.headers.get("Content-Length","0"))
        if not 1<=length<=(250000 if path=="/admin/quiz/create" else 2048): raise ValueError
        body=json.loads(h.rfile.read(length))
        if not isinstance(body,dict): raise ValueError
    except (ValueError,TypeError,UnicodeError):
        response(h,400,{"error":"طلب غير صحيح"}); return True
    if path=="/admin/login":
        token=access.exchange(body.get("code"),owner)
        if not token: response(h,401,{"error":"الرمز غير صحيح أو انتهت صلاحيته."}); return True
        response(h,200,{"ok":True},cookie=token); return True
    token=session_token(h)
    if not access.valid(token,owner):
        response(h,401,{"error":"يلزم تسجيل الدخول."}); return True
    if path=="/admin/logout":
        access.revoke(token); response(h,200,{"ok":True},cookie=""); return True
    if path.startswith("/admin/quiz/"):
        if not ready:
            response(h,503,{"error":"البوت غير جاهز الآن."});return True
        if not query_slots.acquire(blocking=False):
            response(h,429,{"error":"هناك تحديث جارٍ. حاول بعد لحظات."});return True
        try:
            result=quiz_scheduler.api(db_path,owner,path.removeprefix("/admin/quiz/"),body)
            response(h,200,result)
        except PermissionError:response(h,403,{"error":"لا يسمح بهذا القروب أو الاختبار."})
        except ValueError as exc:response(h,400,{"error":str(exc)})
        except sqlite3.Error:response(h,503,{"error":"تعذر حفظ أو قراءة الجدولة."})
        finally:query_slots.release()
        return True
    if path!="/admin/data":
        response(h,404,{"error":"غير موجود"}); return True
    try:
        section=body.get("section")
        if not isinstance(section,str): raise ValueError
        offset=body.get("offset",0)
        if type(offset) is not int or not 0<=offset<=50000: raise ValueError
        raw=body.get("chat")
        chat=int(raw) if isinstance(raw,str) and len(raw)<=20 and raw.startswith("-") else None
        if not query_slots.acquire(blocking=False):
            response(h,429,{"error":"هناك تحديث جارٍ. حاول بعد لحظات."}); return True
        try:
            result=snapshot(db_path,ready,section,chat,offset)
        finally:
            query_slots.release()
        if section in ("staff","group"):
            result["labels"] = labels or {}
        response(h,200,result)
    except PermissionError: response(h,403,{"error":"لا يسمح بعرض بيانات هذا القروب."})
    except (ValueError,TypeError): response(h,400,{"error":"طلب غير صحيح."})
    except sqlite3.Error: response(h,503,{"error":"تعذر تحديث البيانات. حاول مرة أخرى."})
    return True
