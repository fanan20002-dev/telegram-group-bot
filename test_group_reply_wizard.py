import asyncio
import ast
import json
import sqlite3
from pathlib import Path
from types import SimpleNamespace as N
from unittest.mock import patch
import group_reply_wizard as w

def database():
    db=sqlite3.connect(":memory:")
    db.execute("CREATE TABLE auto_replies(chat_id INTEGER,trigger_text TEXT,reply_text TEXT,enabled INTEGER DEFAULT 1,PRIMARY KEY(chat_id,trigger_text))")
    db.execute("INSERT INTO auto_replies VALUES(-1,'قديم','نص قديم',1)")
    db.executescript("""CREATE TABLE auto_reply_settings(chat_id INTEGER PRIMARY KEY,enabled INTEGER);
        INSERT INTO auto_reply_settings VALUES(-1,1),(-2,1);
        CREATE TABLE external_group_control(chat_id INTEGER PRIMARY KEY,is_external INTEGER,enabled INTEGER,is_member INTEGER,title TEXT);
        INSERT INTO external_group_control VALUES(-1,0,1,1,'تجربه'),(-2,1,1,1,'خارجي');
        CREATE TABLE watched_groups(chat_id INTEGER PRIMARY KEY,title TEXT);
        INSERT INTO watched_groups VALUES(-1,'تجربه');
        CREATE TABLE owner_global_feature_controls(scope TEXT,feature TEXT,enabled INTEGER);
        INSERT INTO owner_global_feature_controls VALUES('internal','auto_replies',1),('external','auto_replies',1);""")
    db.commit();w.install(db);w.install(db);return db

class Msg:
    counter=0
    def __init__(self,text="",**extra):
        self.text=text;self.caption=extra.pop("caption",None);self.from_user=N(id=111,is_bot=False,full_name="طالب",username="user")
        self.sender_chat=None;self.media_group_id=extra.pop("media_group_id",None)
        Msg.counter+=1;self.message_id=Msg.counter;self.out=[]
        self.__dict__.update(extra)
    async def reply_text(self,text,**kw):self.out.append(("text",text,kw))
    def __getattr__(self,key):
        if key.startswith("reply_"):
            async def reply(**kw):self.out.append((key,kw))
            return reply
        raise AttributeError(key)

async def scenario():
    db=database();wiz=w.Wizard();changes=[];allowed={(-1,11),(-2,22)};content_ok=True
    async def auth(_bot,uid,cid):return (cid,uid) in allowed
    async def content(*_):return content_ok
    async def send(text="",uid=11,cid=-1,kind="group",**kw):
        m=Msg(text,**kw);m.from_user=N(id=uid,is_bot=False,full_name="طالب",username="user")
        u=N(message=m,effective_chat=N(id=cid,type=kind),effective_user=m.from_user)
        result=await wiz.handle(u,N(bot=N()),db,auth,content,lambda *v:changes.append(v),lambda _c:None)
        return m,result
    m,result=await send("اضف رد",uid=99);assert result and "مخوّلين" in m.out[0][1]
    assert not wiz.pending
    m,result=await send("أضف رد",kind="private");assert not result
    assert (await send("أضف رد"))[1]
    assert not (await send("كتاب",uid=99))[1]
    assert not (await send("كتاب",cid=-2))[1]
    await send("كِتاب")
    m,result=await send(photo=[N(file_id="photo_small"),N(file_id="photo_big")],caption="مرحبًا #الاسم")
    assert result and "تمت الإضافة" in m.out[0][1] and "«" not in m.out[0][1]
    row=db.execute("SELECT trigger_text,reply_text,payload_json,exact_match FROM auto_replies WHERE chat_id=-1 AND exact_match=1").fetchone()
    assert row[0]=="كِتاب" and row[3]==1
    data=json.loads(row[2]);assert data["items"][0]["file_id"]=="photo_big"
    reply=Msg("كتاب")
    await w.deliver(reply,row[1],row[2],{"#الاسم":"خالد"})
    assert reply.out==[("reply_photo",{"photo":"photo_big","caption":"مرحبًا خالد"})]
    assert db.execute("SELECT COUNT(*) FROM auto_replies WHERE chat_id=-2").fetchone()[0]==0
    assert not (await send("كتاب",uid=99))[1]  # no wizard handling; normal dispatcher delivers
    assert w.normalize("كِتاب")==w.normalize("كتاب") and w.normalize("كتاب جديد")!=w.normalize("كتاب")
    await send("اضف رد");m,_=await send("كتاب");assert "محفوظ" in m.out[0][1]
    await send("تعديل رد");await send("كتاب")
    m,_=await send("مرحباً #الايدي")
    text,raw,exact=db.execute("SELECT reply_text,payload_json,exact_match FROM auto_replies WHERE chat_id=-1 AND trigger_text='كِتاب'").fetchone()
    assert raw=="" and exact==1
    reply=Msg("كتاب");await w.deliver(reply,text,raw,{"#الايدي":"غير متاح في القروب"})
    assert "غير متاح" in reply.out[0][1]
    # A second group can independently save the exact same keyword.
    await send("اضف رد",uid=22,cid=-2);await send("كتاب",uid=22,cid=-2);await send("رد آخر",uid=22,cid=-2)
    assert db.execute("SELECT reply_text FROM auto_replies WHERE chat_id=-2").fetchone()[0]=="رد آخر"
    # Role revoked after step one: no persisted row.
    await send("اضف رد");await send("مقطع");allowed.remove((-1,11))
    await send(video=N(file_id="vid"),caption="شرح")
    assert not db.execute("SELECT 1 FROM auto_replies WHERE trigger_text='مقطع'").fetchone();allowed.add((-1,11))
    await send("اضف رد");await send("ألبوم")
    await send(photo=[N(file_id="p1")],caption="شرح",media_group_id="album")
    last,_=await send(photo=[N(file_id="p2")],media_group_id="album")
    await asyncio.sleep(1.5)
    raw=db.execute("SELECT payload_json FROM auto_replies WHERE trigger_text='ألبوم'").fetchone()[0]
    assert json.loads(raw)["kind"]=="album"
    reply=Msg("ألبوم");await w.deliver(reply,"",raw,{})
    assert [m.media for m in reply.out[0][1]["media"]]==["p1","p2"]
    assert "تمت الإضافة" in last.out[0][1]
    # Media payloads of each supported kind are sent with Telegram file IDs, not downloaded.
    for kind in ("video","animation","voice","audio","document","sticker","video_note"):
        item={"kind":kind,"file_id":"fixture","caption":"شرح"}
        key=kind
        w.save_rule(db,-1,key,"add",items=[item])
        r=db.execute("SELECT payload_json FROM auto_replies WHERE chat_id=-1 AND trigger_text=?",(key,)).fetchone()[0]
        reply=Msg(key);await w.deliver(reply,"",r,{})
        assert reply.out[0][0]=="reply_"+kind and reply.out[0][1][kind]=="fixture"
    await send("حذف رد");await send("كتاب")
    assert not db.execute("SELECT 1 FROM auto_replies WHERE chat_id=-1 AND trigger_text='كِتاب'").fetchone()
    assert db.execute("SELECT 1 FROM auto_replies WHERE chat_id=-2 AND trigger_text='كتاب'").fetchone()
    await send("اضف رد");await send("إلغاء رد");assert not wiz.pending
    assert db.execute("SELECT reply_text,exact_match,payload_json FROM auto_replies WHERE trigger_text='قديم'").fetchone()==("نص قديم",0,"")
    db.close()

