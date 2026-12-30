"""Local sound smoke test using production HTTP/auth/dispatch and a fake Telegram bot.
Run PYTHONPATH=/tmp/air-hockey-deps CHROMIUM=/tmp/chromium python hockey_mobile_local.py.
No real bot, group, external network or microphone capture.
"""
import asyncio
import math
import hashlib
import hmac
import json
import os
from pathlib import Path
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace as NS
from urllib.parse import urlencode, urlparse
import arcade_live as live
import arcade_lobby as lounge
import arcade_usage as usage
import arena_hockey as hockey
import arena_hockey_physics as phys
import student_web
from playwright.sync_api import sync_playwright, expect

TOKEN="fixture-only-telegram-token"
CID=-1002027
USERS={i:NS(id=i,full_name=f"اللاعب {i}",first_name=f"لاعب{i}",is_bot=False) for i in range(1,8)}
EVENTS=[]
class Bot:
    username="hockey_fixture_bot"
    async def get_chat_member(self,chat_id,user_id):
        return NS(status="left" if user_id==5 else "member",user=USERS[user_id])
    async def send_message(self,**kw):
        EVENTS.append(kw);return NS(message_id=len(EVENTS))
    async def edit_message_text(self,**kw):
        EVENTS.append(kw)
BOT=Bot()
async def yes(*args):return True
async def say(update,text):raise live.Denied(text)
def loop_main(loop,ready):
    asyncio.set_event_loop(loop)
    db=sqlite3.connect(":memory:")
    lounge.install(db)
    db.executescript("""
    CREATE TABLE tg_arcade_v2_score_events(chat_id,game,user_id);
    CREATE TABLE tg_million_games(chat_id,session,round);
    CREATE TABLE tg_million_players(chat_id,session,user_id);
    CREATE TABLE group_mutes(chat_id,user_id);
    CREATE TABLE automatic_mutes(chat_id,user_id,status,muted_until);
    CREATE TABLE tg_arcade_v4_mutes(chat_id,user_id,expires_at);
    """)
    usage.install(db)
    app=NS(enabled=lambda cid:cid==CID or cid>0,hockey=hockey,
           live=live,lounge=lounge,groupchat=lambda c:True,valid=yes,say=say,
           uidname=lambda u:u.full_name,db=lambda:db,
           CORE={"is_owner":lambda _:False,"OWNER_ID":0,"now":lambda:time.time(),
                 "game_record":lambda *args:EVENTS.append(args)},
           MATCHES={},pool=NS(SESSIONS={}),carrom=NS(SESSIONS={}),million=NS(SESSIONS={}))
    live.A=app;live.BOT=BOT;live.LOOP=loop
    ready.set();loop.run_forever()
    async def cleanup():
        for s in tuple(hockey.SESSIONS.values()):hockey.drop(app,s["cid"])
        await asyncio.sleep(0)
    loop.run_until_complete(cleanup());db.close()
class Handler(BaseHTTPRequestHandler):
    lag_uid=None
    lag_seconds=.45
    def log_message(self,*a):pass
    def do_GET(self):
        if not student_web.handle_get(self,urlparse(self.path).path):self.send_error(404)
    def do_POST(self):
        if (self.path=="/api/arena" and self.lag_uid is not None and
            student_web.verify_init_data(self.headers.get("X-Telegram-Init-Data",""),TOKEN)==self.lag_uid):
            time.sleep(self.lag_seconds)
        if self.path in ("/api/arena","/api/lounge"):live.handle(self,TOKEN,student_web,lounge=self.path=="/api/lounge")
        else:self.send_error(404)
def signed(uid):
    pairs={"auth_date":str(int(time.time())),"user":json.dumps({"id":uid,"is_bot":False})}
    value="\n".join(f"{k}={v}" for k,v in sorted(pairs.items()))
    secret=hmac.new(b"WebAppData",TOKEN.encode(),hashlib.sha256).digest()
    pairs["hash"]=hmac.new(secret,value.encode(),hashlib.sha256).hexdigest()
    return urlencode(pairs)
