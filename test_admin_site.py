"""Regression tests for the owner-only browser dashboard."""
from contextlib import closing
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import sqlite3
import threading
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch

import admin_site as site

SCHEMA = """
CREATE TABLE watched_groups(chat_id INTEGER PRIMARY KEY,title TEXT);
CREATE TABLE external_group_control(chat_id INTEGER PRIMARY KEY,is_external INTEGER,enabled INTEGER,is_member INTEGER,bot_status TEXT,last_checked_at TEXT);
CREATE TABLE group_link_directory(chat_id INTEGER PRIMARY KEY,member_count INTEGER,last_updated_at TEXT);
CREATE TABLE bot_ratings(user_id INTEGER,score INTEGER);
CREATE TABLE bot_unique_users(uid INTEGER);
CREATE TABLE tg_arcade_unique_players(user_id INTEGER);
CREATE TABLE join_request_events(chat_id INTEGER,user_id INTEGER,display_name TEXT,username TEXT,status TEXT,requested_at TEXT);
CREATE TABLE member_violations(chat_id INTEGER,user_id INTEGER,display_name TEXT,warning_count INTEGER,last_reason TEXT,last_at TEXT);
CREATE TABLE member_activity(chat_id INTEGER,user_id INTEGER,display_name TEXT,username TEXT,message_count INTEGER,stars INTEGER);
CREATE TABLE group_roles(chat_id INTEGER,user_id INTEGER,role TEXT);
CREATE TABLE internal_group_capabilities(chat_id INTEGER,capability TEXT,enabled INTEGER);
CREATE TABLE staff_capabilities(user_id INTEGER,capability TEXT,chat_id INTEGER);
CREATE TABLE staff_capability_denials(user_id INTEGER,capability TEXT,chat_id INTEGER);
CREATE TABLE deputy_owners(user_id INTEGER,display_name TEXT);
CREATE TABLE delegated_owners(user_id INTEGER,display_name TEXT);
CREATE TABLE managers(user_id INTEGER);
CREATE TABLE protection_managers(user_id INTEGER);
CREATE TABLE automatic_mutes(chat_id INTEGER,user_id INTEGER,reason TEXT,muted_until TEXT,status TEXT);
CREATE TABLE tg_arcade_game_users(chat_id INTEGER,game TEXT,user_id INTEGER);
CREATE TABLE system_audit_runs(id INTEGER,completed_at TEXT,status TEXT);
INSERT INTO watched_groups VALUES(-1,'Internal'),(-2,'EXTERNAL SECRET'),(-3,'Disabled');
INSERT INTO external_group_control VALUES(-1,0,1,1,'administrator','2027-01-01'),(-2,1,1,1,'administrator','2027-01-01'),(-3,0,0,1,'administrator','2027-01-01');
INSERT INTO group_link_directory VALUES(-1,80,'2027-01-01'),(-2,500,'2027-01-01');
INSERT INTO bot_unique_users VALUES(10),(20);
INSERT INTO bot_ratings VALUES(10,5),(20,3);
INSERT INTO tg_arcade_unique_players VALUES(10);
INSERT INTO tg_arcade_game_users VALUES(-1,'ludo',10),(-2,'ludo',10),(-1,'hockey',10);
INSERT INTO join_request_events VALUES(-1,10,'Internal name','internal','pending','2027-01-01'),(-2,99,'EXTERNAL SECRET','external','pending','2027-01-01');
INSERT INTO member_violations VALUES(-1,10,'Internal name',1,'link','2027-01-01'),(-2,99,'EXTERNAL SECRET',1,'SECRET','2027-01-01');
INSERT INTO member_activity VALUES(-1,10,'Internal name','internal',8,2),(-2,99,'EXTERNAL SECRET','external',100,2);
INSERT INTO group_roles VALUES(-1,10,'مشرف'),(-2,99,'PRIVATE ROLE');
INSERT INTO internal_group_capabilities VALUES(-1,'games',1),(-2,'SECRET',1);
INSERT INTO staff_capabilities VALUES(10,'games',-1),(99,'SECRET',-2),(11,'settings',0);
INSERT INTO staff_capability_denials VALUES(10,'games',-1),(99,'SECRET',-2);
INSERT INTO automatic_mutes VALUES(-1,10,'link','2027-01-03','active'),(-2,99,'SECRET','2027-01-03','active');
INSERT INTO system_audit_runs VALUES(1,'2027-01-01','ok');
"""
class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.path=str(Path(self.tmp.name)/"fixture.db")
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript(SCHEMA)
            for table in site.RATING_TABLES:
                db.execute(f"CREATE TABLE {table}(category INTEGER,user_id INTEGER,score INTEGER)")
            db.execute(f"INSERT INTO {site.RATING_TABLES[0]} VALUES(0,10,5)")
            db.commit()
    def tearDown(self): self.tmp.cleanup()
    def test_read_only_and_scope(self):
        before=Path(self.path).read_bytes()
        for section in ("overview","staff","joins","protection","ratings","games","health"):
            data=site.snapshot(self.path,True,section)
            self.assertNotIn("SECRET",json.dumps(data))
        d=site.snapshot(self.path,True,"overview")
        self.assertEqual((d["internal"],d["external"],d["pending"],d["warnings"]),(1,1,1,1))
        self.assertEqual(d["groups"][0]["members"],80)
        for cid in (-2,-3,-200):
            with self.assertRaises(PermissionError): site.snapshot(self.path,True,"group",cid)
        self.assertEqual(site.snapshot(self.path,True,"group",-1)["members"][0]["display_name"],"Internal name")
        self.assertEqual(site.snapshot(self.path,True,"games")["games"],[{"game":"ludo","count":1}])
        self.assertEqual(Path(self.path).read_bytes(),before)
    def test_auth_expiration_replay_revocation(self):
        t=[100]
        a=site.Access(lambda:t[0])
        self.assertIsNone(a.issue(2,1)); self.assertIsNone(a.issue(0,0))
        c=a.issue(1,1); self.assertEqual(len(c),32)
        self.assertIsNone(a.exchange(c,2)); self.assertIsNone(a.exchange("z"*32,1))
        s=a.exchange(c,1); self.assertTrue(a.valid(s,1)); self.assertFalse(a.valid(s,2))
        self.assertIsNone(a.exchange(c,1)); a.revoke(s); self.assertFalse(a.valid(s,1))
        t[0]+=4;c=a.issue(1,1);t[0]+=301;self.assertIsNone(a.exchange(c,1))
        c=a.issue(1,1);s=a.exchange(c,1);t[0]+=1801;self.assertFalse(a.valid(s,1))
    def test_http_auth_origin_no_cache_and_logout(self):
        path=self.path
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args): pass
            def do_GET(self):
                if not site.handle_get(self,self.path): self.send_error(404)
            def do_POST(self):
                if not site.handle_post(self,self.path,path,1,True): self.send_error(404)
        with patch.object(site,"access",site.Access()), ThreadingHTTPServer(("127.0.0.1",0),Handler) as server:
            th=threading.Thread(target=server.serve_forever,daemon=True);th.start()
            def req(method,path,data=None,cookie=None,origin=site.BASE):
                h={"Origin":origin,"Content-Type":"application/json"}
                if cookie:h["Cookie"]=cookie
                with closing(HTTPConnection("127.0.0.1",server.server_port,timeout=4)) as conn:
                    conn.request(method,path,json.dumps(data) if data is not None else None,h)
                    r=conn.getresponse();return r.status,dict(r.getheaders()),r.read()
            try:
                status, headers, body=req("GET","/admin/")
                self.assertEqual(status,200);self.assertIn("frame-ancestors 'none'",headers["Content-Security-Policy"])
                self.assertNotIn(b"Internal name",body)
                self.assertEqual(req("POST","/admin/data",{"section":"overview"})[0],401)
                code=site.access.issue(1,1)
                self.assertEqual(req("POST","/admin/login",{"code":code},origin="https://attacker.com")[0],403)
                status,headers,_=req("POST","/admin/login",{"code":code})
                self.assertEqual(status,200)
                cookie=headers["Set-Cookie"].split(";")[0]
                for flag in ("Secure","HttpOnly","SameSite=Strict","Path=/admin/"):self.assertIn(flag,headers["Set-Cookie"])
                self.assertEqual(req("POST","/admin/login",{"code":code})[0],401)
                status,headers,body=req("POST","/admin/data",{"section":"overview"},cookie)
                self.assertEqual(status,200);self.assertEqual(headers["Cache-Control"],"no-store")
                self.assertEqual(json.loads(body)["groups"][0]["title"],"Internal")
                self.assertEqual(req("POST","/admin/data",{"section":"group","chat":"-2"},cookie)[0],403)
                self.assertEqual(req("POST","/admin/data",{"section":"overview"},cookie,origin="https://attacker.com")[0],403)
                self.assertEqual(req("POST","/admin/logout",{},cookie)[0],200)
                self.assertEqual(req("POST","/admin/data",{"section":"overview"},cookie)[0],401)
            finally:server.shutdown();th.join()
if __name__=="__main__":unittest.main()
