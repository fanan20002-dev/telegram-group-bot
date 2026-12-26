"""Group consent over the existing, per-pair arena audio transport."""
import asyncio
from itertools import combinations
import secrets
import time

import arena_voice as voice


class Mesh:
    def __init__(self, players, link_factory=voice.Link):
        self.pairs = {pair: link_factory() for pair in combinations(players, 2)}

    def live(self):
        return all(link.live() for link in self.pairs.values())

    def stop(self):
        for link in self.pairs.values():
            link.stop()

    def peers(self, uid, keys, positions, now):
        peers = []
        for pair, link in self.pairs.items():
            if uid in pair:
                side = pair.index(uid)
                peer = pair[1-side]
                link.leases[side] = now + voice.LEASE
                peers.append(dict(peer=positions[peer], ticket=link.tokens[side], key=keys[peer]))
        return peers


def update(room, uid, action, body, *, mesh_factory=Mesh, positions=None):
    now = time.monotonic()
    device = body.get("device")
    if not isinstance(device,str) or not voice.DEVICE.fullmatch(device):
        if action.startswith("voice_"):
            raise ValueError
        return None
    players = tuple(room["players"])
    call = room.get("call")
    if call and (call["players"] != players or (call["phase"] == "ring" and now >= call["until"])
                 or (call["phase"] == "talk" and not call["link"].live())):
        voice.end(room,"missed" if call["phase"]=="ring" else "ended")
        call = None
    if not call and action=="voice_end" and room.get("lastCall") and body.get("callId")==room["lastCall"][1]:
        action="state"
    if action == "voice_invite":
        if call or len(players)!=room["size"] or room.get("lastCall") and now-room["lastCall"][2]<4:
            raise ValueError
        call = dict(id=secrets.token_hex(16), phase="ring", caller=uid, players=players,
                    devices={uid:device}, keys={uid:voice.public_key(body)}, until=now+voice.RING_SECONDS)
        call["timer"] = asyncio.get_running_loop().call_later(voice.RING_SECONDS,voice._watch,room,call)
        room["call"] = call
    elif action.startswith("voice_"):
        if not call or body.get("callId")!=call["id"]:
            raise ValueError
        approved = uid in call["devices"]
        if approved and call["devices"][uid]!=device:
            raise ValueError
        if call["phase"]=="ring" and action=="voice_decline" and not approved:
            voice.end(room,"declined")
        elif call["phase"]=="ring" and action=="voice_accept" and not approved:
            call["keys"][uid] = voice.public_key(body)
            call["devices"][uid] = device
            if len(call["devices"]) == len(players):
                call["timer"].cancel()
                call.update(phase="talk",link=mesh_factory(players))
                call["timer"]=asyncio.get_running_loop().call_later(2,voice._watch,room,call)
        elif action=="voice_end" and approved:
            voice.end(room)
        else:
            raise ValueError
    call = room.get("call")
    if not call:
        if room.get("lastCall"):
            reason, old, at = room["lastCall"]
            return dict(phase="idle", reason=reason,id=old,wait=max(0,4-(now-at)))
        return dict(phase="idle", available=len(players)==room["size"])
    if uid in call["devices"] and call["devices"][uid]!=device:
        return dict(phase="elsewhere")
    if call["phase"]=="ring":
        return dict(phase="ring", id=call["id"],outgoing=uid in call["devices"],
                    left=max(0,round(call["until"]-now,1)), approved=len(call["devices"]), count=len(players))
    return dict(phase="talk", id=call["id"], peers=call["link"].peers(uid,call["keys"],room["players"] if positions is None else positions,now))