def test_wizard_scope_album_media_and_revocation():asyncio.run(scenario())

def test_authorization_checks_current_local_membership():
    tree=ast.parse(Path("bot.py").read_text())
    f=next(x for x in tree.body if isinstance(x,ast.AsyncFunctionDef) and x.name=="can_manage_group_reply_content")
    db=sqlite3.connect(":memory:");db.executescript("CREATE TABLE external_group_control(chat_id INTEGER,is_external INTEGER,enabled INTEGER,is_member INTEGER); INSERT INTO external_group_control VALUES(-1,0,1,1),(-2,1,1,1),(-3,1,0,1);")
    roles={(-1,11):"مشرف",(-2,22):"مدير"};grants={(33,"settings",-1)};ext={(44,-2,"settings")};statuses={11:"member",22:"member",33:"member",44:"member",55:"administrator",66:"left",77:"member",99:"member"}
    class Bot:
        async def get_chat_member(self,chat_id,user_id):return N(status=statuses[user_id])
    ns={"db":db,"GROUP_ROLE_PERMISSIONS":{"مشرف":{},"مدير":{}},"group_role":lambda c,u:roles.get((c,u),""),
        "is_owner":lambda u:u==99,"is_deputy_owner":lambda u:u==77,"is_general_manager":lambda u:False,"is_protection_manager":lambda u:False,
        "can_use_capability":lambda u,p,c:(u,p,c) in grants,"external_owner_can":lambda u,c,p:(u,c,p) in ext}
    exec(compile(ast.Module(body=[f],type_ignores=[]),"auth","exec"),ns)
    for u,c,want in [(11,-1,True),(11,-2,False),(22,-2,True),(33,-1,True),(33,-2,False),(44,-2,True),(55,-2,True),(55,-3,False),(66,-1,False),(77,-1,False),(99,-1,True),(99,-2,False)]:
        assert asyncio.run(ns["can_manage_group_reply_content"](Bot(),u,c)) is want,(u,c)
    db.close()


def test_exact_new_rules_and_legacy_matching():
    assert w.matches("كتاب",w.normalize("كِتاب"),True)
    assert not w.matches("كتاب",w.normalize("هذا كتاب جديد"),True)
    assert w.matches("كتاب",w.normalize("هذا كتاب جديد"),False)
    assert not w.matches("بوت","يا بوت",False,False)
    assert w.matches("بوت","يا بوت",False,True)


