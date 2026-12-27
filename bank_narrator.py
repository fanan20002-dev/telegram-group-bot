"""Local voice 1 (am6) of Tiny Voca Arabic v2.1, selected for Question Bank."""
import base64
from concurrent.futures import ThreadPoolExecutor
import functools
import hashlib
import io
import json
import logging
import os
from pathlib import Path
import re
import threading
import time
import unicodedata
from urllib.request import urlopen
import wave

from bank_voice_vendor import arabic_frontend as frontend

log=logging.getLogger("groupbot.bank_voice")
MODEL_FILES={
    "voice.onnx":(
        "https://huggingface.co/oddadmix/tiny-voca-arabic-v2.1/resolve/4f367b2/onnx/model.onnx",
        "5e4d26c9188345142080dd84f1382678e8ec066798bdf36607a42ad23ab2d1ca", 22_000_000),
    "diacritics.onnx":(
        "https://huggingface.co/ichkil/ichkil/resolve/v0.3.0/model.onnx",
        "9779e1aca89cebc77a9b92037b7d700c422cdf6c3774d4883f4652f641f3f705",23_000_000),
    "diacritics.json":(
        "https://huggingface.co/ichkil/ichkil/resolve/v0.3.0/config.json",
        "3d2621240e612d86cc483edeb84340f681b626b52eb992435e61b43e2b26731d", 32_000),
}
SPEAKER=1  # am6; identical speaker and reading rate to preview 02.
SPEED=.93
RATE=24_000
HOP=256
TIMEOUT=30
SYMBOLS=("<pad>","<bos>","<eos>","<sp>","<unk>",",",".","?","!",";",":","…")+tuple(frontend.CONSONANTS)+tuple(frontend.VOWELS)
TOKENS={symbol:i for i,symbol in enumerate(SYMBOLS)}
PUNCT={"،":",","؟":"?","؛":";","^":"<bos>","$":"<eos>"," ":"<sp>"}
DIACRITICS=("","","َ","ُ","ِ","ْ","ّ","َّ","ُّ","ِّ","ً","ٌ","ٍ","ًّ","ٌّ","ٍّ")
MARKS=frozenset("ًٌٍَُِّْٰ")
NORMALIZE=str.maketrans({"ٱ":"ا","ی":"ي","ک":"ك","ہ":"ه","ـ":None,"\u200b":None,"\u200c":None,"\u200d":None,"\ufeff":None})
ARABIC=re.compile(r"[ء-غف-ي]")
READY_SAMPLE="مَا اسْمُ النَّهْرِ الَّذِي يَمُرُّ بِمَدِينَةِ الْقَاهِرَةِ؟"
STATE=None
NEXT_RETRY=0.0
INIT_LOCK=threading.Lock()
VOICE_LOCK=threading.Lock()


def _models_root():
    configured=os.environ.get("BANK_NARRATOR_CACHE")
    default=("/var/data/bank-narrator-v1" if Path("/var/data").is_dir() and os.access("/var/data",os.W_OK)
             else "/tmp/bank-narrator-v1")
    return Path(configured or default)


def _verified_file(root,name):
    url,digest,limit=MODEL_FILES[name]
    path=root/name
    if path.is_file() and path.stat().st_size<=limit:
        with path.open("rb") as f:
            if hashlib.file_digest(f,"sha256").hexdigest()==digest:return path
    partial=path.with_name(f"{name}.{os.getpid()}.part")
    try:
        if partial.exists():partial.unlink()
        h=hashlib.sha256()
        size=0
        with urlopen(url,timeout=TIMEOUT) as response, partial.open("xb") as f:
            while data:=response.read(128*1024):
                size+=len(data)
                if size>limit:raise ValueError("narration model too large")
                h.update(data);f.write(data)
        if h.hexdigest()!=digest:raise ValueError("narration model checksum mismatch")
        partial.replace(path)
        return path
    finally:
        partial.unlink(missing_ok=True)


def _labels(value):
    value=unicodedata.normalize("NFKC",value).translate(NORMALIZE)
    value=" ".join(value.split())
    chars=[]; marked=[]
    for char in value:
        if char in MARKS:
            if marked:marked[-1]+=char
        elif unicodedata.category(char)[0]!="M":
            chars.append(char);marked.append("")
    return chars,marked


def _vowel(np,session,vocab,phrase):
    chars,known=_labels(phrase)
    if not chars:return ""
    inputs=np.array([[vocab.get(c,1) for c in chars]],dtype=np.int64)
    predicted=session.run(["logits"],{"input_ids":inputs})[0].argmax(axis=-1).reshape(-1)
    return "".join(c+(known[i] or DIACRITICS[int(predicted[i])]) if ARABIC.fullmatch(c) else c
                   for i,c in enumerate(chars))


