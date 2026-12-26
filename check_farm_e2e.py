"""Drive the real Mini App HTTP handler on loopback with mock Telegram accounts."""
import asyncio
from http.server import ThreadingHTTPServer
import os
import sqlite3
import tempfile
import threading
from types import SimpleNamespace as NS

import httpx

CID=-1004831
OWNER,PLAYER,GUEST=10001,10002,10003
CLOCK=[180000]


def run(directory):
    from test_student_web import init_data,TOKEN
    dbfile=directory+"/farm-check.sqlite"
    os.environ.update(BOT_TOKEN=TOKEN,OWNER_ID=str(OWNER),DB_PATH=dbfile)
    import bot
    import arena_farm as farm
    import arena_estates as estates
    from arcade_v3 import live,lounge
    farm.e.now=lambda:CLOCK[0]
    group=lounge.link_key(CID,TOKEN)
    shared="f_"+lounge.link_key(CID,TOKEN,"farm-share")

    async def get_member(chat_id,user_id):
        assert chat_id==CID
        return NS(status="left" if user_id==GUEST else "member",
                  user=NS(id=user_id,is_bot=False,full_name=f"مزارع {user_id}"))

    def play(base):
        with httpx.Client(base_url=base,trust_env=False,timeout=8) as client:
            for page,value in (("/lounge/","مشاركة الرابط"),("/farm/","إغلاق باب الحظيرة"),
                               ("/farm/guide/","سوق المزارع"),("/farm/main.js","Pen")):
                response=client.get(page)
                assert response.status_code==200,page
                if page.endswith(".js"):assert "function penNotice" in response.text
                else:assert value in response.text
            assert client.get("/farm/manual.pdf").content.startswith(b"%PDF")
            for asset in ("landscape.webp","animals.webp","buildings.webp","audio/wolf.mp3"):
                assert client.get("/farm/"+asset).status_code==200,asset
            counter=0
            def post(uid,act="state",status=200,**data):
                nonlocal counter
                counter+=1
                resp=client.post("/api/lounge",headers={"X-Telegram-Init-Data":init_data(uid)},
                    json={"action":"farm_"+act,"group":shared if uid==GUEST else group,"tab":"e2e-tab-main",
                          "visible":True,"op":f"e2e-case-{counter:05d}",**data})
                assert resp.status_code==status,(act,resp.status_code,resp.text)
                j=resp.json()
                return j.get("farmState",j)

            a=post(OWNER);b=post(PLAYER);g=post(GUEST)
            assert (a["coins"],b["coins"],g["coins"])==(52000,500,2500)
            assert g["guest"] and a["me"]["serial"]!=g["me"]["serial"]
            assert a["shareUrl"].startswith("https://t.me/mock_farm_bot?start=lounge_f_")
            released=post(PLAYER,"release");assert not released["door"] and all(not x["inside"] for x in released["animals"])
            from farm_economy import SAUDI_OFFSET,WORLD,NIGHT
            CLOCK[0]+=NIGHT-(CLOCK[0]+SAUDI_OFFSET)%WORLD+60
            penned=post(PLAYER,"herd")
            assert all(x["inside"] for x in penned["animals"])
            assert post(PLAYER,"herd")["work"]==penned["work"]
            assert post(PLAYER,"door",closed=True)["door"]
            assert post(PLAYER,"door",closed=True)["door"]
            post(PLAYER,"release",status=403)
            grain=post(PLAYER,"plant",crop="wheat",slot=0)["plots"][0]["id"]
            post(PLAYER,"harvest",status=403,id=grain)
            CLOCK[0]+=91
            assert post(PLAYER,"harvest",id=grain)["stock"]["wheat"]==3
            coop=next(x["id"] for x in post(PLAYER)["animals"] if x["type"]=="hen")
            assert post(PLAYER,"collect",id=coop)["stock"]["egg"]==2
            assert post(PLAYER,"feed",id=coop)["animals"][3]["ready"]>CLOCK[0]
            assert post(PLAYER,"sell",item="wheat",qty=1)["coins"]==508
            assert post(PLAYER,"list",item="wheat",qty=1,amount=22)["listing"][0]["total"]==22
            assert post(PLAYER,"transfer",to=a["me"]["serial"],amount=20)["coins"]==488
            assert post(OWNER)["coins"]==52020
            public=post(GUEST)["neighbors"][0]
            assert "serial" not in public
            assert "serial" not in post(GUEST,"visit",key=public["key"])["visit"]
            assert post(GUEST,"message",to=b["me"]["serial"],text="مرحبا")["mailLeft"]==9
            assert post(PLAYER)["mail"][0]["text"]=="مرحبا"
            assert a["yards"]==2 and a["progress"]["peak"]==52000
            orchard=post(OWNER,yard=2)
            assert orchard["stock"]["wood"]==14 and orchard["estate"]["qualification"]["eligible"]
            shown=post(OWNER,"estate_list",yard=2,amount=1500)["estate"]["offers"][0]["id"]
            assert post(GUEST,"estate_view",listing=shown)["estateView"]["price"]==1500
            CLOCK[0]+=3
            assert post(GUEST,"estate_message",listing=shown,text="هل تقبل ١٤٠٠؟")["mailLeft"]==8
            contract=post(GUEST,"estate_bid",listing=shown,amount=1400)["estate"]["contracts"][0]["id"]
            post(GUEST,"estate_confirm",status=403,contract=contract)
            post(OWNER,"estate_accept",contract=contract)
            assert post(GUEST)["coins"]==2500
            assert post(GUEST,"estate_confirm",contract=contract)["coins"]==1100
            assert post(GUEST,yard=2)["stock"]["wood"]==14
            assert post(OWNER)["yards"]==1 and post(OWNER)["coins"]==53420
            with sqlite3.connect(dbfile) as snapshot:
                assert snapshot.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
                assert snapshot.execute("SELECT status,paid FROM farm_estates WHERE id=?",(shown,)).fetchone()==("sold",1400)
                assert snapshot.execute("SELECT count(*) FROM farm_profiles").fetchone()[0]==3

    async def serve():
        bot.arcade_v3.enabled=lambda cid:cid==CID
        live.bind(bot.arcade_v3,NS(get_chat_member=get_member,username="mock_farm_bot"))
        # Seed only starting funds and a developed plot in the throwaway database.
        with bot.db._connection() as db:
            owner,_=farm.open_yard(db,CID,NS(id=OWNER),"مالك",CLOCK[0],is_bot_owner=True)
            owner.s["coins"]=102000
            farm.buy_second_yard(owner);owner.select(2)
            for key,level in estates.BUILD[:5]:
                owner.s["buildings"][key]=level
            owner.s["produced"]=list(estates.PRODUCTS[:5]);owner.s["stock"]["wood"]=14
            owner.s["highestBalance"]=52000;owner.write()
            guest,_=farm.open_yard(db,CID,NS(id=GUEST),"ضيف",CLOCK[0])
            guest.s["coins"]=2500;guest.write()
        with ThreadingHTTPServer(("127.0.0.1",0),bot.HealthHandler) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:await asyncio.to_thread(play,f"http://127.0.0.1:{server.server_port}")
            finally:server.shutdown();thread.join()

    asyncio.run(serve())
    print("PASS farm through HTTP: guide/assets, identities, herd and door, timers, crops, animals, market, wallet, neighbors, guest mail, second farm, progression, estate contract and DB integrity")


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as directory:
        run(directory)
