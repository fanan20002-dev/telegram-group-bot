import hashlib
import hmac
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlencode
import unittest
from unittest.mock import patch

import backup_security


class BackupTests(unittest.TestCase):
    def test_encrypted_backup_round_trip_and_safe_local_retention(self):
        with tempfile.TemporaryDirectory() as dirname:
            root = Path(dirname)
            db = root / "dummy.db"
            with sqlite3.connect(db) as conn:
                conn.execute("CREATE TABLE sample(text TEXT)")
                conn.execute("INSERT INTO sample VALUES('synthetic backup data')")
            key, cert, restored = (root / name for name in ("key.pem", "cert.pem", "restored.db"))
            subprocess.run(
                ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                 "-subj", "/CN=Local Test Only", "-keyout", key, "-out", cert],
                check=True, capture_output=True,
            )
            work = root / "out"
            work.mkdir()
            encrypted = backup_security.encrypt_snapshot(db, cert.read_text(), work)
            self.assertFalse(encrypted.read_bytes().startswith(b"SQLite format 3"))
            self.assertFalse(list(work.rglob("*.db")))
            subprocess.run(
                ["openssl", "cms", "-decrypt", "-binary", "-inform", "DER", "-in", encrypted,
                 "-recip", cert, "-inkey", key, "-out", restored],
                check=True, capture_output=True,
            )
            with sqlite3.connect(restored) as conn:
                self.assertEqual(conn.execute("SELECT text FROM sample").fetchone()[0], "synthetic backup data")
                self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            for _ in range(4):
                backup_security.keep_local_snapshot(db)
            backups = list((root / ".bot_backups").glob("*.db"))
            self.assertEqual(len(backups), 3)
            self.assertTrue(all(p.stat().st_mode & 0o077 == 0 for p in backups))


class StaffHTTPTests(unittest.TestCase):
    def test_scopes_sessions_and_owner_grant(self):
        # Isolated subprocess so other tests never inherit bot globals or a test DB.
        if os.getenv("MADAR_STAFF_TEST_SUBPROCESS") != "1":
            with tempfile.TemporaryDirectory() as tmp:
                env = dict(os.environ, DB_PATH=str(Path(tmp) / "staff-test.db"),
                           BOT_TOKEN="local-only-synthetic-token", OWNER_ID="101",
                           MADAR_STAFF_TEST_SUBPROCESS="1")
                result = subprocess.run(
                    [sys.executable, "-m", "unittest", __name__ + ".StaffHTTPTests"],
                    env=env, capture_output=True, text=True, timeout=30,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                return

        import bot
        db = bot.db
        db.executemany("INSERT INTO watched_groups(chat_id,title) VALUES(?,?)", [
            (-201,"Allowed"),(-202,"Denied"),(-203,"External"),(-204,"Inactive")])
        db.executemany(
            "INSERT INTO external_group_control(chat_id,is_external,enabled,is_member,created_at,updated_at) VALUES(?,?,?,?,'test','test')",
            [(-201,0,1,1),(-202,0,1,1),(-203,1,1,1),(-204,0,0,1)],
        )
        db.executemany("INSERT INTO staff_capabilities VALUES(?,?,?,?,?)", [
            (102,"games",0,101,"test"), (102,"games",-202,101,"test"),
            (102,"games",-203,101,"test"), (103,"manage_staff",0,101,"test"),
        ])
        db.execute("INSERT INTO staff_capability_denials VALUES(?,?,?,?,?)", (102,"games",-202,101,"test"))
        db.commit()
        server = ThreadingHTTPServer(("127.0.0.1", 0), bot.HealthHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        def req(uid=None, *, age=0, path="panel", data=None):
            headers = {"Content-Type":"application/json"}
            if uid:
                pairs = {"auth_date": str(int(time.time())-age), "user": json.dumps({"id": uid})}
                signed = "\n".join(f"{k}={v}" for k,v in sorted(pairs.items()))
                secret = hmac.new(b"WebAppData", bot.TOKEN.encode(), hashlib.sha256).digest()
                pairs["hash"] = hmac.new(secret, signed.encode(), hashlib.sha256).hexdigest()
                headers["X-Telegram-Init-Data"] = urlencode(pairs)
            conn = HTTPConnection("127.0.0.1", server.server_port, timeout=4)
            try:
                conn.request("POST","/api/staff/"+path,json.dumps(data or {}),headers)
                response = conn.getresponse()
                return response.status, json.loads(response.read())
            finally:
                conn.close()

        with patch.object(bot,"is_delegated_owner", side_effect=lambda uid: uid in {101,102}), patch.object(
            bot,"is_general_manager", side_effect=lambda uid: uid in {101,102,103}):
            self.assertEqual(req()[0],401)
            self.assertEqual(req(101, age=1801)[0],401)
            self.assertEqual(req(101, age=1790)[0],200)
            self.assertEqual(req(104)[0],403)
            status, payload = req(102)
            self.assertEqual(status,200)
            self.assertEqual([g["id"] for g in payload["groups"]],[-201])
            self.assertEqual([g["chat_id"] for g in payload["my_capabilities"]],[0])
            self.assertEqual(req(103)[1]["groups"],[])
            self.assertEqual(len(req(101)[1]["groups"]),4)
            self.assertEqual(req(102,path="target")[0],403)
            grant = {"target_uid":103,"chat_id":-201,"capability":"games","enabled":True}
            self.assertEqual(req(101,path="grant",data=grant)[0],200)
            self.assertEqual([g["id"] for g in req(103)[1]["groups"]],[-201])
            self.assertEqual(req(101,path="grant",data={**grant,"enabled":"false"})[0],400)
            self.assertEqual(req(101,path="grant",data={**grant,"enabled":False})[0],200)
            self.assertEqual(req(103)[1]["groups"],[])
