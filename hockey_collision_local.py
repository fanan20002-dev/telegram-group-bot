"""Signed local HTTP + WebSocket mobile regression for responsive collision.
No real Telegram accounts, groups, microphone or external network.
"""
from pathlib import Path
exec(Path(__file__).with_name("hockey_mobile_local.py").read_text().split("errors=[]\ntry:")[0],globals())
errors=[]

def server(coro):return asyncio.run_coroutine_threadsafe(coro,loop).result(5)
async def place(cid,puck):
    s=hockey.SESSIONS[cid];w=s["world"]
    w["serve"]=0.;w["slow"]=0.;w["puck"]=list(puck)
    w["paddles"][0][:]=[180.,270.,0.,0.];w["targets"][0]=[180.,270.]
    w["paddles"][1][:]=[820.,270.,0.,0.];w["targets"][1]=[820.,270.]
    w["contact"]+=1
    return w["hit"],sum(w["score"])
async def first_hit(cid,after,timeout=5):
    until=time.monotonic()+timeout
    while time.monotonic()<until:
        w=hockey.SESSIONS[cid]["world"]
        if w["hit"]>after:return w["puck"][:],w["hit"],sum(w["score"])
        await asyncio.sleep(.005)
    raise AssertionError("authoritative hit not observed")
def visual(page):
    data=page.evaluate("""(()=>{
      if(!simulation)return null;
      return {puck:simulation.puck.slice(),pads:simulation.paddles.map(p=>p.slice(0,2)),hit:simulation.hit,
              target,seq:inputSeq,ack:inputAck,score:simulation.score.slice(),awaiting:simulation.awaiting};
    })()""")
    if data:
        for pad in data["pads"]:assert math.dist(data["puck"][:2],pad)>=phys.CONTACT-.4,("visual overlap",data)
    return data
def instrument(page):
    page.add_init_script("""(()=>{
     window.effects=[];
     const old=AudioBufferSourceNode.prototype.start;
     AudioBufferSourceNode.prototype.start=function(...args){
      if(this.buffer&&this.buffer.duration>.04)window.effects.push({duration:this.buffer.duration,peak:Math.max(...this.buffer.getChannelData(0).slice(0,32000).map(Math.abs)),state:this.context.state});
      return old.apply(this,args);
     };
    })()""")
def wait_fixture(page,cid,puck):
    h,score=server(place(cid,puck))
    wait_js(page,"simulation&&Math.abs(simulation.puck[0]-330)<8&&Math.abs(simulation.paddles[0][0]-180)<8")
    return h,score
def moving_touch(page,cid,*,fallback=False):
    # Host is already in signed group session. Deliberately delay authoritative
    # frames to expose the old frozen-contact behavior.
    h,score=wait_fixture(page,cid,[330.,270.,0.,0.])
    if fallback:
        page.evaluate("closeLive();streamRetryAt=performance.now()+60000;void poll()")
    Handler.lag_uid=1;Handler.lag_seconds=.85
    job=asyncio.run_coroutine_threadsafe(first_hit(cid,h),loop)
    try:
        page.wait_for_timeout(150)
        start=time.monotonic()
        touch_move(page,[180,270],[430,270])
        observed=None
        for _ in range(10):
            v=visual(page)
            if v and v["puck"][0]>350 and v["pads"][0][0]>261 and v["seq"]>v["ack"]:
                observed=v;break
            page.wait_for_timeout(24)
        assert observed,("local prediction did not immediately continue through genuine collision",v)
        elapsed=(time.monotonic()-start)*1000
        # No speculative group points even when the render sim reaches the goal.
        assert int(page.locator("#scoreLeft").inner_text())==hockey.SESSIONS[cid]["world"]["score"][0]
        wait_target(page,cid,0,[430,270])
        disc,hit,_=job.result(5);assert disc[2]>0 and hit>h
        print("NETWORK COLLISION", "HTTP fallback" if fallback else "WebSocket", "local puck",observed["puck"],"pad",observed["pads"][0],"ms",round(elapsed),"server rebound",disc[2],flush=True)
    finally:Handler.lag_uid=None;Handler.lag_seconds=.45
    for _ in range(4):
        visual(page);page.wait_for_timeout(30)
    page.screenshot(path="hockey-realtime-group-proof.png",full_page=True)
