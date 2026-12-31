"""Check the real bot's prepared matching rules with an isolated fixture."""
import os, subprocess, sys
from pathlib import Path

def test_prepared_reply_rules(tmp_path):
    env=dict(os.environ, BOT_TOKEN="12345:testtoken", OWNER_ID="100",DB_PATH=str(tmp_path/"bot.sqlite"))
    script=r"""
import bot as b
from unittest.mock import patch
cid=-10098765
b.db.executemany("INSERT INTO auto_replies(chat_id,trigger_text,reply_text,enabled) VALUES(?,?,?,?)",[(cid,"صباحُ الخير", "صباح النور",1),(cid,"خير","مختصر",1),(cid,"بوت","أهلًا",1),(cid,"معطل","لا",0)])
b.db.commit()
with patch.object(b,"normalize_auto_reply",wraps=b.normalize_auto_reply) as normal:
    first=b.prepared_auto_reply_rules(cid)
    assert first[0]==("صباحُ الخير","صباح النور","صباح الخير") and set(first[1:])=={("خير","مختصر","خير"),("بوت","أهلًا","بوت")}
    assert normal.call_count==3
    for _ in range(100):assert b.prepared_auto_reply_rules(cid) is first
    assert normal.call_count==3
    assert b.is_direct_bot_call("يا بوت","",normalized="يا بوت")
    assert normal.call_count==3
b.db.execute("UPDATE auto_replies SET reply_text=? WHERE chat_id=? AND trigger_text=?",("تحديث",cid,"خير"));b.db.commit()
stamp=b._auto_reply_rules_cache[cid][0]
with patch.object(b.time,"monotonic",return_value=stamp+b._AUTO_REPLY_RULES_TTL+1):
    assert ("خير","تحديث","خير") in b.prepared_auto_reply_rules(cid)
assert b.prepared_auto_reply_rules(cid-1)==()
"""
    r=subprocess.run([sys.executable,"-c",script],env=env,cwd=Path(__file__).parent,capture_output=True,text=True,timeout=35)
    assert r.returncode==0,r.stdout+r.stderr
