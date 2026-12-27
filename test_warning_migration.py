"""Run the real warning migration and warning functions in an isolated legacy SQLite database."""
import ast
import sqlite3
import json
import html
import logging
import asyncio
import group_media_policy
from types import SimpleNamespace as NS
from pathlib import Path

tree=ast.parse(Path("bot.py").read_text())
db=sqlite3.connect(":memory:")
db.executescript("""
CREATE TABLE member_violations(chat_id INTEGER NOT NULL,user_id INTEGER NOT NULL,display_name TEXT DEFAULT '',
 username TEXT DEFAULT '',warning_count INTEGER NOT NULL DEFAULT 0,abuse_count INTEGER NOT NULL DEFAULT 0,
 last_reason TEXT DEFAULT '',reasons_json TEXT DEFAULT '[]',last_at TEXT NOT NULL,PRIMARY KEY(chat_id,user_id));
CREATE TABLE automatic_mutes(chat_id INTEGER,user_id INTEGER,muted_until TEXT,status TEXT);
CREATE TABLE watched_groups(chat_id INTEGER,title TEXT);
CREATE TABLE external_group_control(chat_id INTEGER,title TEXT,is_external INTEGER,is_member INTEGER,enabled INTEGER);
INSERT INTO watched_groups VALUES(-1001,'internal'),(-1002,'other internal');
INSERT INTO external_group_control VALUES(-1003,'external',1,1,1),(-1004,'disabled',1,1,0);
INSERT INTO member_violations VALUES(-1001,77,'عضو','',2,1,'قديم','[{"reason":"قديم","type":"abusive"}]','old');
""")
g={"db":db,"group_media_policy":group_media_policy,"_media_penalties_in_flight":set(),"json":json,"html":html,"now":lambda:"2026-12-25","log":logging.getLogger("warning-test"),
   "is_owner":lambda u:u==1,"is_delegated_owner":lambda u:False,"is_deputy_owner":lambda u:u==2,
   "is_general_manager":lambda u:False,"is_protection_manager":lambda u:False,
   "can_use_capability":lambda u,cap,cid:u==2 and cid==-1001,
   "group_role":lambda cid,u:"مشرف" if cid==-1001 and u==3 else None,
   "external_owner_can":lambda u,cid,cap:u in (4,5) and cid==-1003,
   "external_group_cap_enabled":lambda cid,cap:cid!=-1004,
   "InlineKeyboardButton":lambda *args,**kwargs:(args,kwargs),"InlineKeyboardMarkup":lambda rows:rows,
   "ChatType":NS(PRIVATE="private",GROUP="group",SUPERGROUP="supergroup"),
   "log_action":lambda *args:None}
# Execute the actual selected statements, not a rewritten migration.
mig=[]
for node in tree.body:
    if isinstance(node,ast.Assign) and any(isinstance(x,ast.Name) and x.id=="_violation_cols" for x in node.targets):mig.append(node)
    elif isinstance(node,ast.If) and any(isinstance(x,ast.Name) and x.id=="_violation_cols" for x in ast.walk(node.test)):mig.append(node)
assert len(mig)>=3
for _ in range(2):exec(compile(ast.Module(body=mig,type_ignores=[]),"migration","exec"),g);db.commit()
assert db.execute("SELECT warning_count,abuse_count,media_violation_count,last_reason FROM member_violations").fetchone()==(2,1,0,"قديم")
names={"record_member_violation","format_public_user","warning_group_access","warning_group_rows","can_manage_warning_records","register_warning_and_enforce","warn_cmd"}
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name in names],type_ignores=[]),"warning-functions","exec"),g)
access=g["warning_group_access"]
assert access(1,-1001) and access(2,-1001) and access(3,-1001)
assert not access(2,-1002) and not access(3,-1002) and not access(8,-1001)
assert access(4,-1003) and access(5,-1003) and not access(5,-1001) and not access(4,-1004)
assert [x[0] for x in g["warning_group_rows"](2)]==[-1001]
user=NS(id=77,full_name="عضو <test>",username="",is_bot=False)
class Bot:
    def __init__(self):self.sent=[];self.fail=False
    async def send_message(self,**kw):
        if self.fail:raise RuntimeError("simulated Telegram reject")
        self.sent.append(kw)
    async def get_chat(self,cid):return NS(id=cid,title="test")
    async def get_chat_member(self,cid,uid):return NS(user=user,status="member")
class Message:
    reply_to_message=None
    def __init__(self):self.replies=[]
    async def reply_text(self,text):self.replies.append(text)
async def admin(*args):return True
g["require_admin"]=admin
async def run():
    bot=Bot();ctx=NS(bot=bot,args=[])
    for actor,cid in [(1,-1001),(2,-1001),(3,-1001),(4,-1003),(5,-1003)]:
        m=Message()
        up=NS(effective_message=m,effective_chat=NS(id=actor,type="private"),effective_user=NS(id=actor))
        ctx.args=[str(cid),"77","سبب"]
        await g["warn_cmd"](up,ctx)
        assert m.replies[-1].startswith("✅") and bot.sent[-1]["chat_id"]==cid
        assert "&lt;test&gt;" in bot.sent[-1]["text"]
    assert db.execute("SELECT warning_count,abuse_count,media_violation_count FROM member_violations WHERE chat_id=-1001").fetchone()==(5,1,0)
    # Group command, plus actual Telegram delivery failure does not claim posted.
    ctx.args=["77","سبب"]
    m=Message();up=NS(effective_message=m,effective_chat=NS(id=-1003,type="supergroup"),effective_user=NS(id=4))
    await g["warn_cmd"](up,ctx);assert m.replies[-1].startswith("✅")
    bot.fail=True;await g["warn_cmd"](up,ctx);assert "سُجل" in m.replies[-1] and "تعذر إرسال" in m.replies[-1]
    before=db.execute("SELECT SUM(warning_count) FROM member_violations").fetchone()
    up.effective_user.id=8
    await g["warn_cmd"](up,ctx);assert m.replies[-1].startswith("⛔")
    assert db.execute("SELECT SUM(warning_count) FROM member_violations").fetchone()==before
    assert db.execute("SELECT warning_count FROM member_violations WHERE chat_id=-1003").fetchone()[0]==4
    print("PASS legacy SQLite migration preserves old warnings; owner/scoped deputy/staff internal and external warning isolation, card delivery and explicit send-failure handling")
asyncio.run(run())
