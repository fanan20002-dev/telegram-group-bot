"""Explicit, per-seat microphone consent for completed Carrom rosters."""
import arena_color_voice as consent
import arena_voice as relay
import arcade_live as live

PHASES = frozenset(("ready", "simulating", "rolling", "paused", "between","playing"))
MODES = {"human": 2, "doubles": 4}


def roster(s):
    """Read-only snapshot safe to use in relaying socket threads."""
    if "ended" in s or s.get("phase") not in PHASES:
        return ()
    size = s.get("size",0) if s.get("kind")=="ludo" and s.get("mode")=="human" and s.get("size") in (2,3,4) and not s.get("world",{}).get("forfeits") else MODES.get(s.get("mode"),0) if s.get("kind")!="ludo" else 0
    if not size or size != s.get("size"):
        return ()
    players = tuple(s.get("players", {}))
    seats = s.get("seats", {}).copy()
    departed = s.get("departed", ())
    if len(players) != size or any(type(p) is not int or p <= 0 or p in departed or p not in seats for p in players):
        return ()
    entries = tuple(sorted((p, seats[p]) for p in players))
    if set(seat for _, seat in entries) != (({0, 1} if s.get("kind")=="hockey" else {0, 2}) if size == 2 else {0,1,2} if size==3 else {0, 1, 2, 3}):
        return ()
    return entries


class SeatedLink(relay.Link):
    """The shared server relays ciphertext, never guest/spectator audio.

    Check the current match and complete original seat mapping on both reads
    and writes. Query no application database from the socket threads.
    """
    def __init__(self, room, seats, owner):
        self.room = room
        self.seats = seats
        self.owner = owner
        super().__init__()

    def live(self):
        return (self.owner.get(self.room["cid"]) is self.room
                and roster(self.room) == self.seats and super().live())


def end(s):
    relay.end(s)


def update(A, s, uid, action, body, *, engine=None):
    """No ticket, call state or peer list for any unseated user."""
    snapshot = roster(s)
    seats = dict(snapshot)
    owner = (engine or A.carrom).SESSIONS
    available = bool(snapshot) and owner.get(s["cid"]) is s and A.enabled(s["cid"])
    if not available:
        end(s)
    elif s.get("call") and tuple(s["players"]) != s["call"]["players"]:
        end(s)
    if not available or uid not in seats:
        if action.startswith("voice_"):
            raise live.Denied("المحادثة الصوتية للاعبين الجالسين فقط بعد بدء المباراة.")
        return None
    # Read-only requests without a device can learn whether they may ring,
    # but cannot obtain consent state, public keys, or relay tickets.
    if action == "state" and not body.get("device"):
        return {"phase": "idle", "available": True}
    try:
        result = consent.update(
            s, uid, action, body, positions=seats,
            mesh_factory=lambda players: consent.Mesh(
                players, link_factory=lambda: SeatedLink(s, snapshot, owner)),
        )
    except (ValueError, TypeError):
        raise live.Denied("تغيّرت حالة المحادثة الصوتية. حدّث المباراة وحاول مرة أخرى.") from None
    if result and result["phase"] == "idle":
        result["available"] = True
    return result
