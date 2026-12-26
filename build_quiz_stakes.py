"""Render the Gulf announcer's short amount cues using the pinned result voice."""
import argparse
import base64
import io
import json
from pathlib import Path
import subprocess
import wave

from gulf_question_voice import GulfQuestionVoice
from million_balance import TARGETS
from million_result_voice import THOUSANDS

def main():
    p=argparse.ArgumentParser()
    p.add_argument("model",type=Path)
    voice=GulfQuestionVoice(p.parse_args().model)
    out={}
    for amount in sorted({b-a for a,b in zip(TARGETS,TARGETS[1:])}):
        text="هذا سؤال تأهيلي، بدون زيادة في الرصيد." if not amount else f"السؤال على {THOUSANDS[amount//1000]} ألف ريال."
        wav=voice.write(text)
        with wave.open(io.BytesIO(wav)) as w:
            duration=w.getnframes()/w.getframerate()
        mp3=subprocess.run(["ffmpeg","-v","error","-f","wav","-i","pipe:0","-ac","1","-b:a","24k","-f","mp3","pipe:1"],input=wav,stdout=subprocess.PIPE,check=True).stdout
        out[str(amount)]=[base64.b64encode(mp3).decode("ascii"),round(duration+.09,3)]
        print(amount,round(duration,2),text)
    target=Path(__file__).resolve().parent/"quiz_voice_gulf"/"stakes.json"
    target.write_text(json.dumps(out,separators=(",",":"))+"\n",encoding="utf-8")

if __name__=="__main__":
    main()
