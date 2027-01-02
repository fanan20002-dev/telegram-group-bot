"""Owner-authorized one-time guide album and bot-apps announcement in the test group only."""
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile
import asyncio
import logging
import hashlib
from urllib.parse import urlparse
import os
from telegram import InputFile, InputMediaPhoto, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.error import BadRequest, Forbidden, RetryAfter
from cryptography.fernet import Fernet
from quiz_scheduler import title_key
import group_reply_wizard

LOG=logging.getLogger("groupbot.kfu_password_guide")
RUN="kfu-password-guide-test-20270102T103640Z"
TEST_BATCH="4c299f22-bbe6-4e78-9e63-1ed238983fe7"
START=datetime(2027,1,2,10,36,40,tzinfo=timezone.utc)
END=datetime(2027,1,2,11,30,tzinfo=timezone.utc)
ASSET=Path(__file__).with_name("kfu_password_guide_20270102.enc")
CAPTION="""🎓 <b>بعد تفعيل الأرقام الجامعية</b>
جامعة الملك فيصل | خطوات إعداد كلمة المرور
━━━━━━━━━━━━━━

إذا تعذّر دخولك إلى الخدمات الإلكترونية بعد تفعيل رقمك الجامعي، ابدأ بتأسيس كلمة المرور أو تحديثها.

📌 الدليل المصوّر أعلاه يشرح خطوات الدخول إلى النظام وتحديث كلمة المرور والجوال، بالترتيب.

🔗 <a href="https://gate.kfu.edu.sa/">نظام تحديث كلمة المرور والجوال</a>

━━━━━━━━━━━━━━
🛡️ <b>درع القروبات | حماية وخدمات</b>
📱 رحلتك الدراسية أسهل مع خدمات الطالب والتقويم الجامعي والتطبيقات التفاعلية. اكتشفها من الزر أدناه!"""
BUTTONS=InlineKeyboardMarkup([
    [InlineKeyboardButton("📱 فتح التطبيقات التفاعلية",url="https://t.me/khaled211_bot?start=apps")],
    [InlineKeyboardButton("🔑 نظام تحديث كلمة المرور والجوال",url="https://gate.kfu.edu.sa/")],
])

def now():
    return datetime.now(timezone.utc)

def active():
    return START<=now()<END

def resolve(db,owner):
    # The just-verified saved-reply test is the most recent binding to the user's
    # actual test group; it disambiguates repeated group titles using the
    # confirmed keyword and previous test-quiz registration.
    target=group_reply_wizard.test_reply_target(db,now())
    proven=int(target[0]) if target and target[1]==0 else None
    # The user supplied this exact invite again at 13:43. Only its digest is retained.
    fingerprint="55f6559e6ba6d8a71baa672c2d540b19035b8e02241e1b489f35e71e82db2e7d"
    matched=set()
    for table in ("group_link_directory","managed_join_invite_links"):
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():continue
        restriction=" WHERE active=1" if table=="managed_join_invite_links" else ""
        for cid,link in db.execute(f"SELECT chat_id,invite_link FROM {table}"+restriction):
            if not link:continue
            u=urlparse(str(link).strip())
            if u.hostname not in ("t.me","telegram.me"):continue
            token=u.path.rstrip("/").split("/")[-1]
            if u.path.startswith("/joinchat/"):token="+"+token
            if hashlib.sha256(token.encode()).hexdigest()==fingerprint:matched.add(int(cid))
    if matched and (len(matched)!=1 or (proven is not None and proven not in matched)):return None
    cid=next(iter(matched)) if matched else proven
    if cid is None:return None
    row=db.execute("""SELECT e.title,w.title FROM external_group_control e
        JOIN watched_groups w ON w.chat_id=e.chat_id
        WHERE e.chat_id=? AND e.is_external=0 AND e.enabled=1 AND e.is_member=1""",(cid,)).fetchone()
    if cid>=0 or not row or not any(title_key(t)=="تجربه" for t in row if t):return None
    return cid

def load_images():
    encrypted=ASSET.read_bytes()
    key=os.environ.get("DURR_KFU_GUIDE_TEST_KEY","").strip()
    if not key:raise ValueError("missing_asset_key")
    raw=Fernet(key.encode("ascii")).decrypt(encrypted)
    out=[]
    with ZipFile(BytesIO(raw)) as z:
        if sorted(z.namelist())!=["1.png","2.png","3.png"]:raise ValueError("invalid_assets")
        for i in range(1,4):
            data=z.read(f"{i}.png")
            if not data.startswith(b"\x89PNG\r\n\x1a\n") or len(data)>2_000_000:raise ValueError("invalid_image")
            out.append(data)
    return out

async def call(fn,**kw):
    for i in range(3):
        try:return await fn(**kw)
        except RetryAfter as exc:
            delay=exc.retry_after
            if hasattr(delay,"total_seconds"):delay=delay.total_seconds()
            if i==2 or delay>45 or now().timestamp()+delay+1>=END.timestamp():raise
            await asyncio.sleep(float(delay)+1)

