"""Exercise actual Telegram Update parsing, filters, handler and outbound API arguments."""
import os, subprocess, sys
from pathlib import Path


def test_real_telegram_update_ingress_and_anonymous_admin(tmp_path):
    env=dict(os.environ,BOT_TOKEN="12345:testtoken",OWNER_ID="100",DB_PATH=str(tmp_path/"db.sqlite"))
    for key in ("ALL_PROXY","all_proxy","HTTP_PROXY","http_proxy","HTTPS_PROXY","https_proxy"):
        env.pop(key,None)
    script=r"""
import asyncio
from telegram import Update
from telegram.ext import ExtBot, MessageHandler, filters
from unittest.mock import patch
from types import SimpleNamespace
import bot as b
import group_reply_wizard as w
cid=-10098765
b.db.execute("INSERT INTO external_group_control(chat_id,title,is_external,enabled,is_member,created_at,updated_at) VALUES(?, 'تجربه',0,1,1,'','')",(cid,))
b.db.execute("INSERT OR REPLACE INTO owner_global_feature_controls(scope,feature,enabled) VALUES('internal','auto_replies',0)")
w.save_rule(b.db,cid,"تقويم جامعي","add","المحتوى المحفوظ")
handler=MessageHandler(filters.ChatType.GROUPS & filters.UpdateType.MESSAGE & ~filters.COMMAND,b.group_reply_input)
tg=ExtBot("12345:testtoken")
out=[]
async def send(self,*args,**kwargs):out.append(kwargs);return SimpleNamespace(message_id=723)
async def call(i,text,sender=None,bot_sender=False,group=cid):
    data={"update_id":i,"message":{"message_id":i,"date":1720000000,"chat":{"id":group,"type":"supergroup","title":"تجربه"},"from":{"id":1087968824 if bot_sender else 101,"is_bot":bot_sender,"first_name":"عضو"},"text":text}}
    if sender is not None:data["message"]["sender_chat"]={"id":sender,"type":"supergroup" if sender==group else "channel","title":"تجربه"}
    update=Update.de_json(data,tg)
    assert handler.check_update(update)
    ctx=SimpleNamespace(bot=tg)
    await handler.callback(update,ctx)
async def scenario():
    await call(1,"تقويم جامعي")
    assert len(out)==1 and out[-1]["chat_id"]==cid and out[-1]["text"]=="المحتوى المحفوظ"
    await call(2,"تقويم جامعي",cid,True)
    assert len(out)==2 and out[-1]["text"]=="المحتوى المحفوظ"
    await call(3,"تقويم جامعي",-100123,True)
    await call(4,"تقويم جامعي",None,True)
    await call(5,"تقويم جامعي جديد")
    await call(6,"تقويم جامعي",None,False,cid-1)
    assert len(out)==2
    w.set_saved_group(b.db,cid,False)
    b._auto_reply_last.clear()
    await call(7,"تقويم جامعي")
    assert len(out)==2
    w.set_saved_group(b.db,cid,True)
    await call(8,"تقويم\u200f جامعي")
    assert len(out)==3
with patch.object(ExtBot,"send_message",send):
    asyncio.run(scenario())
"""
    r=subprocess.run([sys.executable,"-c",script],env=env,cwd=Path(__file__).parent,capture_output=True,text=True,timeout=35)
    assert r.returncode==0,r.stdout+r.stderr
