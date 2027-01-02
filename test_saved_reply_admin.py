"""Private administration writes the same exact reply records used in groups."""
import asyncio
import sqlite3
from types import SimpleNamespace as N
from unittest.mock import AsyncMock
import group_reply_wizard as w
import saved_reply_admin as a


def db_fixture():
    db=sqlite3.connect(":memory:")
    db.executescript("""
        CREATE TABLE auto_replies(chat_id INTEGER,trigger_text TEXT,reply_text TEXT,enabled INTEGER,PRIMARY KEY(chat_id,trigger_text));
        CREATE TABLE external_group_control(chat_id INTEGER PRIMARY KEY,is_external INTEGER,enabled INTEGER,is_member INTEGER);
        INSERT INTO external_group_control VALUES(-1,0,1,1),(-2,0,1,1),(-3,1,1,1),(-4,0,0,1);
        CREATE TABLE deputy_owners(user_id INTEGER PRIMARY KEY);
        INSERT INTO deputy_owners VALUES(2),(3),(4);
        CREATE TABLE staff_capabilities(user_id INTEGER,capability TEXT,chat_id INTEGER,granted_by INTEGER);
        INSERT INTO staff_capabilities VALUES(2,'saved_replies',-1,1),(2,'saved_replies',-3,1),(3,'settings',0,1),(4,'saved_replies',0,8),(9,'settings',0,1);
        CREATE TABLE staff_capability_denials(user_id INTEGER,capability TEXT,chat_id INTEGER);
    """)
    w.install(db)
    return db


def test_permissions_internal_scope_and_existing_rules():
    db=db_fixture();rows=[(-1,"الأول"),(-2,"الثاني")]
    assert a.allowed_rows(db,1,1,rows)==rows
    assert a.allowed_rows(db,2,1,rows)==rows[:1]
    assert a.allowed_rows(db,3,1,rows)==rows
    assert not a.allowed_rows(db,4,1,rows) and not a.allowed_rows(db,9,1,rows)
    db.execute("INSERT INTO staff_capability_denials VALUES(3,'settings',-2)")
    assert a.allowed_rows(db,3,1,rows)==rows[:1]
    w.save_rule(db,-1,"تقويم","add","موجود")
    done,skipped,disabled=a.apply(db,[-1,-2],"add","تقويم","جديد")
    assert done==[(-2,"تقويم")] and skipped==1 and disabled==0
    assert db.execute("SELECT reply_text,exact_match FROM auto_replies WHERE chat_id=-1").fetchone()==("موجود",1)
    assert db.execute("SELECT reply_text,exact_match FROM auto_replies WHERE chat_id=-2").fetchone()==("جديد",1)
    assert not db.execute("SELECT 1 FROM auto_replies WHERE chat_id IN(-3,-4)").fetchone()
    w.set_saved_group(db,-2,False)
    assert a.apply(db,[-1,-2],"edit","تقويم","تعديل")[2]==1
    db.execute("INSERT INTO auto_replies VALUES(-1,'قديم','رد قديم',1,'',0)")
    db.commit()
    assert a.apply(db,[-1],"edit","قديم","لا")[0]==[]
    assert a.apply(db,[-1],"delete","قديم")[0]==[]
    assert a.apply(db,[-1],"delete","تقويم")[0]==[(-1,"تقويم")]
    assert db.execute("SELECT reply_text FROM auto_replies WHERE chat_id=-2").fetchone()==("تعديل",)
    db.close()