def mock_page(browser,uid,w,h,errors):
    page=browser.new_page(viewport={"width":w,"height":h},is_mobile=True,has_touch=True)
    token=signed(uid)
    page.route("https://telegram.org/**",lambda route:route.fulfill(body="",content_type="application/javascript"))
    page.add_init_script("""window.Telegram={WebApp:{initData:%s,ready(){},expand(){},isVersionAtLeast(v){return v==="6.2"},
        setHeaderColor(){},setBackgroundColor(){},showConfirm(msg,cb){cb(true)},BackButton:{show(){},onClick(){}},
        openTelegramLink(u){window.lastShare=u}}};""" % json.dumps(token))
    page.on("pageerror",lambda error:errors.append(str(error)))
    return page,token
def api(page,token,body):
    response=page.request.post(base+"/api/arena",data=body,headers={"X-Telegram-Init-Data":token})
    return response.status,response.json()
def waiter(page,selector,timeout=8000):
    page.locator(selector).wait_for(state="visible",timeout=timeout)
def width_check(page,selector,mode=None):
    box=page.locator(selector).bounding_box()
    width=page.viewport_size["width"]
    assert box["width"]>=width*.94,(selector,box["width"],width)
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
    if mode:
        button=page.locator(mode).bounding_box()
        assert button["y"]+button["height"]<=box["y"],(button,box)
    return round(box["width"]/width*100,1)

def world_touch(page,world):
    # Independent map from physics coordinates to rendered letterboxed bitmap.
    box=page.locator("#board").bounding_box()
    bw,bh=page.locator("#board").evaluate("(c)=>[c.width,c.height]")
    scale=min(box["width"]/bw,box["height"]/bh)
    x,y=world[0]+54,world[1]+70
    if bh>bw:x,y=680-y,x
    return {"x":box["x"]+(box["width"]-bw*scale)/2+x*scale,
            "y":box["y"]+(box["height"]-bh*scale)/2+y*scale,"id":0}

def touch_move(page,start,end,*,lagged=False):
    page.bring_to_front()
    page.locator("#board").scroll_into_view_if_needed()
    cdp=page.context.new_cdp_session(page)
    cdp.send("Input.dispatchTouchEvent",{"type":"touchStart","touchPoints":[world_touch(page,start)]})
    for i in range(1,4):
        p=[start[k]+(end[k]-start[k])*i/3 for k in (0,1)]
        cdp.send("Input.dispatchTouchEvent",{"type":"touchMove","touchPoints":[world_touch(page,p)]})
        page.wait_for_timeout(12)
    if lagged:
        # While the response is deliberately delayed, the paddle must already
        # follow the touch without snapping back to the old server snapshot.
        page.wait_for_timeout(160)
        drawn=page.evaluate("displayMine")
        assert drawn and math.dist(drawn,start)>125,(drawn,start,end)
        assert math.dist(drawn,end)<75,(drawn,end)
    cdp.send("Input.dispatchTouchEvent",{"type":"touchEnd","touchPoints":[]})
    cdp.detach()

def wait_target(page,cid,slot,target,timeout=5):
    until=time.monotonic()+timeout
    while time.monotonic()<until:
        actual=hockey.SESSIONS[cid]["world"]["targets"][slot]
        if math.dist(actual,target)<6:return
        page.wait_for_timeout(80)
    raise AssertionError((actual,target))

loop=asyncio.new_event_loop();ready=threading.Event()
worker=threading.Thread(target=loop_main,args=(loop,ready),daemon=True);worker.start();ready.wait(10)
http=ThreadingHTTPServer(("127.0.0.1",0),Handler);base=f"http://127.0.0.1:{http.server_port}"
server=threading.Thread(target=http.serve_forever,daemon=True);server.start()
errors=[]
def instrument(page,fallback=False):
    if fallback:page.add_init_script("Object.defineProperty(window,'AudioContext',{value:undefined});Object.defineProperty(window,'webkitAudioContext',{value:undefined})")
    page.add_init_script("""(() => {
      window.hockeyEffects=[];window.mediaEffects=[];
      if (window.AudioBufferSourceNode) {
        const start=AudioBufferSourceNode.prototype.start;
        AudioBufferSourceNode.prototype.start=function(...args){
          if(this.buffer && this.buffer.length>1){
            const samples=this.buffer.getChannelData(0);let peak=0;
            for(let i=0;i<samples.length;i++) peak=Math.max(peak,Math.abs(samples[i]));
            window.hockeyEffects.push({duration:this.buffer.duration,peak,state:this.context.state});
          }return start.apply(this,args);
        };
      }
      const play=HTMLMediaElement.prototype.play;
      HTMLMediaElement.prototype.play=function(...args){
        const muted=this.muted,src=this.src;
        const p=play.apply(this,args);
        Promise.resolve(p).then(()=>{if(!muted)window.mediaEffects.push({src,ready:this.readyState})}).catch(()=>{});
        return p;
      };
    })()""")