def test_saved_scope_independent_and_confirmation():
    from datetime import datetime,timezone
    db=database();w.save_rule(db,-1,"تقويم جامعي","add","محتوى")
    db.execute("UPDATE auto_reply_settings SET enabled=0")
    db.execute("UPDATE owner_global_feature_controls SET enabled=0 WHERE scope='internal'");db.commit()
    now=datetime(2027,1,2,9,30,tzinfo=timezone.utc)
    assert w.saved_enabled(db,-1)
    assert "اكتب تقويم جامعي لتجربة الرد" in w.confirmation(db,-1,"تقويم جامعي","add")
    result=w.diagnose_test_reply_once(db,now)
    assert "legacy_global=False" in result and "saved_enabled=True" in result
    assert db.execute("SELECT enabled FROM auto_reply_settings WHERE chat_id=-1").fetchone()[0]==0
    w.set_saved_scope(db,"internal",False);assert not w.saved_enabled(db,-1) and w.saved_enabled(db,-2)
    assert "متوقفة على مستوى" in w.confirmation(db,-1,"تقويم جامعي","add")
    w.set_saved_scope(db,"internal",True);w.set_saved_group(db,-1,False)
    assert not w.saved_enabled(db,-1) and w.saved_enabled(db,-2)
    assert "متوقفة في هذا القروب" in w.confirmation(db,-1,"تقويم جامعي","add")
    w.install(db);assert not w.saved_enabled(db,-1)
    w.set_saved_group(db,-1,True);assert w.saved_enabled(db,-1)
    db.close()


def test_fast_reply_before_heavy_pipeline_and_per_user_cooldown():
    tree=ast.parse(Path("bot.py").read_text())
    f=next(x for x in tree.body if isinstance(x,ast.AsyncFunctionDef) and x.name=="fast_exact_group_reply")
    db=database();w.save_rule(db,-1,"تقويم جامعي","add","محتوى")
    calls=[]
    async def deliver(msg,reply,raw,values):calls.append((msg.from_user.id,reply))
    def rules(cid):
        return [("تقويم جامعي","محتوى","تقويم جامعي")] if cid==-1 else []
    ns={"db":db,"ChatType":N(GROUP="group",SUPERGROUP="supergroup"),"time":__import__("time"),"message_has_link":lambda m:False,"detect_abusive_language":lambda s:False,
        "group_media_policy":N(innovation_group=lambda *_:False),"normalize_auto_reply":w.normalize,
        "prepared_auto_reply_rules":rules,"_auto_reply_rules_cache":{-1:(0,None,{"تقويم جامعي":("",True)})},
        "group_reply_wizard":N(matches=w.matches,deliver=deliver,saved_enabled=w.saved_enabled),"owner_global_control_enabled":lambda *_:True,
        "_auto_reply_last":{},"dynamic_reply_values":lambda *_:{},
        "log":N(warning=lambda *_:None,info=lambda *_:None)}
    exec(compile(ast.Module(body=[f],type_ignores=[]),"fast","exec"),ns)
    async def invoke(uid,text,update_id,cid=-1):
        msg=Msg(text);msg.from_user=N(id=uid,is_bot=False);ctx=N()
        await ns["fast_exact_group_reply"](N(message=msg,effective_chat=N(id=cid,type="group"),effective_user=msg.from_user,update_id=update_id),ctx)
        return ctx
    c=asyncio.run(invoke(1,"تقويم جامعي",101))
    assert c._durr_exact_reply_update_id==101 and calls==[(1,"محتوى")]
    c=asyncio.run(invoke(2,"تقويم جامعي",102))
    assert c._durr_exact_reply_update_id==102 and calls[-1]==(2,"محتوى")
    asyncio.run(invoke(2,"تقويم جامعي",103));assert len(calls)==2
    asyncio.run(invoke(3,"هذا تقويم جامعي",104));assert len(calls)==2
    asyncio.run(invoke(3,"تقويم جامعي",105,-2));assert len(calls)==2
    db.execute("UPDATE auto_reply_settings SET enabled=0 WHERE chat_id=-1")
    db.execute("UPDATE owner_global_feature_controls SET enabled=0 WHERE scope='internal'");db.commit()
    asyncio.run(invoke(4,"تقويم جامعي",106));assert len(calls)==3
    w.set_saved_scope(db,"internal",False)
    asyncio.run(invoke(5,"تقويم جامعي",107));assert len(calls)==3
    db.close()


def test_diagnostic_disambiguates_by_known_rule_and_never_enables_external():
    from datetime import datetime,timezone
    now=datetime(2027,1,2,9,35,tzinfo=timezone.utc)
    db=database()
    db.execute("UPDATE external_group_control SET title='تجربه' WHERE chat_id=-2")
    w.save_rule(db,-2,"تقويم جامعي","add","محتوى")
    db.execute("UPDATE auto_reply_settings SET enabled=0 WHERE chat_id=-2");db.commit()
    result=w.diagnose_test_reply_once(db,now)
    assert "scope=external" in result and "legacy_local=False" in result and "saved_enabled=True" in result
    assert db.execute("SELECT enabled FROM auto_reply_settings WHERE chat_id=-2").fetchone()[0]==0
    db.close()