def phonemes(np,session,vocab,phrase):
    phrase=frontend.normalize(phrase)
    parts=frontend.split_phrases(phrase)
    marks=[_vowel(np,session,vocab,p) for p,_ in parts]
    computed=frontend.phonemize(phrase,marks)
    tokens=[];stress=[]
    for unit in computed.phones:
        label=PUNCT.get(unit.p,unit.p)
        if label not in TOKENS:continue
        if label in ",.?!;:…":
            if tokens and tokens[-1]==TOKENS["<sp>"]:tokens.pop();stress.pop()
        tokens.append(TOKENS[label]);stress.append(unit.stress)
    if not 4<len(tokens)<440:raise ValueError("Narration token count outside supported range")
    return tokens,stress


def _synthesize(state,value):
    np,sound,diac,vocab=state
    tokens,stress=phonemes(np,diac,vocab,value)
    single=lambda val:np.array([val],dtype=np.float32)
    raw,durations=sound.run(None,{"tokens":np.array([tokens],dtype=np.int64),
                                 "stress":np.array([stress],dtype=np.int64),
                                 "voice":np.array([SPEAKER],dtype=np.int64),
                                 "speed":single(SPEED),"pitch_shift":single(0),"pitch_range":single(1)})
    signal=raw[0].reshape(-1)
    signal=signal[:min(signal.size,int(durations.sum())*HOP)]
    if not RATE//4<signal.size<=RATE*19 or not np.isfinite(signal).all():raise ValueError("Invalid narration length")
    peak=float(np.max(np.abs(signal)))
    if peak<.01:raise ValueError("Empty narration")
    samples=np.concatenate((np.zeros(RATE//20),signal/peak*.8,np.zeros(RATE//16)))
    data=io.BytesIO()
    with wave.open(data,"wb") as out:
        out.setparams((1,2,RATE,0,"NONE","not compressed"))
        out.writeframes((samples*32767).astype("<i2").tobytes())
    return base64.b64encode(data.getvalue()).decode("ascii"),samples.size/RATE


def _initialize():
    global STATE,NEXT_RETRY
    # Lock is acquired by warm before scheduling, so duplicate lobby requests do not spawn workers.
    try:
        root=_models_root()
        root.mkdir(mode=0o700,parents=True,exist_ok=True)
        with ThreadPoolExecutor(max_workers=3) as workers:
            sound,diac,config=workers.map(lambda name:_verified_file(root,name),MODEL_FILES)
        import numpy as np
        import onnxruntime as ort
        opts=ort.SessionOptions()
        opts.intra_op_num_threads=1
        opts.inter_op_num_threads=1
        opts.enable_cpu_mem_arena=False
        opts.enable_mem_pattern=False
        vocab=json.loads(config.read_text(encoding="utf-8"))["sym2id"]
        candidate=(np,ort.InferenceSession(str(sound),sess_options=opts,providers=["CPUExecutionProvider"]),
                      ort.InferenceSession(str(diac),sess_options=opts,providers=["CPUExecutionProvider"]),vocab)
        _synthesize(candidate,READY_SAMPLE)
        STATE=candidate
        log.info("Question Bank calm MSA narrator ready (am6)")
    except Exception as exc:
        NEXT_RETRY=time.monotonic()+35
        log.warning("Question Bank narrator unavailable (%s)",type(exc).__name__)
    finally:
        INIT_LOCK.release()


def ready():
    return STATE is not None


def warm():
    if ready() or time.monotonic()<NEXT_RETRY or not INIT_LOCK.acquire(blocking=False):return
    try:
        threading.Thread(target=_initialize,daemon=True,name="bank-narrator-warm").start()
    except RuntimeError:
        INIT_LOCK.release()


# Bound retained base64 WAV data; keep only recent/repeated prompts.
@functools.lru_cache(maxsize=6)
def _clip(value):
    return _synthesize(STATE,value)


def clip(value):
    if not ready():
        warm()
        return None
    if not isinstance(value,str) or not 1<len(value)<=330:return None
    if not VOICE_LOCK.acquire(timeout=2.5):return None
    try:return _clip(value)
    except (ValueError,RuntimeError):
        log.warning("Question Bank narration could not produce a clip")
        return None
    finally:VOICE_LOCK.release()


def audio(value):
    prepared=clip(value)
    return prepared[0] if prepared else None
