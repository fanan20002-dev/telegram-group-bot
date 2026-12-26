"""Opt-in XO audio. The bot loop owns consent. Socket threads relay opaque frames."""
import asyncio
import base64
from collections import deque
import os
import re
import secrets
import select
import threading
import time

from wsproto import ConnectionType, WSConnection
from wsproto.events import AcceptConnection, BytesMessage, CloseConnection, Ping, Request, TextMessage
from wsproto.utilities import LocalProtocolError, RemoteProtocolError

ORIGIN = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/") or "https://telegram-group-bot-kfba.onrender.com"
DEVICE = re.compile(r"[a-f0-9]{32}")
RING_SECONDS = 30
LEASE = 16
TICKETS = {}
LOCK = threading.Lock()


class Link:
    """A single-use, two-ended pipe. Never retain a backlog for slow clients."""
    def __init__(self):
        self.tokens = [secrets.token_urlsafe(32) for _ in range(2)]
        self.queues = [deque(maxlen=6), deque(maxlen=6)]
        self.leases = [time.monotonic() + LEASE] * 2
        self.closed = threading.Event()
        with LOCK:
            for side, token in enumerate(self.tokens):
                TICKETS[token] = self, side

    def live(self):
        return not self.closed.is_set() and min(self.leases) > time.monotonic()

    def stop(self):
        self.closed.set()
        with LOCK:
            for token in self.tokens:
                TICKETS.pop(token, None)
        for q in self.queues:
            q.clear()


def end(s, reason="ended"):
    v = s.pop("call", None)
    if not v:
        return
    if v.get("link"):
        v["link"].stop()
    v["timer"].cancel()
    s["lastCall"] = (reason, v["id"], time.monotonic())


def _watch(s, call):
    if s.get("call") is not call:
        return
    if call["phase"] == "ring":
        end(s, "missed")
    elif not call["link"].live():
        end(s)
    else:
        call["timer"] = asyncio.get_running_loop().call_later(2, _watch, s, call)


def public_key(body):
    raw = body.get("key")
    if not isinstance(raw, str) or len(raw) != 88:
        raise ValueError
    data = base64.b64decode(raw, validate=True)
    if len(data) != 65 or data[0] != 4:
        raise ValueError
    return raw


def update(s, uid, action, body):
    """Called only after the game's Telegram identity, seat and membership checks."""
    device = body.get("device")
    if not isinstance(device, str) or not DEVICE.fullmatch(device):
        if action.startswith("voice_"):
            raise ValueError
        return None
    now = time.monotonic()
    call = s.get("call")
    if call:
        if call["phase"] == "ring" and call["until"] <= now:
            end(s, "missed")
        elif call["phase"] == "talk" and not call["link"].live():
            end(s)
        call = s.get("call")
    # The WebSocket close and the HTTP hang-up can arrive in either order.
    if not call and action == "voice_end" and s.get("lastCall") and body.get("callId")==s["lastCall"][1]:
        action = "state"
    if action == "voice_invite":
        if call:
            raise ValueError
        if s.get("lastCall") and now-s["lastCall"][2] < 4:
            raise ValueError
        call = dict(id=secrets.token_hex(16), phase="ring", caller=uid, devices={uid:device},
                    keys={uid:public_key(body)}, until=now+RING_SECONDS)
        s["call"] = call
        call["timer"] = asyncio.get_running_loop().call_later(RING_SECONDS, _watch, s, call)
    elif action.startswith("voice_"):
        if not call or body.get("callId") != call["id"]:
            raise ValueError
        recipient = call["caller"] != uid
        if action in ("voice_accept","voice_decline") and recipient and call["phase"] == "ring":
            if action == "voice_decline":
                end(s,"declined")
            else:
                call["keys"][uid] = public_key(body)
                call["devices"][uid] = device
                call["timer"].cancel()
                call.update(phase="talk", link=Link())
                call["timer"] = asyncio.get_running_loop().call_later(2, _watch, s, call)
        elif action == "voice_end" and call["devices"].get(uid) == device:
            end(s)
        else:
            raise ValueError
    call = s.get("call")
    if not call:
        if s.get("lastCall"):
            reason, old, at = s["lastCall"]
            return dict(phase="idle", reason=reason, id=old, wait=max(0,4-(now-at)))
        return dict(phase="idle")
    if uid in call["devices"] and call["devices"][uid] != device:
        return dict(phase="elsewhere")
    caller = uid == call["caller"]
    if call["phase"] == "ring":
        return dict(phase="ring", id=call["id"], outgoing=caller, left=round(call["until"]-now,1))
    side = 0 if caller else 1
    call["link"].leases[side] = now+LEASE
    other = s["b"] if uid == s["a"] else s["a"]
    return dict(phase="talk", id=call["id"], ticket=call["link"].tokens[side], key=call["keys"][other])


