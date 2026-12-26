"""Offline generation of the Million presenter; no TTS network runtime.

Usage: python build_quiz_arabic.py /path/to/nabra-saudi-7m-onnx-directory
Requires piper-tts, onnxruntime and lameenc locally. Produces versioned MP3 packs.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
import io
import json
import os
from pathlib import Path
import wave
import zipfile

from arcade_million_bank import GENERAL_LOOKUP
from gulf_question_voice import GulfQuestionVoice


VOICE=None


def init_worker(model):
    global VOICE
    try:
        allowed=sorted(os.sched_getaffinity(0))
        os.sched_setaffinity(0,{allowed[os.getpid()%len(allowed)]})
    except (AttributeError,OSError):
        pass
    VOICE=GulfQuestionVoice(model)


def make(row):
    import lameenc
    key,prompt=row
    encoded_wave=VOICE.write(prompt)
    with wave.open(io.BytesIO(encoded_wave)) as wav:
        rate=wav.getframerate()
        duration=wav.getnframes()/rate
        data=wav.readframes(wav.getnframes())
    if not .35<duration<21:
        raise ValueError(f"Unexpected clip duration ({duration:.2f}s): {key}")
    encoder=lameenc.Encoder()
    encoder.set_in_sample_rate(rate)
    encoder.set_channels(1)
    encoder.set_bit_rate(24)
    encoder.set_quality(5)
    mp3=bytes(encoder.encode(data))+bytes(encoder.flush())
    if len(mp3)<700:
        raise ValueError(f"Empty voice clip: {key}")
    return key,round(len(mp3)/3000+.04,3),mp3

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("model")
    parser.add_argument("--jobs",type=int,default=7)
    opt=parser.parse_args()
    out=Path(__file__).parent/"quiz_voice_gulf"
    out.mkdir(exist_ok=True)
    entries=sorted((key,item.prompt) for level in GENERAL_LOOKUP for key,item in level.items())
    manifest={}
    for old in out.glob("part-*.zip"):old.unlink()
    (out/"manifest.json").unlink(missing_ok=True)
    with ProcessPoolExecutor(max_workers=opt.jobs,initializer=init_worker,initargs=(opt.model,)) as workers:
        group=36
        for offset in range(0,len(entries),group):
            name=f"part-{offset//group:02d}.zip"
            with zipfile.ZipFile(out/name,"w",compression=zipfile.ZIP_STORED) as pack:
                for key,duration,mp3 in workers.map(make,entries[offset:offset+group],chunksize=2):
                    pack.writestr(f"{key}.mp3",mp3)
                    manifest[key]=[name,duration]
            print(f"Generated {len(manifest)}/{len(entries)}",flush=True)
    (out/"manifest.json").write_text(json.dumps(manifest,separators=(",",":"))+"\n")
    print(f"Arabic voice pack finished: {len(manifest)} clips",flush=True)


if __name__=="__main__":
    main()
