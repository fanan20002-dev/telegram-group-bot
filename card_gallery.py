"""Signed-in bot users' moderated card gallery. Originals are never stored."""
import base64
import binascii
import io
import json
import math
import re
import secrets
import sqlite3
import time
from contextlib import closing
from threading import BoundedSemaphore

from PIL import Image, ImageOps

MAX_INPUT = 5 * 1024 * 1024
MAX_BODY = ((MAX_INPUT + 2)//3)*4 + 4096
MAX_PIXELS = 16_000_000
MAX_EDGE = 1600
MAX_OUTPUT = 900 * 1024
MAX_ACTIVE = 20
CATEGORIES = {"nature","wedding","baby","events","greetings","other"}
MIMES = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}
# PDFium is not thread-safe. A single nonblocking slot also caps image memory.
RENDER_SLOT = BoundedSemaphore(1)
SCHEMA = """
CREATE TABLE IF NOT EXISTS tg_card_gallery(
    id TEXT PRIMARY KEY, submitter INTEGER NOT NULL, title TEXT NOT NULL,
    category TEXT NOT NULL, display_label TEXT NOT NULL, allow_reuse INTEGER NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('pending','approved','rejected','withdrawn')),
    image BLOB, created INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS tg_card_gallery_status ON tg_card_gallery(status, created DESC);
CREATE INDEX IF NOT EXISTS tg_card_gallery_submitter ON tg_card_gallery(submitter, created DESC);
"""
COLS = "id,title,category,display_label,allow_reuse,status"


class Problem(ValueError):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


def _pdf_image(raw):
    import pypdfium2 as pdfium

    if not re.match(rb"%PDF-[0-9]\.[0-9]", raw):
        raise ValueError("not PDF")
    with closing(pdfium.PdfDocument(raw)) as pdf:
        if len(pdf) < 1:
            raise ValueError("empty PDF")
        with closing(pdf[0]) as page:
            w, h = page.get_size()
            if not all(math.isfinite(x) and 1 <= x <= 20_000 for x in (w,h)):
                raise ValueError("invalid page size")
            with closing(page.render(scale=min(3, MAX_EDGE / max(w,h)))) as bitmap:
                return bitmap.to_pil().copy()