def socket_handler(handler):
    """One connection for one authenticated seat. Credentials never enter URLs."""
    handler.close_connection = True
    h = handler.headers
    origin = h.get("Origin", "")
    local = handler.client_address[0] in ("127.0.0.1","::1") and origin == "http://"+h.get("Host","")
    if origin != ORIGIN and not local:
        return handler.send_error(403)
    if h.get("Upgrade","").lower() != "websocket" or not h.get("Sec-WebSocket-Key"):
        return handler.send_error(400)
    conn = WSConnection(ConnectionType.SERVER)
    sock = handler.connection
    link = None
    try:
        headers = [(k.encode("ascii"), v.encode("latin1")) for k,v in h.items()
                   if k.lower() in ("host","upgrade","connection","sec-websocket-key","sec-websocket-version")]
        conn.initiate_upgrade_connection(headers, "/arena/voice")
        if not any(isinstance(e,Request) for e in conn.events()):
            return handler.send_error(400)
        sock.settimeout(2)
        sock.sendall(conn.send(AcceptConnection()))
        start = window = time.monotonic()
        frames = 0
        ticket = ""
        while (link.live() if link else time.monotonic()-start < 5):
            if link and link.queues[side]:
                try:
                    frame = link.queues[side].popleft()
                except IndexError:  # game ended and cleared the queue
                    return
                sock.sendall(conn.send(BytesMessage(data=frame)))
            if not select.select([sock],[],[],0.015 if link else 0.5)[0]:
                continue
            packet = sock.recv(8192)
            if not packet:
                return
            conn.receive_data(packet)
            for event in conn.events():
                if isinstance(event,CloseConnection):
                    return
                if isinstance(event,Ping):
                    sock.sendall(conn.send(event.response()))
                    continue
                if not isinstance(event,(TextMessage,BytesMessage)):
                    continue
                if not link:
                    if not isinstance(event,TextMessage):
                        return
                    ticket += event.data
                    if len(ticket)>43:
                        return
                    if not event.message_finished:
                        continue
                    if len(ticket)!=43:
                        return
                    with LOCK:
                        pair = TICKETS.pop(ticket, None)
                    if not pair:
                        return
                    link,side = pair
                    if not link.live():
                        return
                    sock.sendall(conn.send(TextMessage(data="ready")))
                    audio = bytearray()
                    continue
                if not isinstance(event,BytesMessage):
                    return
                audio.extend(event.data)
                if len(audio)>1308:
                    return
                if not event.message_finished:
                    continue
                if time.monotonic()-window>=1:
                    window,frames = time.monotonic(),0
                frames += 1
                if frames>50 or len(audio)!=1308 or not link.live():
                    return
                link.queues[1-side].append(bytes(audio))
                audio.clear()
    except (OSError,ValueError,LocalProtocolError,RemoteProtocolError):
        pass
    finally:
        if link:
            link.stop()
        try:
            sock.sendall(conn.send(CloseConnection(code=1000)))
        except (OSError,LocalProtocolError):
            pass