async def verify(bot,db,owner,cid,me):
    if not active() or resolve(db,owner)!=cid:return False
    try:
        chat=await call(bot.get_chat,chat_id=cid)
        bm=await call(bot.get_chat_member,chat_id=cid,user_id=me.id)
        om=await call(bot.get_chat_member,chat_id=cid,user_id=owner)
        # The primary bot owner explicitly authorized posting via their bot in
        # this verified internal test group. Require their current membership
        # and the bot's actual admin rights, not Telegram creator status.
        same_title=chat.type in ("group","supergroup") and title_key(chat.title)=="تجربه"
        owner_present=om.status in ("creator","administrator","member") or (om.status=="restricted" and getattr(om,"is_member",False))
        bot_admin=bm.status in ("administrator","creator")
        LOG.info("KFU guide test verified title=%s bot_admin=%s owner_present=%s",same_title,bot_admin,owner_present)
        return bool(same_title and bot_admin and owner_present and resolve(db,owner)==cid)
    except Exception:return False

def receipt(db):
    return db.execute("SELECT chat_id,album_status,text_status FROM kfu_guide_test_receipts WHERE run=?",(RUN,)).fetchone()

async def publish(bot,db,owner):
    if not active():return
    try:await _publish(bot,db,owner)
    except Exception as exc:
        LOG.warning("KFU guide test publication stopped: %s",type(exc).__name__)

async def _publish(bot,db,owner):
    if not active() or not owner:return
    me=await bot.get_me()
    if (me.username or "").lower()!="khaled211_bot":return
    cid=resolve(db,owner)
    if not cid or not await verify(bot,db,owner,cid,me):
        LOG.warning("KFU guide test publication: test group not verified");return
    db.execute("""CREATE TABLE IF NOT EXISTS kfu_guide_test_receipts(
        run TEXT PRIMARY KEY,chat_id INTEGER NOT NULL,album_status TEXT NOT NULL,text_status TEXT NOT NULL,
        album_count INTEGER DEFAULT 0,text_message_id INTEGER,album_retry_used INTEGER DEFAULT 0)""")
    if "album_retry_used" not in {r[1] for r in db.execute("PRAGMA table_info(kfu_guide_test_receipts)")} :
        db.execute("ALTER TABLE kfu_guide_test_receipts ADD COLUMN album_retry_used INTEGER NOT NULL DEFAULT 0")
    db.execute("INSERT OR IGNORE INTO kfu_guide_test_receipts(run,chat_id,album_status,text_status) VALUES(?,?,'pending','pending')",(RUN,cid))
    # A previous uncertain send is never repeated across restart.
    db.execute("UPDATE kfu_guide_test_receipts SET album_status='unknown' WHERE run=? AND album_status='sending'",(RUN,))
    db.execute("UPDATE kfu_guide_test_receipts SET text_status='unknown' WHERE run=? AND text_status='sending'",(RUN,))
    # Earlier album Telegram rejected definitively with zero confirmed images.
    # The multipart field omitted attach://. Retry once with correct references.
    db.execute("UPDATE kfu_guide_test_receipts SET album_status='pending',album_retry_used=1 WHERE run=? AND album_status='failed' AND album_count=0 AND album_retry_used=0",(RUN,))
    db.commit()
    row=receipt(db)
    if row[0]!=cid:return
    if row[1]=="pending":
        pictures=load_images()
        if not await verify(bot,db,owner,cid,me):return
        if db.execute("UPDATE kfu_guide_test_receipts SET album_status='sending' WHERE run=? AND album_status='pending'",(RUN,)).rowcount!=1:return
        db.commit()
        status="unknown";count=0
        try:
            media=[InputMediaPhoto(media=InputFile(data,filename=f"guide-{i}.png",attach=True),caption="🎓 بعد تفعيل الأرقام الجامعية | الدليل المصور" if i==1 else None) for i,data in enumerate(pictures,1)]
            messages=await call(bot.send_media_group,chat_id=cid,media=media)
            count=len([m for m in messages if getattr(m,"message_id",0)])
            if count==3:status="sent"
        except (BadRequest,Forbidden,RetryAfter) as exc:
            status="failed"
            LOG.warning("KFU guide test album rejected: %s: %s",type(exc).__name__,str(exc)[:160])
        except Exception:pass
        db.execute("UPDATE kfu_guide_test_receipts SET album_status=?,album_count=? WHERE run=?",(status,count,RUN));db.commit()
        LOG.info("KFU guide test album status=%s confirmed_images=%s",status,count)
    row=receipt(db)
    if row[1]=="sent" and row[2]=="pending":
        if not await verify(bot,db,owner,cid,me):return
        if db.execute("UPDATE kfu_guide_test_receipts SET text_status='sending' WHERE run=? AND text_status='pending'",(RUN,)).rowcount!=1:return
        db.commit();status="unknown";mid=None
        try:
            sent=await call(bot.send_message,chat_id=cid,text=CAPTION,parse_mode="HTML",disable_web_page_preview=True,reply_markup=BUTTONS)
            mid=getattr(sent,"message_id",None)
            if mid:status="sent"
        except (BadRequest,Forbidden,RetryAfter):status="failed"
        except Exception:pass
        db.execute("UPDATE kfu_guide_test_receipts SET text_status=?,text_message_id=? WHERE run=?",(status,mid,RUN));db.commit()
        LOG.info("KFU guide test announcement status=%s",status)
    summary=db.execute("SELECT album_status,album_count,text_status FROM kfu_guide_test_receipts WHERE run=?",(RUN,)).fetchone()
    LOG.info("KFU guide test complete album=%s images=%s announcement=%s other_groups=0 pinned=0",*summary)