def sanitize_image(mime, encoded):
    if mime not in (*MIMES, "application/pdf"):
        raise Problem(415, "يُقبل JPG أو PNG أو WebP أو PDF فقط.")
    if not isinstance(encoded, str) or not encoded or len(encoded) > ((MAX_INPUT+2)//3)*4:
        raise Problem(413, "الحد الأقصى لحجم الملف ٥ ميغابايت.")
    if not RENDER_SLOT.acquire(blocking=False):
        raise Problem(503, "يجري تجهيز ملف آخر. حاول مرة ثانية بعد قليل.")
    try:
        raw = base64.b64decode(encoded, validate=True)
        if not raw or len(raw) > MAX_INPUT:
            raise Problem(413, "الحد الأقصى لحجم الملف ٥ ميغابايت.")
        if mime == "application/pdf":
            image = _pdf_image(raw)
        else:
            with Image.open(io.BytesIO(raw), formats=[MIMES[mime]]) as source:
                if source.width * source.height > MAX_PIXELS or getattr(source,"is_animated",False):
                    raise Problem(422, "اختر صورة ثابتة بأبعاد أصغر.")
                image = ImageOps.exif_transpose(source)
        with image:
            image.thumbnail((MAX_EDGE, MAX_EDGE), Image.Resampling.LANCZOS)
            # Decode onto a fresh RGB canvas; metadata, profiles, EXIF and original bytes are discarded.
            with image.convert("RGBA") as rgba, Image.new("RGB", rgba.size, "white") as canvas:
                canvas.paste(rgba, mask=rgba.getchannel("A"))
                for quality in (83, 70, 55, 35):
                    stream = io.BytesIO()
                    canvas.save(stream, format="WEBP", quality=quality, method=3)
                    if stream.tell() <= MAX_OUTPUT:
                        return stream.getvalue()
    except Problem:
        raise
    except ImportError:
        raise Problem(503, "عرض PDF غير متاح حاليًا.") from None
    except (OSError, ValueError, binascii.Error, Image.DecompressionBombError, RuntimeError, OverflowError):
        raise Problem(422, "تعذّر قراءة الملف. تأكد من صيغته وسلامته.") from None
    finally:
        RENDER_SLOT.release()
    raise Problem(422, "اختر صورة بأبعاد أصغر.")


def _item(row):
    return dict(id=row[0], title=row[1], category=row[2], displayLabel=row[3],
                allowReuse=False, status=row[5])


def _text(value, limit, required=False):
    if not isinstance(value,str) or len(value)>limit:
        raise Problem(400, f"الحد الأقصى للنص {limit} حرفًا.")
    from student_web import text_field
    result = text_field(value,limit).strip()
    if required and not result:
        raise Problem(400, "أكمل الحقول المطلوبة.")
    return result


def operation(db, uid, owner_id, body):
    is_owner = uid == owner_id
    action = body.get("action")
    if action == "list":
        scope = body.get("scope","gallery")
        if scope == "gallery":
            param = ("approved",)
            where = "status=?"
        elif scope == "mine":
            param = (uid,)
            where = "submitter=?"
        elif scope == "review":
            if not is_owner:
                raise Problem(403, "هذه الصلاحية لمالك البوت فقط.")
            param = ("pending",)
            where = "status=?"
        else:
            raise Problem(400, "قائمة غير صالحة.")
        offset = body.get("offset",0)
        if type(offset) is not int or not 0 <= offset <= 100_000:
            raise Problem(400, "رقم صفحة غير صالح.")
        rows = db.execute(f"SELECT {COLS} FROM tg_card_gallery WHERE {where} ORDER BY created DESC, id LIMIT 13 OFFSET ?",(*param,offset)).fetchall()
        return {"items":[_item(row) for row in rows[:12]],"nextOffset":offset + 12 if len(rows)>12 else None,"canReview":is_owner}

    if action == "submit":
        if body.get("consent") is not True:
            raise Problem(400, "يلزم تأكيد موافقتك على النشر داخل المعرض بعد المراجعة.")
        if type(body.get("allowReuse",False)) is not bool:
            raise Problem(400,"طلب غير صالح.")
        title = _text(body.get("title"),100,True)
        category = _text(body.get("category"),40,True)
        if category not in CATEGORIES:
            raise Problem(400,"اختر قسمًا من القائمة.")
        display = _text(body.get("displayLabel",""),60)
        mime = body.get("mime")
        if not isinstance(mime,str):
            raise Problem(415,"صيغة الملف غير صالحة.")
        now=int(time.time())
        def submission_quota():
            active=db.execute("SELECT count(*) FROM tg_card_gallery WHERE submitter=? AND status IN ('pending','approved')",(uid,)).fetchone()[0]
            if active>=MAX_ACTIVE:
                raise Problem(429,"بلغت حد التصاميم النشطة. اسحب تصميمًا قبل إضافة آخر.")
            recent=db.execute("SELECT count(*) FROM tg_card_gallery WHERE submitter=? AND created>=?",(uid,now-86400)).fetchone()[0]
            if recent>=5:
                raise Problem(429,"الحد الأقصى خمسة تصاميم جديدة خلال ٢٤ ساعة.")
            if db.execute("SELECT count(*) FROM tg_card_gallery WHERE image IS NOT NULL").fetchone()[0]>=500:
                raise Problem(409,"المعرض ممتلئ الآن. تقدر تعيد المحاولة لاحقًا.")
        submission_quota()
        image=sanitize_image(mime,body.get("imageBase64"))
        with db:
            db.execute("BEGIN IMMEDIATE")
            submission_quota()
            ident = secrets.token_hex(12)
            row = (ident,title,category,display,False,"pending")
            db.execute(f"INSERT INTO tg_card_gallery({COLS},submitter,image,created) VALUES(?,?,?,?,?,?,?,?,?)",(*row,uid,image,now))
        return {"item":_item(row)}

    if action not in ("open","approve","reject","withdraw"):
        raise Problem(400, "طلب غير صالح.")
    if action in ("approve","reject") and not is_owner:
        raise Problem(403, "هذه الصلاحية لمالك البوت فقط.")
    ident = body.get("id")
    if not isinstance(ident,str) or not re.fullmatch("[a-f0-9]{24}",ident):
        raise Problem(404, "التصميم غير متاح.")

    def get_row(blob=False):
        extra = ",image" if blob else ""
        record = db.execute(f"SELECT {COLS},submitter{extra} FROM tg_card_gallery WHERE id=?",(ident,)).fetchone()
        if not record:
            raise Problem(404, "التصميم غير متاح.")
        return record

    if action == "open":
        purpose = body.get("purpose","view")
        if purpose not in ("view","thumbnail","reuse"):
            raise Problem(400,"الغرض غير صالح.")
        if purpose == "reuse":
            raise Problem(403, "تصاميم الأعضاء للعرض فقط.")
        row = get_row(blob=True)
        if row[5] != "approved" and not (row[5] == "pending" and (row[6] == uid or is_owner)):
            raise Problem(404, "التصميم غير متاح.")
        raw = row[7]
        if purpose == "thumbnail":
            with Image.open(io.BytesIO(raw), formats=["WEBP"]) as image:
                image.thumbnail((300,300), Image.Resampling.LANCZOS)
                with io.BytesIO() as out:
                    image.save(out,format="WEBP",quality=72)
                    raw = out.getvalue()
        return {"item":_item(row),"mime":"image/webp","imageBase64":base64.b64encode(raw).decode("ascii")}

    with db:
        db.execute("BEGIN IMMEDIATE")
        row = get_row()
        if action == "withdraw" and not (is_owner or row[6] == uid):
            raise Problem(404,"التصميم غير متاح.")
        destinations = {"approve":"approved","reject":"rejected","withdraw":"withdrawn"}
        target = destinations[action]
        if row[5] == target:
            return {"item":_item(row)}
        if row[5] != "pending" and not (action == "withdraw" and row[5] == "approved"):
            raise Problem(409, "لا يمكن تغيير حالة هذا التصميم.")
        db.execute("UPDATE tg_card_gallery SET status=?, image=CASE WHEN ?='approved' THEN image ELSE NULL END WHERE id=?",(target,target,ident))
        return {"item":_item((*row[:5],target))}


def handle(handler, token, db_path, owner_id):
    """Process an already-routed POST to /api/card-gallery."""
    from student_web import response, verify_init_data

    uid = verify_init_data(handler.headers.get("X-Telegram-Init-Data",""),token)
    if not uid:
        response(handler,401,{"error":"افتح بطاقتك من زر البوت في تيليجرام من جديد."})
        return True
    try:
        if handler.headers.get("Content-Type","").split(";")[0].strip().lower() != "application/json":
            raise Problem(415,"صيغة الطلب غير صالحة.")
        raw_length = handler.headers.get("Content-Length","")
        if not re.fullmatch(r"[0-9]{1,10}",raw_length):
            raise Problem(400,"حجم الطلب غير صالح.")
        length = int(raw_length)
        if not 2 <= length <= MAX_BODY:
            raise Problem(413,"حجم الطلب غير صالح.")
        try:
            body = json.loads(handler.rfile.read(length))
        except (UnicodeError,ValueError,RecursionError):
            raise Problem(400,"طلب غير صالح.") from None
        if not isinstance(body,dict):
            raise Problem(400,"طلب غير صالح.")
        with closing(sqlite3.connect(db_path,timeout=4)) as db:
            db.executescript(SCHEMA)
            result = operation(db,uid,owner_id,body)
        response(handler,200,result)
    except Problem as exc:
        response(handler,exc.status,{"error":str(exc)})
    except sqlite3.Error:
        response(handler,503,{"error":"المعرض غير متاح حاليًا. حاول مرة ثانية."})
    return True
