import asyncio
import base64
from email.parser import BytesHeaderParser
import socket
import threading
import unittest
from types import SimpleNamespace

import arcade_live as live
import arena_carrom_voice as voice
import arena_voice as relay
from wsproto import ConnectionType, WSConnection
from wsproto.events import AcceptConnection, BytesMessage, CloseConnection, Request, TextMessage


KEY = base64.b64encode(bytes.fromhex(
    "04"
    "6b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296"
    "4fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5"
)).decode("ascii")


class CarromVoiceTests(unittest.IsolatedAsyncioTestCase):
    def room(self, mode="doubles", phase="ready"):
        size = 4 if mode == "doubles" else 2
        players = {i: str(i) for i in range(1, size + 1)}
        seats = {i: i-1 for i in players} if size == 4 else {1:0, 2:2}
        room = dict(cid=-4, mode=mode, size=size, players=players, seats=seats, phase=phase)
        app = SimpleNamespace(carrom=SimpleNamespace(SESSIONS={-4: room}), enabled=lambda _: True)
        self.addCleanup(voice.end, room)
        return app, room

    def request(self, app, room, player, action="state", device=None, **extra):
        return voice.update(app,room,player,action,dict(
            device=device or f"{player:032x}",key=KEY,**extra))

    def consent(self, app, room):
        invite=self.request(app,room,1,"voice_invite")
        self.assertEqual(invite["phase"],"ring")
        for p in range(2,room["size"]+1):
            call=self.request(app,room,p,"voice_accept",callId=invite["id"])
            self.assertEqual(call["phase"],"ring" if p != room["size"] else "talk")
        return {p:self.request(app,room,p) for p in room["players"]}

    async def test_spectators_guests_and_lobby_cannot_ring_or_read(self):
        app,room=self.room()
        room["watchers"]={5:{"guest":True},6:{"guest":False}}
        for n in (5,6,7,-1):
            self.assertIsNone(self.request(app,room,n))
            for action in ("voice_invite","voice_accept","voice_decline","voice_end"):
                with self.assertRaises(live.Denied):
                    self.request(app,room,n,action,callId="guessed")
        room["phase"]="lobby"
        self.assertIsNone(self.request(app,room,1))
        with self.assertRaises(live.Denied):
            self.request(app,room,1,"voice_invite")
        app,room=self.room("computer")
        self.assertIsNone(self.request(app,room,1))

    async def test_four_player_full_consent_mesh_scoped_to_exact_peers(self):
        app,room=self.room()
        view=self.consent(app,room)
        self.assertIsNone(self.request(app,room,8))
        proofs={}
        for p,data in view.items():
            self.assertEqual(len(data["peers"]),3)
            self.assertEqual({link["peer"] for link in data["peers"]},set(range(4))-{p-1})
            for link in data["peers"]:
                ticket=link["ticket"]
                self.assertNotIn(ticket,proofs)
                with relay.LOCK:
                    pair,side=relay.TICKETS[ticket]
                self.assertTrue(pair.live())
                proofs[ticket]=(p,link["peer"]+1,pair,side)
        self.assertEqual(len(proofs),12)
        for p,q,pair,side in proofs.values():
            self.assertTrue(any((x,y,l,i)==(q,p,pair,1-side) for x,y,l,i in proofs.values()))
        self.assertEqual(self.request(app,room,2,device="a"*32)["phase"],"elsewhere")
        room["phase"]="between"
        self.assertEqual(self.request(app,room,2)["phase"],"talk")
        room["seats"][2],room["seats"][3]=room["seats"][3],room["seats"][2]
        self.assertTrue(all(not link.live() for _,_,link,_ in proofs.values()))

    async def test_singles_decline_and_departure_stop_relay(self):
        app,room=self.room("human")
        invite=self.request(app,room,1,"voice_invite")
        reply=self.request(app,room,2,"voice_decline",callId=invite["id"])
        self.assertEqual(reply["phase"],"idle")
        self.assertEqual(reply["reason"],"declined")
        self.assertNotIn("call",room)
        room.pop("lastCall")
        view=self.consent(app,room)
        tickets=[p["ticket"] for b in view.values() for p in b["peers"]]
        with relay.LOCK:
            link=relay.TICKETS[tickets[0]][0]
        self.assertTrue(link.live())
        room.setdefault("departed",set()).add(2)
        self.assertFalse(link.live())
        self.assertIsNone(self.request(app,room,2))
        with relay.LOCK:
            self.assertTrue(all(t not in relay.TICKETS for t in tickets))

    async def test_real_loopback_audio_reaches_three_other_seats_and_never_a_watcher(self):
        app,room=self.room()
        signed=self.consent(app,room)

        class Peer:
            def __init__(self):
                self.client,server=socket.socketpair()
                self.client.settimeout(2.0)
                self.ws=WSConnection(ConnectionType.CLIENT)
                request=self.ws.send(Request(host="localhost",target="/arena/voice",
                                     extra_headers=[(b"origin",relay.ORIGIN.encode("ascii"))]))
                headers=BytesHeaderParser().parsebytes(request.split(b"\r\n",1)[1])
                def serve():
                    with server:
                        handler=SimpleNamespace(headers=headers,connection=server,
                                                client_address=("127.0.0.1",0))
                        def send_error(_code):
                            server.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
                        handler.send_error=send_error
                        relay.socket_handler(handler)
                self.thread=threading.Thread(target=serve,daemon=True)
                self.thread.start()
                self.read(AcceptConnection)

            def send(self,event):
                self.client.sendall(self.ws.send(event))

            def read(self,kind):
                while True:
                    packet=self.client.recv(8192)
                    if not packet:
                        raise AssertionError(f"closed before {kind}")
                    self.ws.receive_data(packet)
                    for event in self.ws.events():
                        if isinstance(event,kind):
                            return event
                        if isinstance(event,CloseConnection):
                            raise AssertionError(f"unexpected close before {kind}")

            def connect_ticket(self,value):
                self.send(TextMessage(data=value))
                self.assert_ready=self.read(TextMessage).data == "ready"
                if not self.assert_ready:
                    raise AssertionError("missing ready")

            def close(self):
                self.client.close()
                self.thread.join(2.25)

        self.assertIsNone(self.request(app,room,90))
        with self.assertRaises(live.Denied):
            self.request(app,room,90,"voice_accept",callId=signed[1]["id"])
        stranger=Peer()
        self.addCleanup(stranger.close)
        stranger.send(TextMessage(data="A"*43))
        self.assertIsInstance(stranger.read(CloseConnection),CloseConnection)
        endpoints=[]
        for p in (2,3,4):
            incoming=next(e for e in signed[p]["peers"] if e["peer"]==0)
            outgoing=next(e for e in signed[1]["peers"] if e["peer"]==p-1)
            producer,listener=Peer(),Peer()
            self.addCleanup(producer.close)
            self.addCleanup(listener.close)
            producer.connect_ticket(outgoing["ticket"])
            listener.connect_ticket(incoming["ticket"])
            endpoints.append((producer,listener))
        packet=bytes(range(256))*5+bytes(range(28))
        for sender,_ in endpoints:
            sender.send(BytesMessage(data=packet))
        for _,listener in endpoints:
            self.assertEqual(listener.read(BytesMessage).data,packet)
        room["phase"]="finished"
        for _,listener in endpoints:
            self.assertIsInstance(listener.read(CloseConnection),CloseConnection)

    async def test_old_room_and_finished_state_revoke_without_new_request(self):
        app,room=self.room("human")
        data=self.consent(app,room)
        with relay.LOCK:
            ref=relay.TICKETS[data[1]["peers"][0]["ticket"]][0]
        self.assertTrue(ref.live())
        app.carrom.SESSIONS[-4] = dict(room, id="replacement")
        self.assertFalse(ref.live())
        with self.assertRaises(live.Denied):
            self.request(app,room,1,"voice_invite")
        self.assertNotIn("call",room)


if __name__=="__main__":
    unittest.main()
