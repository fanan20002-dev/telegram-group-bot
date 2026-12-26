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
