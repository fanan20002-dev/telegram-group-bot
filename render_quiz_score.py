"""Render the original cue 'Silent Grid' (20 seconds; Python + ffmpeg)."""
from array import array
from math import exp, pi, sin, tanh
from pathlib import Path
import random
import subprocess
import tempfile
import wave

RATE=32000
STEP=5/14          # 7 eighth-notes per bar; 84 quarter notes per minute
STEPS=56
TOTAL=round(STEPS*STEP*RATE)
TAU=2*pi
rng=random.Random(70142)
track=array("d",[0])*TOTAL
# Eight bespoke voicings and sparse offsets. No samples or reference tracks.
voicings=((50,57,64,66),(55,59,66,69),(47,54,61,64),(52,59,65,67),
          (48,55,62,69),(53,60,64,67),(46,53,60,62),(52,57,63,69))
flecks=((2,69),(9,72),(13,74),(19,68),(24,76),(29,71),(34,65),(41,73),(46,70),(52,67))


def put(start, seconds, note, amp, kind):
    first=round(start*RATE)
    f=440*2**((note-69)/12)
    phase=rng.random()*TAU
    for i in range(round(seconds*RATE)):
        t=i/RATE
        attack=min(1,t/(.065 if kind=="wash" else .013))
        fade=min(1,(seconds-t)/(.35 if kind=="wash" else .05))
        w=TAU*f*t
        if kind=="wash":
            tone=(sin(w+phase)*.62+sin(w*1.003+phase+1.3)*.23+sin(w*2+phase)*.11)
            shape=.86+.14*sin(TAU*.57*t+phase)
        elif kind=="bass":
            tone=sin(w)+.19*sin(2*w)+.061*sin(3*w)
            shape=exp(-4.1*t)
        elif kind=="wood":
            tone=sin(w+.46*exp(-16*t)*sin(2.72*w))+.17*sin(3.14*w+phase)
            shape=exp(-8.8*t)
        else:
            tone=sin(w+phase)+.29*sin(1.97*w+phase)*exp(-7*t)
            shape=exp(-4.4*t)
        track[(first+i)%TOTAL]+=amp*tone*attack*fade*shape


def brush(start,amp):
    first=round(start*RATE)
    low=0.0
    for i in range(round(.085*RATE)):
        t=i/RATE
        white=rng.random()*2-1
        low+=.18*(white-low)
        track[(first+i)%TOTAL]+=amp*(white-low)*min(1,t/.004)*exp(-38*t)


for bar, chord in enumerate(voicings):
    t=bar*7*STEP
    for j,note in enumerate(chord[1:]):
        put(t-.08+j*.17,7*STEP+.34,note,.055 if j<2 else .033,"wash")
    for i in (0,3,5) if bar%2==0 else (0,4,6):
        put(t+i*STEP,.69,chord[0],.23 if i==0 else .135,"bass")
    for j,i in enumerate((1,3,4,6) if bar%2==0 else (2,3,5,6)):
        put(t+i*STEP+.023,.39,chord[1+(bar+j)%3]+12,.09 if i==3 else .047,"wood")
    for i in (2,4,6):
        brush(t+i*STEP+.035,.06 if i==6 else .041)
for i,pitch in flecks:
    put(i*STEP+.11,.72,pitch,.052,"glass")
    put(i*STEP+.42,.54,pitch,.017,"glass")

out=Path(__file__).resolve().parent/"quiz_score_v1.mp3"
with tempfile.TemporaryDirectory() as folder:
    wav=Path(folder)/"score.wav"
    delay=round(.178*RATE)
    pcm=array("h",(round(25000*tanh(1.7*(sample+.145*track[(i-delay)%TOTAL]+.075*track[(i-2*delay)%TOTAL]))) for i,sample in enumerate(track)))
    with wave.open(str(wav),"wb") as audio:
        audio.setparams((1,2,RATE,len(pcm),"NONE","not compressed"))
        audio.writeframes(pcm.tobytes())
    subprocess.run(["ffmpeg","-hide_banner","-loglevel","error","-y","-i",str(wav),"-codec:a","libmp3lame","-b:a","48k","-metadata","title=Silent Grid (original quiz underscore)",str(out)],check=True)