def test_private_admin_wizard_and_album():
    db=db_fixture();rows=[(-1,"الأول"),(-2,"الثاني")];changes=[]
    admin=a.Admin(db,1,lambda:rows,lambda *ev:changes.append(ev),AsyncMock())
    def mk(uid=1,text="",data=None,chat_type="private",**extra):
        user=N(id=uid,is_bot=False);chat=N(id=uid if chat_type=="private" else -1,type=chat_type)
        msg=N(text=text,caption=None,media_group_id=None,message_id=1,reply_text=AsyncMock())
        for k,v in extra.items():setattr(msg,k,v)
        q=N(data=data,edit_message_text=AsyncMock())
        return N(effective_chat=chat,effective_user=user,effective_message=msg,callback_query=q)
    async def click(ctx,action,uid=1,**kwargs):
        u=mk(uid,data=a.PREFIX+action,**kwargs);await admin.callback(u,ctx);return u
    async def inp(ctx,text="",uid=1,**kwargs):
        u=mk(uid,text,**kwargs);result=await admin.input(u,ctx);return u,result
    async def run():
        owner=N(user_data={});deputy=N(user_data={})
        await click(deputy,"open",2)
        await click(deputy,"scope:all",2)
        assert not deputy.user_data.get(a.KEY)
        await click(deputy,"scope:-3",2)
        assert not deputy.user_data.get(a.KEY)
        await click(deputy,"scope:-1",2,chat_type="group")
        assert not deputy.user_data.get(a.KEY)
        await click(deputy,"scope:-1",2)
        await click(deputy,"mode:add",2)
        await inp(deputy,"خاص",2)
        await inp(deputy,"نص",2)
        assert db.execute("SELECT reply_text,exact_match FROM auto_replies WHERE chat_id=-1 AND trigger_text='خاص'").fetchone()==("نص",1)
        assert not db.execute("SELECT 1 FROM auto_replies WHERE chat_id=-2").fetchone()
        await click(owner,"scope:all");await click(owner,"mode:add");await inp(owner,"كتاب")
        await inp(owner,photo=[N(file_id="pic")],caption="شرح")
        assert db.execute("SELECT COUNT(*) FROM auto_replies WHERE trigger_text='كتاب' AND exact_match=1").fetchone()==(2,)
        assert db.execute("SELECT COUNT(*) FROM auto_replies WHERE chat_id=-3").fetchone()==(0,)
        await click(owner,"scope:all");await click(owner,"mode:add");await inp(owner,"ألبوم")
        await inp(owner,photo=[N(file_id="p1")],caption="شرح",media_group_id="a",message_id=10)
        await inp(owner,photo=[N(file_id="p2")],media_group_id="a",message_id=11)
        await asyncio.sleep(1.5)
        payloads=db.execute("SELECT payload_json FROM auto_replies WHERE trigger_text='ألبوم'").fetchall()
        assert len(payloads)==2 and all('"kind":"album"' in x[0] for x in payloads)
        # Grant withdrawn between name and payload -> no partial write.
        await click(deputy,"scope:-1",2);await click(deputy,"mode:add",2);await inp(deputy,"ملغي",2)
        db.execute("DELETE FROM staff_capabilities WHERE user_id=2");db.commit()
        await inp(deputy,"ممنوع",2)
        assert not db.execute("SELECT 1 FROM auto_replies WHERE trigger_text='ملغي'").fetchone()
        assert not deputy.user_data.get(a.KEY)
        # Public reply from the exact same record is retrieved using the group sender.
        reply=N(reply_photo=AsyncMock())
        text,raw=db.execute("SELECT reply_text,payload_json FROM auto_replies WHERE chat_id=-2 AND trigger_text='كتاب'").fetchone()
        await w.deliver(reply,text,raw,{})
        reply.reply_photo.assert_awaited_once_with(photo="pic",caption="شرح")
    asyncio.run(run());db.close()


def test_real_bot_panel_owner_and_deputy(tmp_path):
    import os,sys,subprocess
    from pathlib import Path
    script=r"""
import bot as b
import saved_reply_admin as a
for cid,scope,active in [(-1,0,1),(-2,0,1),(-3,1,1),(-4,0,0)]:
    b.db.execute("INSERT INTO watched_groups VALUES(?,?,?)",(cid,"قروب",""))
    b.db.execute("INSERT INTO external_group_control(chat_id,title,is_external,enabled,is_member,created_at,updated_at) VALUES(?,?,?,?,1,'','')",(cid,"قروب",scope,active))
b.db.execute("INSERT INTO deputy_owners(user_id,added_by) VALUES(2,1)")
b.db.execute("INSERT INTO deputy_owners(user_id,added_by) VALUES(3,1)")
b.db.execute("INSERT INTO staff_capabilities VALUES(2,'saved_replies',0,1,'')")
b.db.commit()
assert {cid for cid,_ in b.owner_managed_group_rows()}=={-1,-2}
def buttons(uid):return [button.callback_data for row in b.panel_markup(uid).inline_keyboard for button in row]
assert "sra:open" in buttons(1)
assert "sra:open" in buttons(2)
assert "sra:open" not in buttons(3)
assert "sra:open" not in buttons(8)
assert {cid for cid,_ in a.allowed_rows(b.db,2,1,b.owner_managed_group_rows())}=={-1,-2}
b.db.execute("DELETE FROM staff_capabilities WHERE user_id=2");b.db.commit()
assert "sra:open" not in buttons(2)
"""
    env=dict(os.environ,BOT_TOKEN="12345:testtoken",OWNER_ID="1",DB_PATH=str(tmp_path/"bot.sqlite"))
    result=subprocess.run([sys.executable,"-c",script],env=env,cwd=Path(__file__).parent,text=True,capture_output=True,timeout=35)
    assert result.returncode==0,result.stdout+result.stderr


def test_save_via_actual_style_threadlocal_proxy_and_rollback():
    conn=db_fixture()
    class Proxy:
        def __getattr__(self,name):return getattr(conn,name)
    db=Proxy()
    done, skipped, disabled=a.apply(db,[-1,-2],"add","من الخاص","نفس الرد")
    assert done==[(-1,"من الخاص"),(-2,"من الخاص")]
    assert conn.execute("SELECT COUNT(*) FROM auto_replies WHERE trigger_text='من الخاص' AND exact_match=1").fetchone()==(2,)
    # A failing second write rolls back the complete batch.
    conn.execute("CREATE TRIGGER reject_target BEFORE INSERT ON auto_replies WHEN NEW.chat_id=-2 AND NEW.trigger_text='تراجع' BEGIN SELECT RAISE(ABORT,'fixture'); END;")
    conn.commit()
    import pytest
    with pytest.raises(sqlite3.IntegrityError):a.apply(db,[-1,-2],"add","تراجع","نص")
    assert not conn.execute("SELECT 1 FROM auto_replies WHERE trigger_text='تراجع'").fetchone()
    conn.close()
