"""Bounded same-origin, authenticated air-hockey state and movement stream."""
import asyncio
import json
import logging
import select
import socket
import threading
import time
from types import SimpleNamespace

from wsproto import ConnectionType, WSConnection
from wsproto.events import AcceptConnection, CloseConnection, Ping, Request, TextMessage
from wsproto.utilities import LocalProtocolError, RemoteProtocolError

import arcade_live as live
import arena_hockey as hockey
import arena_voice
import arena_hockey_physics as phys

LOG=logging.getLogger("groupbot.hockey.stream")
# ThreadingHTTPServer uses one lightweight worker per upgraded connection.
# Bound globally; excess connections safely retain HTTP fallback.
SLOTS=threading.BoundedSemaphore(40)
ACTIVE={}
LOCK=threading.Lock()
PLAYER_INTERVAL=.05
VIEWER_INTERVAL=.16
DETAIL_INTERVAL=.8
IDLE=15


async def tick(uid,base,move,full,token):
    """All mutable room access stays on the existing game event loop."""
    s=live.ROOMS.get(base["room"])
    if not s or s.get("kind")!="hockey" or s["cid"]>=0 or s.get("localPractice"):
        raise live.Denied("المشاهدة المباشرة مخصصة لمباراة القروب.")
    if uid in s.get("departed",()):
        raise live.Expired("انتهت مشاركتك في هذه الجولة.")
    player=uid in s["players"]
    if player:
        # Do not grant a seat to a socket; it must own the existing page.
        if s.get("pages",{}).get(uid)!=base["page"]:
            raise live.Denied("أعد فتح المباراة من نافذتك الحالية.")
    elif not hockey.watching(s,uid):
        raise live.Denied("أنت لست مشاركًا في هذه المباراة.")
    if not player and move:
        raise live.Denied("المشاهد لا يتحكم بالمضرب.")
    if full or s["phase"]!="playing":
        body=dict(base,action="sync" if s["phase"]=="playing" else "state",detail=True,**(move or {}))
        return await live.dispatch_with_counts(uid,body,token,False)
    # Exact scope/room checks above on every frame. Group muting/disablement
    # checked for each movement/read; expensive Telegram member refresh still
    # occurs through shared full dispatch at its existing cache interval.
    if not live.A.enabled(s["cid"]) or live.muted(s["cid"],uid):
        raise live.Denied("لا يمكنك دخول هذه الجولة.")
    return await hockey.play(live.A,s,SimpleNamespace(id=uid),"sync",move or {})


def handle(handler,token,verify):
    handler.close_connection=True
    h=handler.headers
    origin=h.get("Origin","")
    local=handler.client_address[0] in ("127.0.0.1","::1") and origin=="http://"+h.get("Host","")
    if origin!=arena_voice.ORIGIN and not local:return handler.send_error(403)
    if h.get("Upgrade","").lower()!="websocket" or not h.get("Sec-WebSocket-Key"):
        return handler.send_error(400)
    if not SLOTS.acquire(blocking=False):return handler.send_error(503)
    conn=WSConnection(ConnectionType.SERVER);sock=handler.connection
    key=None;marker=object();accepted=False
    try:
        headers=[(k.encode("ascii"),v.encode("latin1")) for k,v in h.items()
                 if k.lower() in ("host","upgrade","connection","sec-websocket-key","sec-websocket-version")]
        conn.initiate_upgrade_connection(headers,"/hockey/live")
        if not any(isinstance(e,Request) for e in conn.events()):return handler.send_error(400)
        sock.settimeout(1.5)
        try:sock.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
        except OSError:pass
        sock.sendall(conn.send(AcceptConnection()));accepted=True
        uid=None;base=None;move=None;member=False
        start=last_input=window=time.monotonic();last_full=0.;last_sent=0.;messages=0
        partial=""
        def send(data):
            sock.sendall(conn.send(TextMessage(data=json.dumps(data,ensure_ascii=False,separators=(",",":")))))
        while True:
            now=time.monotonic()
            if uid is None and now-start>5:return
            if uid is not None:
                if now-last_input>IDLE:return
                with LOCK:
                    if ACTIVE.get(key) is not marker:return
                period=PLAYER_INTERVAL if member else VIEWER_INTERVAL
                if now-last_sent>=period:
                    full=now-last_full>=DETAIL_INTERVAL
                    task=asyncio.run_coroutine_threadsafe(tick(uid,base,move,full,token),live.LOOP)
                    try:view=task.result(timeout=2.)
                    except (live.Denied,live.Expired) as e:
                        send({"error":str(e),"terminal":True});return
                    except Exception:
                        task.cancel();return
                    # Keep sending the latest numbered target until the game's
                    # existing rate-limit acknowledgement proves it was applied.
                    if move and view.get("inputAck",0)>=move["inputSeq"]:move=None
                    send(view);last_sent=now
                    if full:last_full=now
                    if view.get("phase")!="playing":return
            if not select.select([sock],[],[],.012 if uid is not None else .2)[0]:continue
            packet=sock.recv(8192)
            if not packet:return
            conn.receive_data(packet)
            for e in conn.events():
                if isinstance(e,CloseConnection):return
                if isinstance(e,Ping):
                    sock.sendall(conn.send(e.response()));continue
                if not isinstance(e,TextMessage):return
                partial+=e.data
                if len(partial)>(18400 if uid is None else 400):return
                if not e.message_finished:continue
                try:payload=json.loads(partial)
                except (ValueError,TypeError):return
                partial=""
                if not isinstance(payload,dict):return
                now=time.monotonic()
                if now-window>=1:messages=0;window=now
                messages+=1
                if messages>80:return
                last_input=now
                if uid is None:
                    raw=payload.get("initData");uid=verify(raw,token)
                    room=payload.get("room");page=payload.get("page");device=payload.get("device")
                    if not uid or not isinstance(room,str) or not live.valid_page(page) or not live.LOOP or not live.LOOP.is_running():return
                    if not isinstance(device,str) or len(device)>120:device=""
                    base={"room":room,"page":page,"device":device}
                    initial=asyncio.run_coroutine_threadsafe(tick(uid,base,None,True,token),live.LOOP)
                    try:view=initial.result(timeout=5.)
                    except Exception:initial.cancel();return
                    if view.get("phase")!="playing":return
                    member=bool(view.get("member") and not view.get("spectator"))
                    key=(room,uid) # One socket per authenticated account and room, even a viewer.
                    with LOCK:ACTIVE[key]=marker
                    send(view);last_sent=last_full=now
                elif payload.get("ping") is not None:
                    ping=payload["ping"]
                    if type(ping) not in (int,float) or not phys.finite(ping):return
                    send({"pong":ping})
                elif member:
                    x,y,seq=payload.get("x"),payload.get("y"),payload.get("inputSeq")
                    if not phys.finite(x) or not phys.finite(y) or type(seq) is not int or not 0<seq<2**53:return
                    if move is None or seq>move["inputSeq"]:move={"x":x,"y":y,"inputSeq":seq}
                else:return
    except (OSError,ValueError,TypeError,LocalProtocolError,RemoteProtocolError):
        pass
    finally:
        if key is not None:
            with LOCK:
                if ACTIVE.get(key) is marker:ACTIVE.pop(key,None)
        if accepted:
            try:sock.sendall(conn.send(CloseConnection(code=1000)))
            except (OSError,LocalProtocolError):pass
        SLOTS.release()
