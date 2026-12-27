import base64
import hashlib
import hmac
import io
import json
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from urllib.parse import urlencode

from PIL import Image
import card_gallery as gallery

TOKEN = "token-for-test-only"
OWNER = 9123
DESIGNER = 222
VIEWER = 333


def signed(uid, age=0):
    pairs = {"auth_date":str(int(time.time())-age),"user":json.dumps({"id":uid})}
    check = "\n".join(f"{key}={pairs[key]}" for key in sorted(pairs))
    secret = hmac.new(b"WebAppData",TOKEN.encode(),hashlib.sha256).digest()
    pairs["hash"] = hmac.new(secret,check.encode(),hashlib.sha256).hexdigest()
    return urlencode(pairs)


def encoded_image(fmt="JPEG"):
    output = io.BytesIO()
    colors = ["#db3131","#007031"]
    for idx, color in enumerate(colors[:2 if fmt=="PDF" else 1]):
        img = Image.new("RGB",(60+idx,40),color)
        if idx == 0:
            first = img
        else:
            second = img
    if fmt == "PDF":
        first.save(output,format=fmt,save_all=True,append_images=[second])
    else:
        exif = Image.Exif()
        exif[270] = "private metadata"
        first.save(output,format=fmt,exif=exif)
    return base64.b64encode(output.getvalue()).decode()


class Handler:
    path = "/api/card-gallery"
    def __init__(self, body, auth):
        self.raw = json.dumps(body).encode()
        self.headers = {"X-Telegram-Init-Data":auth,"Content-Length":str(len(self.raw)),"Content-Type":"application/json"}
        self.rfile = io.BytesIO(self.raw)
        self.wfile = io.BytesIO()

    def send_response(self, status):
        self.status = status

    def send_header(self,*args):
        pass

    def end_headers(self):
        pass


class GalleryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db_path = Path(directory.name)/"gallery.sqlite"

    def req(self, uid, status=200, auth=None, **data):
        handler = Handler(data, signed(uid) if auth is None else auth)
        self.assertTrue(gallery.handle(handler,TOKEN,self.db_path,OWNER))
        result = json.loads(handler.wfile.getvalue())
        self.assertEqual(handler.status,status,result)
        return result

    def submission(self, **parts):
        return dict(dict(action="submit",title="بطاقة اختبار",category="other",displayLabel="مصمم",allowReuse=False,
                    mime="image/jpeg",imageBase64=encoded_image("JPEG"),consent=True),**parts)

    def test_auth_and_moderation(self):
        self.req(DESIGNER,401,auth="",action="list")
        self.req(DESIGNER,401,auth=signed(DESIGNER).replace("hash=","hash=abc"),action="list")
        self.req(DESIGNER,401,auth=signed(DESIGNER,1_000_000),action="list")
        self.req(DESIGNER,400,**self.submission(consent=1))
        self.req(DESIGNER,400,**self.submission(allowReuse=1))
        self.req(DESIGNER,400,**self.submission(category="nonexistent"))
        item = self.req(DESIGNER,**self.submission())["item"]
        ident = item["id"]
        self.assertEqual(item["status"],"pending")
        self.assertEqual(self.req(VIEWER,action="list")["items"],[])
        self.assertEqual(self.req(DESIGNER,action="list",scope="mine")["items"],[item])
        self.req(VIEWER,403,action="list",scope="review")
        self.req(VIEWER,404,action="open",purpose="thumbnail",id=ident)
        self.req(VIEWER,404,action="open",id=ident)
        self.req(DESIGNER,403,action="approve",id=ident)
        review = self.req(OWNER,action="list",scope="review")
        self.assertEqual(review["items"],[item])
        self.assertIs(review["canReview"],True)
        self.req(OWNER,action="open",id=ident)
        self.req(OWNER,action="approve",id=ident)
        self.req(OWNER,action="approve",id=ident)
        listing = self.req(VIEWER,action="list")
        self.assertIs(listing["canReview"],False)
        self.assertEqual(set(listing["items"][0]),{"id","title","category","displayLabel","allowReuse","status"})
        self.assertEqual(listing["items"][0]["status"],"approved")
        self.req(VIEWER,403,action="open",purpose="reuse",id=ident)
        self.req(VIEWER,404,action="withdraw",id=ident)
        view = self.req(VIEWER,action="open",id=ident)
        self.assertEqual(view["mime"],"image/webp")
        with Image.open(io.BytesIO(base64.b64decode(view["imageBase64"]))) as img:
            self.assertEqual(img.format,"WEBP")
            self.assertEqual(img.size,(60,40))
            self.assertEqual(len(img.getexif()),0)
        self.req(DESIGNER,action="withdraw",id=ident)
        self.req(VIEWER,404,action="open",id=ident)
        self.assertFalse(self.req(VIEWER,action="list")["items"])

    def test_legacy_reuse_denied_and_rejection(self):
        ident = self.req(DESIGNER,**self.submission(allowReuse=True))["item"]["id"]
        self.req(DESIGNER,403,action="open",purpose="reuse",id=ident)
        self.req(OWNER,action="approve",id=ident)
        with sqlite3.connect(self.db_path) as db:
            db.execute("UPDATE tg_card_gallery SET allow_reuse=1 WHERE id=?",(ident,))
        self.req(VIEWER,403,action="open",purpose="reuse",id=ident)
        self.assertIs(self.req(VIEWER,action="list")["items"][0]["allowReuse"],False)
        self.req(VIEWER,action="open",purpose="thumbnail",id=ident)
        second = self.req(DESIGNER,**self.submission())["item"]["id"]
        self.req(OWNER,action="reject",id=second)
        self.req(DESIGNER,404,action="open",id=second)
        self.req(OWNER,409,action="approve",id=second)

    def test_validation_and_pdf_first_page(self):
        self.req(DESIGNER,415,**self.submission(mime="image/svg+xml"))
        self.req(DESIGNER,422,**self.submission(mime="image/png"))
        self.req(DESIGNER,422,**self.submission(imageBase64="not base64"))
        self.req(DESIGNER,413,**self.submission(imageBase64="A"*(((gallery.MAX_INPUT+2)//3)*4+1)))
        ident = self.req(DESIGNER,**self.submission(mime="application/pdf",imageBase64=encoded_image("PDF")))["item"]["id"]
        view = self.req(DESIGNER,action="open",id=ident)
        with Image.open(io.BytesIO(base64.b64decode(view["imageBase64"]))) as img:
            r,g,b = img.getpixel((img.width//2,img.height//2))
            self.assertGreater(r,g+80)


if __name__ == "__main__":
    unittest.main()