try:
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("CHROMIUM","/tmp/chromium"),headless=True,args=["--no-sandbox","--disable-dev-shm-usage","--autoplay-policy=user-gesture-required"])
        solo,t6=mock_page(browser,6,390,844,errors);instrument(solo)
        solo.goto(base+"/lounge/?mode=solo");solo.locator('#soloCards [data-game="hockey"]').tap()
        solo.wait_for_url("**/hockey/?room=*");waiter(solo,"#computer")
        solo.locator("#computer").tap();waiter(solo,"#game")
        wait_js(solo,"busy===false&&state.localPractice===true")
        before_posts=Handler.posts
        solo.evaluate("""(()=>{const w=simulation;w.serve=0;w.slow=0;w.puck=[330,270,0,0];w.paddles[0]=[180,270,0,0];w.targets[0]=[180,270]})()""")
        solo.route("**/api/arena",lambda r:r.abort())  # real practice motion with no network
        touch_move(solo,[180,270],[430,270])
        wait_js(solo,"simulation.hit>0&&simulation.puck[0]>350")
        v=visual(solo);assert v["pads"][0][0]>261
        assert Handler.posts==before_posts and hockey.SESSIONS[6]["tick"]==0
        wait_js(solo,"effects.some(x=>x.duration>.05&&x.duration<.2&&x.peak>.5)")
        solo.evaluate("simulation.serve=0;simulation.puck=[996,270,2000,0]")
        wait_js(solo,"Number(document.getElementById('scoreLeft').textContent)>0")
        wait_js(solo,"effects.some(x=>x.duration>1.2&&x.peak>.5)")
        solo.screenshot(path="hockey-realtime-solo-proof.png",full_page=True)
        print("SOLO OFFLINE COLLISION PASS; zero movement POSTs, actual local hit/applause",flush=True)
        host,t1=mock_page(browser,1,390,844,errors);instrument(host)
        rival,t2=mock_page(browser,2,844,390,errors);spectator,t5=mock_page(browser,5,390,844,errors)
        host.goto(base+"/lounge/?group="+lounge.link_key(CID,TOKEN));host.locator('#groupCards [data-game="hockey"]').tap()
        host.wait_for_url("**/hockey/?room=*");waiter(host,"#human");host.locator("#human").tap()
        code=hockey.SESSIONS[CID]["invite_code"]
        status,body=api(rival,t2,{"action":"invite_link","code":code})
        assert status==200;rival.goto(base+body["path"]);waiter(host,"#game");waiter(rival,"#game")
        status,body=api(spectator,t5,{"action":"invite_link","code":code})
        assert status==200;spectator.goto(base+body["path"]);waiter(spectator,"#game")
        for page in (host,rival,spectator):wait_js(page,"streamReady")
        moving_touch(host,CID)
        wait_js(host,"effects.some(x=>x.duration>.05&&x.duration<.2&&x.peak>.5)")
        # Stationary mallet receives high-speed puck and rebounds correctly.
        wait_js(host,"target===null")
        h,score=server(place(CID,[430.,270.,-2450.,0.]))
        job=asyncio.run_coroutine_threadsafe(first_hit(CID,h),loop)
        for _ in range(12):
            for page in (host,rival,spectator):visual(page)
            host.wait_for_timeout(32)
        disc,hit,_=job.result(4);assert disc[2]>0 and hit>h
        # Score/winning applause from server, not speculative prediction.
        async def score_one():
            w=hockey.SESSIONS[CID]["world"];before=w["score"][0]
            w["serve"]=0.;w["puck"]=[996.,270.,2000.,0.];return before
        old=server(score_one())
        expect(host.locator("#scoreLeft")).to_have_text(str(old+1),timeout=6000)
        wait_js(host,"effects.some(x=>x.duration>1.2&&x.peak>.5)")
        for page in (rival,spectator):expect(page.locator("#scoreLeft")).to_have_text(str(old+1),timeout=6000)
        # This test only requests a fallback when the persistent transport is
        # deliberately removed. It must retain responsive local CCD.
        wait_js(host,"target===null")
        moving_touch(host,CID,fallback=True)
        before=[x[:] for x in hockey.SESSIONS[CID]["world"]["targets"]]
        spectator.evaluate("liveSocket.send(JSON.stringify({x:80,y:80,inputSeq:999}))")
        spectator.wait_for_timeout(350)
        assert hockey.SESSIONS[CID]["world"]["targets"]==before
        assert api(spectator,t5,{"action":"sync","room":hockey.SESSIONS[CID]["id"],"x":80,"y":80})[0]==403
        assert not errors,errors
        print("GROUP STREAM + HTTP FALLBACK COLLISION PASS, REAL GROUP AUDIO HIT/APPLAUSE, spectator movement denied",flush=True)
        browser.close()
finally:
    http.shutdown();http.server_close();loop.call_soon_threadsafe(loop.stop);worker.join(3)
