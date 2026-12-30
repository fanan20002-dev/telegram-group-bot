"""Manual signed-HTTP Playwright collision regression; no real Telegram calls.

Reuses the existing local bot fixture and exercises actual CDP touch events.
Run PYTHONPATH=/path/to/test-deps CHROMIUM=/path/to/chromium python hockey_collision_local.py
"""
from pathlib import Path
# The shared harness preamble contains only its local bot fixture and helpers.
exec(Path(__file__).with_name("hockey_mobile_local.py").read_text().split("errors=[]\ntry:")[0],globals())
errors=[]

async def place(cid,puck):
    s=hockey.SESSIONS[cid];w=s["world"]
    w["serve"]=0.;w["slow"]=0.;w["puck"]=list(puck)
    w["paddles"][0][:]=[180.,270.,0.,0.];w["targets"][0]=[180.,270.]
    w["paddles"][1][:]=[820.,270.,0.,0.];w["targets"][1]=[820.,270.]
    w["contact"]+=1
    return w["hit"],sum(w["score"])

async def first_hit(cid,after,timeout=3):
    until=time.monotonic()+timeout
    while time.monotonic()<until:
        w=hockey.SESSIONS[cid]["world"]
        if w["hit"]>after:return w["puck"][:],w["hit"],sum(w["score"])
        await asyncio.sleep(.004)
    raise AssertionError("authoritative collision not observed")

def server(coro):return asyncio.run_coroutine_threadsafe(coro,loop).result(5)

def visual(page):
    data=page.evaluate("""(()=>{
      if(!lastAuthority)return null;
      const all=lastAuthority.pads.map(p=>p.slice(0,2));
      if(displayMine&&mine>=0)all[mine]=displayMine.slice(0,2);
      return {puck:lastAuthority.puck.slice(0,2),pads:all,mine,display:displayMine,seq:inputSeq,ack:inputAck};
    })()""")
    if data:
        for pad in data["pads"]:
            assert math.dist(data["puck"],pad)>=phys.CONTACT-.4,("visual overlap",data)
    return data

def settled(page):
    until=time.monotonic()+4
    while time.monotonic()<until:
        if page.evaluate("target===null"):return
        page.wait_for_timeout(70)
    raise AssertionError("previous local touch did not settle")

def fixture_view(page,cid,puck):
    settled(page)
    h,score=server(place(cid,puck))
    until=time.monotonic()+2
    while time.monotonic()<until:
        v=visual(page)
        if v and math.dist(v["puck"],puck[:2])<8 and math.dist(v["pads"][0],[180,270])<8:return h,score
        page.wait_for_timeout(45)
    raise AssertionError(("new fixture not displayed",v,puck))

def fixed_mallet_hit(page,cid,others=()):
    # Set a high-speed disc moving directly into the stationary left mallet.
    h,score=server(place(cid,[430.,270.,-2450.,0.]))
    job=asyncio.run_coroutine_threadsafe(first_hit(cid,h),loop)
    samples=0
    for _ in range(16):
        for p in (page,*others):
            if visual(p):samples+=1
        page.wait_for_timeout(24)
    disc,hit,points=job.result(3)
    assert disc[2]>0,("puck passed through stationary mallet",disc)
    assert hit>h and points==score,(h,hit,score,points)
    assert samples>=5
    print("STATIONARY MALLET HIT",cid,"velocity",disc[2:],"clear visual samples",samples,flush=True)

def moving_mallet_hit(page,cid,others=()):
    h,score=fixture_view(page,cid,[330.,270.,0.,0.])
    uid=page.evaluate("JSON.parse(new URLSearchParams(Telegram.WebApp.initData).get('user')).id")
    Handler.lag_uid=uid;Handler.lag_seconds=.45 if cid>0 else .85
    # Observe the very first impact immediately; a rapid rebound from the
    # opposing mallet later in the rally must not overwrite its direction.
    job=asyncio.run_coroutine_threadsafe(first_hit(cid,h,timeout=5),loop)
    try:
        page.wait_for_timeout(180)
        touch_move(page,[180,270],[430,270])
        # Local prediction can move rapidly on open ice but must stop at the
        # visible disc surface while the server's deliberately slow response is pending.
        checks=0; observations=[]
        for _ in range(8):
            page.wait_for_timeout(32)
            v=visual(page);observations.append(v)
            if v and abs(v["puck"][0]-330)<8 and v["display"] is not None:
                assert v["pads"][0][0]<=v["puck"][0]-phys.CONTACT+.4,v
                assert v["pads"][0][0]>180.,v
                checks+=1
        assert checks>0,("did not observe unacknowledged-contact interval",observations)
        wait_target(page,cid,0,[430,270])
        disc,hit,_=job.result(4)
        assert hit>h and disc[2]>0,("moving mallet missed puck",disc,hit,h)
    finally:Handler.lag_uid=None;Handler.lag_seconds=.45
    for _ in range(9):
        for p in (page,*others):visual(p)
        page.wait_for_timeout(40)
    page.screenshot(path=f"hockey-collision-proof-{abs(cid)}.png",full_page=True)
    print("MOVING MALLET HIT",cid,"velocity",disc[2:],"blocked visual samples",checks,flush=True)

try:
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("CHROMIUM","/tmp/chromium"),headless=True,args=["--no-sandbox","--disable-dev-shm-usage"])
        solo,t6=mock_page(browser,6,390,844,errors)
        solo.goto(base+"/lounge/?mode=solo")
        solo.locator('#soloCards [data-game="hockey"]').click()
        solo.wait_for_url("**/hockey/?room=*");waiter(solo,"#computer")
        solo.locator("#computer").click();waiter(solo,"#game")
        fixed_mallet_hit(solo,6)
        moving_mallet_hit(solo,6)
        print("SOLO COLLISION CHECKPOINT PASS",flush=True)
        host,t1=mock_page(browser,1,390,844,errors)
        rival,t2=mock_page(browser,2,844,390,errors)
        spectator,t5=mock_page(browser,5,390,844,errors)
        host.goto(base+"/lounge/?group="+lounge.link_key(CID,TOKEN))
        host.locator('#groupCards [data-game="hockey"]').click()
        host.wait_for_url("**/hockey/?room=*");waiter(host,"#human")
        host.locator("#human").click()
        code=hockey.SESSIONS[CID]["invite_code"]
        status,body=api(rival,t2,{"action":"invite_link","code":code})
        assert status==200,(status,body)
        rival.goto(base+body["path"]);waiter(host,"#game");waiter(rival,"#game")
        status,body=api(spectator,t5,{"action":"invite_link","code":code})
        assert status==200,(status,body)
        spectator.goto(base+body["path"]);waiter(spectator,"#game")
        fixed_mallet_hit(host,CID,(rival,spectator))
        moving_mallet_hit(host,CID,(rival,spectator))
        assert api(spectator,t5,{"action":"sync","room":hockey.SESSIONS[CID]["id"],"x":80,"y":80})[0]==403
        assert not errors,errors
        print("GROUP COLLISION CHECKPOINT PASS; spectator denied control",flush=True)
        browser.close()
finally:
    http.shutdown();http.server_close();loop.call_soon_threadsafe(loop.stop);worker.join(3)
