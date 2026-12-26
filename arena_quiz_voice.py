"""Load the locally generated Arabic narration. No runtime model or paid API."""
import base64
from functools import lru_cache
import json
from pathlib import Path
import re
import zipfile

ROOT=Path(__file__).resolve().parent/"quiz_voice_gulf"


@lru_cache(maxsize=1)
def manifest():
    try:
        return json.loads((ROOT/"manifest.json").read_text(encoding="utf-8"))
    except (OSError,ValueError):
        return {}


@lru_cache(maxsize=24)
def load(key):
    if not isinstance(key,str) or not re.fullmatch(r"[0-9a-f]{20}",key):
        return None
    row=manifest().get(key)
    if not isinstance(row,list) or len(row)!=2:
        return None
    part, seconds=row
    if not isinstance(part,str) or not re.fullmatch(r"part-[0-9]{2}\.zip",part):
        return None
    if type(seconds) not in (int,float) or not .4<seconds<22:
        return None
    try:
        with zipfile.ZipFile(ROOT/part) as pack:
            info=pack.getinfo(f"{key}.mp3")
            if not 500<info.file_size<85000:
                return None
            track=pack.read(info)
    except (OSError,KeyError,zipfile.BadZipFile):
        return None
    return base64.b64encode(track).decode("ascii"),seconds


@lru_cache(maxsize=1)
def stake_recordings():
    try:
        raw=json.loads((ROOT/"stakes.json").read_text(encoding="utf-8"))
        return {int(k):(v[0],v[1]) for k,v in raw.items()
                if isinstance(v,list) and len(v)==2 and isinstance(v[0],str)
                and 0<len(v[0])<48000 and isinstance(v[1],(int,float)) and .4<v[1]<7}
    except (OSError,ValueError,TypeError,KeyError):
        return {}
