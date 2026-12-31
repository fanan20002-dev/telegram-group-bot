"""Optional local Playwright smoke test using production HTTP/auth/dispatch and a fake Telegram bot.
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
import hockey_socket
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
    posts=0
    def log_message(self,*a):pass
    def do_GET(self):
        path=urlparse(self.path).path
        if path=="/hockey/live":return hockey_socket.handle(self,TOKEN,student_web.verify_init_data)
        if not student_web.handle_get(self,path):self.send_error(404)
    def do_POST(self):
        Handler.posts+=1
        if (self.path=="/api/arena" and self.lag_uid is not None and
            student_web.verify_init_data(self.headers.get("X-Telegram-Init-Data",""),TOKEN)==self.lag_uid):
            time.sleep(self.lag_seconds)
        if self.path in ("/api/arena","/api/lounge"):live.handle(self,TOKEN,student_web,lounge=self.path=="/api/lounge")
        else:self.send_error(404)
_stream_tick=hockey_socket.tick
async def delayed_stream_tick(uid,*args):
    if Handler.lag_uid==uid:await asyncio.sleep(Handler.lag_seconds)
    return await _stream_tick(uid,*args)
hockey_socket.tick=delayed_stream_tick

def wait_js(page,expression,timeout=5):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        if page.evaluate(expression):return
        page.wait_for_timeout(60)
    raise AssertionError(expression)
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
try:
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("CHROMIUM","/tmp/chromium"),args=["--no-sandbox","--disable-dev-shm-usage","--use-fake-ui-for-media-stream","--use-fake-device-for-media-stream"],headless=True)
        host,t1=mock_page(browser,1,390,844,errors)
        rival,t2=mock_page(browser,2,844,390,errors)
        spectator,t5=mock_page(browser,5,390,844,errors)
        key=lounge.link_key(CID,TOKEN)
        host.goto(base+"/lounge/?group="+key)
        host.locator('#groupCards [data-game="hockey"]').click()
        host.wait_for_url("**/hockey/?room=*")
        waiter(host,"#lobby")
        widths=[]
        for w,h in [(390,844),(375,812),(375,680)]:
            host.set_viewport_size({"width":w,"height":h});host.wait_for_timeout(180)
            widths.append((w,h,width_check(host,"#lobbyBoard","#human")))
        host.set_viewport_size({"width":390,"height":844});host.wait_for_timeout(160)
        host.locator("#human").click()
        code=hockey.SESSIONS[CID]["invite_code"]
        status,body=api(rival,t2,{"action":"invite_link","code":code})
        assert status==200,(status,body)
        rival.goto(base+body["path"])
        waiter(rival,"#game");waiter(host,"#game")
        wait_js(host,"streamReady");wait_js(rival,"streamReady")
        assert host.locator("#leftNames").inner_text()=="اللاعب 1"
        assert rival.locator("#rightNames").inner_text()=="اللاعب 2"
        status,body=api(spectator,t5,{"action":"invite_link","code":code})
        assert status==200,(status,body)
        spectator.goto(base+body["path"]);waiter(spectator,"#game")
        wait_js(spectator,"streamReady")
        assert "مشاهدة" in spectator.locator("#watchStatus").inner_text()
        assert spectator.locator("#voiceToggle").is_hidden()
        assert spectator.locator("#resign").is_hidden()
        assert api(spectator,t5,{"action":"sync","room":hockey.SESSIONS[CID]["id"],"x":50,"y":100})[0]==403
        spectator.locator("#chatToggle").click()
        spectator.locator("#message").fill("مشاهدة جميلة")
        spectator.locator("#messageForm button").click()
        host.locator("#chatToggle").click()
        host.locator("#messages").get_by_text("مشاهدة جميلة",exact=False).wait_for(timeout=5000)
        host.locator("#chatToggle").click()
        for w,h in [(390,844),(375,812),(375,680)]:
            host.set_viewport_size({"width":w,"height":h});host.wait_for_timeout(170)
            widths.append((w,h,width_check(host,"#board")))
        host.set_viewport_size({"width":390,"height":844});host.wait_for_timeout(160)
        async def open_ice():
            w=hockey.SESSIONS[CID]["world"]
            w["serve"]=0.;w["slow"]=0.;w["puck"]=[700.,80.,0.,0.];w["contact"]+=1
        asyncio.run_coroutine_threadsafe(open_ice(),loop).result(2)
        host.wait_for_timeout(130)
        Handler.lag_uid=1
        # Give the fixture time to start a delayed state request before the swipe.
        host.wait_for_timeout(180)
        touch_move(host,[180,270],[430,420],lagged=True)
        wait_target(host,CID,0,[430,420])
        Handler.lag_uid=None
        assert hockey.SESSIONS[CID]["world"]["targets"][1]==[820.,270.]
        # Real mobile touch after rotating the opposing client's viewport.
        touch_move(rival,[820,270],[650,140])
        wait_target(rival,CID,1,[650,140])
        rival.set_viewport_size({"width":390,"height":844});rival.wait_for_timeout(220)
        touch_move(rival,[650,140],[900,410])
        wait_target(rival,CID,1,[900,410])
        # A spectator's touch must not move either server-side paddle.
        before=[p[:] for p in hockey.SESSIONS[CID]["world"]["targets"]]
        touch_move(spectator,[180,270],[250,390])
        spectator.wait_for_timeout(420)
        assert hockey.SESSIONS[CID]["world"]["targets"]==before
        assert spectator.evaluate("displayMine") is None
        rival.set_viewport_size({"width":844,"height":390});rival.wait_for_timeout(170)
        # Verify real scoring via the simulation, not client-side fabrication.
        async def score():
            s=hockey.SESSIONS[CID];s["world"]["serve"]=0.;s["world"]["puck"]=[phys.W-4,phys.H/2,1800.,0.]
        asyncio.run_coroutine_threadsafe(score(),loop).result(2)
        for page in (host,rival,spectator):
            expect(page.locator("#scoreLeft")).to_have_text("1",timeout=7000)
            assert "هدف" not in page.locator("body").inner_text()
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
        host.screenshot(path="hockey-mobile-proof.png",full_page=True)
        rival.screenshot(path="hockey-landscape-proof.png",full_page=True)
        # Voice consent controls visible to players but not spectators; test actual relay separately.
        assert host.locator("#voiceToggle").is_visible()
        host.locator("#voiceToggle").click();waiter(host,"#cvInvite")
        host.locator("#cvInvite").click()
        waiter(rival,"#cvAccept",timeout=6000)
        rival.locator("#cvDecline").click()
        expect(host.locator("#cvStatus")).to_have_text("صوت خاص",timeout=6000)
        # Group scoreboard has only actual players, not the viewer.
        async def stats():return usage.total(live.A.db(),CID,"hockey"),usage.unique_total(live.A.db())
        assert asyncio.run_coroutine_threadsafe(stats(),loop).result(2)==(2,2)
        host.locator("#resign").click();waiter(host,"#result");waiter(rival,"#result");waiter(spectator,"#result")
        assert host.locator("#resultTitle").inner_text()=="الفائز: اللاعب 2"
        # The exact same entry link workflow works for four independently controlled paddles.
        host.locator("#replay").click();waiter(host,"#lobby")
        host.locator("#doubles").click()
        p3,t3=mock_page(browser,3,390,844,errors);p4,t4=mock_page(browser,4,844,390,errors)
        newcode=hockey.SESSIONS[CID]["invite_code"]
        for page,token in ((rival,t2),(p3,t3),(p4,t4)):
            status,data=api(page,token,{"action":"invite_link","code":newcode})
            assert status==200,(status,data);page.goto(base+data["path"])
        for page in (host,rival,p3,p4):
            waiter(page,"#game");wait_js(page,"streamReady")
        assert len(hockey.SESSIONS[CID]["world"]["paddles"])==4
        assert "اللاعب 3" in host.locator("#leftNames").inner_text()
        assert "اللاعب 4" in host.locator("#rightNames").inner_text()
        host.screenshot(path="hockey-doubles-proof.png",full_page=True)
        p4.locator("#resign").click();waiter(host,"#result")
        # Start genuine solo entry and choose computer.
        solo,t6=mock_page(browser,6,390,844,errors)
        solo.goto(base+"/lounge/?mode=solo")
        solo.locator('#soloCards [data-game="hockey"]').click()
        solo.wait_for_url("**/hockey/?room=*");waiter(solo,"#computer")
        solo.locator("#computer").click();waiter(solo,"#game")
        assert "الكمبيوتر" in solo.locator("#rightNames").inner_text()
        assert solo.locator("#voiceToggle").is_hidden()
        assert solo.locator("#chatToggle").is_hidden()
        wait_js(solo,"state.localPractice===true&&simulation!==null")
        wait_js(solo,"busy===false")
        initial_posts=Handler.posts
        Handler.lag_uid=6;Handler.lag_seconds=1.0
        touch_move(solo,[180,270],[407,112],lagged=True)
        wait_js(solo,"Math.hypot(simulation.targets[0][0]-407,simulation.targets[0][1]-112)<6")
        assert Handler.posts==initial_posts,"private practice must not poll on every swipe"
        assert hockey.SESSIONS[6]["tick"]==0
        Handler.lag_uid=None;Handler.lag_seconds=.45
        print("CANVAS_WIDTH_PERCENT:",widths)
        assert not errors,errors
        browser.close()
    print("PASS: authenticated group stream, two live players + spectator, genuine mobile CDP touch and delayed response prediction, final position acknowledged, rotated touch coordinates, static lobby and full-width active canvas at 3 viewports, chat, score, voice decline, four players and solo touch")
finally:
    http.shutdown();http.server_close();loop.call_soon_threadsafe(loop.stop);worker.join(3)
