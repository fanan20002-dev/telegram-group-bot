"""Bounded, local Arabic speech for a scored XO result. Never sends names off-host."""
from array import array
import base64
import ctypes as c
import io
import functools
from pathlib import Path
import re
import threading
import unicodedata
import wave

_SAMPLE_LIMIT = 550000
_LOCK = threading.Lock()
_ENGINE = None
_CALLBACK = c.CFUNCTYPE(c.c_int, c.POINTER(c.c_short), c.c_int, c.c_void_p)
_PCM = bytearray()


@_CALLBACK
def _collect(samples, length, _events):
    if not samples or length <= 0:
        return 0
    if len(_PCM) + length * 2 > _SAMPLE_LIMIT * 2:
        return 1
    _PCM.extend(c.string_at(samples, length * 2))
    return 0


def result(winner, player_a, name=""):
    if winner is None:
        return {"outcome": "draw", "speech": "انتهت المباراة بالتعادل."}
    mean = unicodedata.normalize("NFKC", str(name)[:80])
    name = "".join(ch if unicodedata.category(ch)[0] in "LMN" else " " for ch in mean)
    name = re.sub(r"\s+", " ", name).strip()[:52].strip()
    if not any(ch.isalpha() for ch in name):
        name = "اللاعب إكس" if winner == player_a else "اللاعب أو"
    return {"outcome": "win", "speech": f"الفائز هو: {name}."}


def _engine():
    global _ENGINE
    if _ENGINE is not None:
        return _ENGINE
    from espeakng_loader import get_data_path, get_library_path
    lib = c.CDLL(get_library_path())
    lib.espeak_Initialize.argtypes = [c.c_int, c.c_int, c.c_char_p, c.c_int]
    lib.espeak_Initialize.restype = c.c_int
    lib.espeak_SetVoiceByName.argtypes = [c.c_char_p]
    lib.espeak_SetVoiceByName.restype = c.c_int
    lib.espeak_SetParameter.argtypes = [c.c_int,c.c_int,c.c_int]
    lib.espeak_SetParameter.restype = c.c_int
    lib.espeak_SetSynthCallback.argtypes = [_CALLBACK]
    lib.espeak_SetSynthCallback.restype = None
    lib.espeak_Synth.argtypes = [c.c_void_p, c.c_size_t, c.c_uint, c.c_int, c.c_uint, c.c_uint, c.c_void_p, c.c_void_p]
    lib.espeak_Synth.restype = c.c_int
    # Synchronous mode calls the in-process PCM collector from this thread.
    rate = lib.espeak_Initialize(2, 0, str(Path(get_data_path()).parent).encode(), 0x8000)
    if rate <= 0 or lib.espeak_SetVoiceByName(b"ar") != 0:
        raise RuntimeError("Arabic voice unavailable")
    lib.espeak_SetSynthCallback(_collect)
    _ENGINE = (lib, rate)
    return _ENGINE


def _speech(speech,compact=False):
    if not _LOCK.acquire(timeout=.8):
        return None
    try:
        lib, rate = _engine()
        lib.espeak_SetParameter(1,150 if compact else 175,0)
        source = c.create_string_buffer(speech.encode("utf-8"))
        _PCM.clear()
        error = lib.espeak_Synth(source, len(source), 0, 1, 0, 1, None, None)
        if error != 0 or len(_PCM) < rate // 10:
            return None
        # Quiz prompts are brief mono speech; half-rate eight-bit PCM keeps downloads small.
        source_width, payload = 2, _PCM
        if compact:
            samples=array("h")
            samples.frombytes(_PCM)
            payload=bytes((samples[i]+samples[i+1])//512+128 for i in range(0,len(samples)-1,2))
            rate//=2;source_width=1
        out=io.BytesIO()
        with wave.open(out,"wb") as wav:
            wav.setparams((1,source_width,rate,0,"NONE","not compressed"))
            wav.writeframes(payload)
        return (base64.b64encode(out.getvalue()).decode("ascii"),len(payload)/(rate*source_width))
    except (ImportError, OSError, RuntimeError, AttributeError):
        # The user can still hear local device speech if the server voice is unavailable.
        return None
    finally:
        _PCM.clear()
        _LOCK.release()



PRACTICE_PHRASES = {
    "win": "أَحْسَنْتَ، لَقَدْ فُزْتَ بِالْمُبَارَاةِ!",
    "loss": "فَازَ الْكُمْبِيُوتَرُ بِهَذِهِ الْمُبَارَاةِ.",
    "draw": "اِنْتَهَتِ الْمُبَارَاةُ بِالتَّعَادُلِ.",
}


@functools.lru_cache(maxsize=24)
def _bank_result_audio(speech):
    import bank_narrator
    wav=bank_narrator.audio(speech)
    if not wav:
        # Do not cache an unavailable model, or play the older robotic voice.
        raise LookupError
    return wav


def xo_wav(speech, fallback=None):
    try:
        return _bank_result_audio(speech)
    except (LookupError, OSError, RuntimeError, ValueError):
        if fallback and fallback!=speech:
            try:return _bank_result_audio(fallback)
            except (LookupError, OSError, RuntimeError, ValueError):pass
        return None


def xo_result_wav(announcement, fallback=None):
    speech=announcement["speech"]
    if announcement["outcome"]=="draw":
        return xo_wav(PRACTICE_PHRASES["draw"])
    from arena_bank import spoken_name
    label,named=speech.split(": ",1)
    name=spoken_name(named.removesuffix("."),fallback or "اللاعب الفائز")
    emergency=f"{label}: {fallback}." if fallback else None
    return xo_wav(f"{label}: {name}.",emergency)


def speech_wav(speech):
    clip=_speech(speech)
    return clip[0] if clip else None


def quiz_prompt(speech):
    # The text comes from the built-in question bank, not from player messages.
    return _speech(speech[:360],compact=True)
