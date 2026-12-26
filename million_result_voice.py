"""Generate each player's quiz result privately in the same Gulf voice."""
import base64
from functools import lru_cache
import hashlib
import logging
import os
from pathlib import Path
from threading import Lock, Thread
import time
import unicodedata
from urllib.request import urlopen


log = logging.getLogger("groupbot.million.voice")
SOURCE = ("https://huggingface.co/Aziiizco/nabra-saudi-7m-sherpa-onnx/resolve/"
          "560f90822b83124c8f4d21e690256ef8117206ff/")
FILES = {
    "model.onnx": (33_000_000, "b2258051ea35d829e9ed0f4e2c522c9280cbf7c667310ad7433b358782edc932"),
    "tokens.txt": (3000, "edfe98c9dd03d52ed8bd8d3cd906e32983cccd4e53b3ebc38f0bd4911276549d"),
    "voices.bin": (700_000, "129d447a7c9bdce1d5b6cb5ecb789bbfd9f427b7775131a97dfa5638583b3b92"),
}
THOUSANDS = {5:"خمسة", 10:"عشرة", 15:"خمسة عشر", 20:"عشرين", 25:"خمسة وعشرين",
             30:"ثلاثين", 35:"خمسة وثلاثين", 40:"أربعين", 50:"خمسين"}
_INIT = Lock()
_RENDER = Lock()
_voice = None
_retry = 0.0

def phrase(name, correct, delta):
    name = unicodedata.normalize("NFKC", (name or "")[:100])
    name = "".join(c if c.isalpha() or c.isspace() else " " for c in name)
    name = " ".join(name.split())[:24].strip()
    who = f" يا {name}" if name else ""
    value = abs(delta)
    if value and value % 1000 == 0 and value // 1000 in THOUSANDS:
        # With three to ten, Arabic uses the plural "آلاف".
        amount = f"{THOUSANDS[value//1000]} {'آلاف' if value <= 10000 else 'ألف'} ريال"
        if correct and delta > 0:
            return f"ممتاز{who}. ربحت {amount}."
        if not correct and delta < 0:
            return f"للأسف{who}. خسرت {amount}."
    if correct:
        return f"ممتاز{who}. إجابة صحيحة."
    return f"للأسف{who}. ما توفقت في هالسؤال."

def _ensure_voice():
    global _voice, _retry
    if _voice is not None or not _INIT.acquire(blocking=False):
        return
    try:
        if time.monotonic() < _retry:
            return
        folder = Path(os.environ.get("QUIZ_RESULT_VOICE_MODEL", "/tmp/million-result-voice-v1"))
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        for name, (cap, digest) in FILES.items():
            dst = folder / name
            if dst.is_file() and dst.stat().st_size <= cap and hashlib.sha256(dst.read_bytes()).hexdigest() == digest:
                continue
            with urlopen(SOURCE + name, timeout=20) as res:
                data = res.read(cap + 1)
            if len(data) > cap or hashlib.sha256(data).hexdigest() != digest:
                raise ValueError("voice model checksum mismatch")
            tmp = dst.with_suffix(dst.suffix + ".part")
            tmp.write_bytes(data)
            tmp.replace(dst)
            del data
        from gulf_question_voice import GulfQuestionVoice
        _voice = GulfQuestionVoice(folder)
        log.info("Gulf result narrator ready")
    except Exception as exc:
        _retry = time.monotonic() + 75
        log.warning("Gulf result narrator unavailable (%s)", type(exc).__name__)
    finally:
        _INIT.release()

def warm():
    if _voice is None and not _INIT.locked() and time.monotonic() >= _retry:
        Thread(target=_ensure_voice, daemon=False, name="quiz-result-warm").start()

@lru_cache(maxsize=32)
def _render(text):
    wav = _voice.write(text)
    if not 800 < len(wav) <= 360_000:
        return None
    return base64.b64encode(wav).decode("ascii")

def audio(text):
    if _voice is None:
        warm()
        return None
    if not _RENDER.acquire(timeout=1.3):
        return None
    try:
        return _render(text)
    except Exception as exc:
        log.warning("Gulf result synthesis failed (%s)", type(exc).__name__)
        return None
    finally:
        _RENDER.release()
