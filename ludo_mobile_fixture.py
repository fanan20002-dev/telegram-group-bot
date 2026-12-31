"""Local test only: real signed MiniApp endpoints with isolated fake chat members."""
import asyncio, json, sqlite3, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
from urllib.parse import urlsplit
import arcade_live as live
import arcade_lobby as lounge
import arcade_usage as usage
import arena_ludo as ludo
import arena_voice as voice
import arena_ludo_rules as rules
import student_web as web
from test_student_web import TOKEN,init_data
loop=asyncio.new_event_loop()
threading.Thread(target=loop.run_forever,daemon=True).start()
users={i:NS(id=i,is_bot=False,full_name="لاعب "+str(i)) for i in range(1,12)}
bot=NS(username="fixture_bot",get_chat_member=AsyncMock(side_effect=lambda chat_id,user_id:NS(user=users[user_id],status="left" if user_id==6 else "member")),send_message=AsyncMock(return_value=NS(message_id=123)),edit_message_text=AsyncMock())
async def prepare():
 db=sqlite3.connect(":memory:");lounge.install(db)
 db.executescript("CREATE TABLE tg_arcade_v2_score_events(chat_id,game,user_id);CREATE TABLE tg_million_games(chat_id,session,round);CREATE TABLE tg_million_players(chat_id,session,user_id);")
 usage.install(db)
 app=NS(ludo=ludo,db=lambda:db,lounge=lounge,enabled=lambda _:True,uidname=lambda u:u.full_name,CORE={"game_record":lambda *a:None,"OWNER_ID":0},extra=NS(title=lambda *args:""))
 live.bind(app,bot);live.muted=lambda *_:False
 solo=ludo.build(app,bot,1,users[1])
 group=ludo.build(app,bot,-123,users[2],size=3)
 four=ludo.build(app,bot,-124,users[7],size=4)
 two=ludo.build(app,bot,-125,users[8],size=2)
 # deterministic initial roll only in test process; actual deployed API uses secrets.randbelow.
 rules.secrets.randbelow=lambda n:5
 return {"solo":solo["id"],"group":group["id"],"code":group["invite_code"],"four":four["id"],"fourCode":four["invite_code"],"two":two["id"],"twoCode":two["invite_code"],"auth":{i:init_data(i) for i in users}}
config=asyncio.run_coroutine_threadsafe(prepare(),loop).result()
class HTTP(BaseHTTPRequestHandler):
 def do_GET(self):
  path=urlsplit(self.path).path
  if path=="/arena/voice":return voice.socket_handler(self)
  if not web.handle_get(self,path):self.send_error(404)
 def do_POST(self):
  path=urlsplit(self.path).path
  if path=="/api/arena":return live.handle(self,TOKEN,web)
  if path=="/api/lounge":return live.handle(self,TOKEN,web,lounge=True)
  self.send_error(404)
 def log_message(self,*args):pass
srv=ThreadingHTTPServer(("127.0.0.1",0),HTTP)
voice.ORIGIN="http://127.0.0.1:"+str(srv.server_port)
print(json.dumps(dict(base=voice.ORIGIN,**config)),flush=True)
srv.serve_forever()
