"""Shared rules and language for an initial real-time group invitation."""
import time

GROUP_WAIT_SECONDS = 120
WAITING_TITLE = "بانتظار اللاعبين"


def duration(room, private):
    return GROUP_WAIT_SECONDS if room["cid"] < 0 else private


def remaining(room):
    """Rearm a new revision without granting a fresh waiting window."""
    return max(0, room.get("deadline", 0) - time.monotonic())


def expired(room):
    return room["cid"] < 0 and remaining(room) <= 0