def wait_js(page,expression,timeout=6000):
    end=time.monotonic()+timeout/1000
    while time.monotonic()<end:
        if page.evaluate(expression):return
        page.wait_for_timeout(75)
    raise AssertionError((expression,page.evaluate("({hockeyEffects,mediaEffects})")))
def practice(page):
    page.goto(base+"/lounge/?mode=solo");page.locator('#soloCards [data-game="hockey"]').tap()
    page.wait_for_url("**/hockey/?room=*");waiter(page,"#computer")
    page.locator("#computer").tap();waiter(page,"#game")
    # The real mobile user gesture can occur on the playing surface too.
    board=page.locator("#board");board.scroll_into_view_if_needed()
    box=board.bounding_box()
    page.touchscreen.tap(box["x"]+box["width"]*.5,box["y"]+box["height"]*.22)
    expect(page.locator("#audioToggle")).to_have_text("🔊 الصوت",timeout=5000)
def force_hit(uid):
    async def act():
        s=hockey.SESSIONS[uid];w=s["world"]
        # Use actual current paddle center and force an incoming disc directly into it.
        px,py=w["paddles"][0][:2];w["serve"]=0.;w["puck"]=[px+110,py,-1800.,0.]
    asyncio.run_coroutine_threadsafe(act(),loop).result(2)
def force_score(uid):
    async def act():
        w=hockey.SESSIONS[uid]["world"];w["serve"]=0.;w["puck"]=[phys.W-4,phys.H/2,2000.,0.]
    asyncio.run_coroutine_threadsafe(act(),loop).result(2)
try:
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("CHROMIUM","/tmp/chromium"),
            args=["--no-sandbox","--disable-dev-shm-usage","--autoplay-policy=user-gesture-required"],headless=True)
        page,t=mock_page(browser,1,390,844,errors);instrument(page);practice(page)
        force_hit(1)
        wait_js(page,"hockeyEffects.some(x=>x.duration>.05&&x.duration<.2&&x.state==='running'&&x.peak>.5)",timeout=6000)
        force_score(1)
        wait_js(page,"hockeyEffects.some(x=>x.duration>1.2&&x.state==='running'&&x.peak>.5)",timeout=6000)
        expect(page.locator("#scoreLeft")).to_have_text("1",timeout=6000)
        print("Real WebAudio:",page.evaluate("hockeyEffects"),flush=True)
        page.locator("#audioToggle").tap();expect(page.locator("#audioToggle")).to_have_text("🔇 الصوت")
        count=page.evaluate("hockeyEffects.length");force_score(1);page.wait_for_timeout(1000)
        assert page.evaluate("hockeyEffects.length")==count,"muted sound"
        page.locator("#audioToggle").tap();expect(page.locator("#audioToggle")).to_have_text("🔊 الصوت")
        wait_js(page,f"hockeyEffects.length>{count}",timeout=5000)
        # Real local media fallback, not mocked playback APIs.
        fb,t=mock_page(browser,2,375,812,errors);instrument(fb,True);practice(fb)
        force_hit(2)
        wait_js(fb,"mediaEffects.some(x=>x.src.endsWith('/hockey/hit-v1.mp3'))",timeout=7000)
        force_score(2)
        wait_js(fb,"mediaEffects.some(x=>x.src.endsWith('/hockey/clap-v1.mp3'))",timeout=7000)
        print("Real media fallback:",fb.evaluate("mediaEffects"),flush=True)
        assert not errors,errors
        browser.close()
    print("PASS: actual mobile gesture WebAudio strike/clap, mute/re-enable and real media fallback over production routes")
finally:
    http.shutdown();http.server_close();loop.call_soon_threadsafe(loop.stop);worker.join(3)
