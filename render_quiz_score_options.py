"""Render two original alternative competition loops; no samples."""
from array import array
from math import sin,exp,pi,tanh
from pathlib import Path
import random,subprocess,tempfile,wave

SR=32000
TAU=2*pi


def render(name,bpm,fast):
    step=60/bpm/4
    size=round(8*16*step*SR)
    mix=array("f",[0])*size
    rng=random.Random(2849 if fast else 10972)

    def tone(offset,duration,amp,shape):
        start=round(offset*step*SR)
        for i in range(round(duration*SR)):
            t=i/SR
            e=min(1,t/.006,(duration-t)/.018)
            mix[(start+i)%size]+=e*amp*shape(t)

    def punch(offset,weight):
        tone(offset,.25,weight,lambda t:exp(-14*t)*sin(TAU*(48*t+2.15*(1-exp(-26*t)))))

    def tick(offset,amp,bell=False):
        old=0
        def value(t):
            nonlocal old
            white=rng.uniform(-1,1)
            high=white-old*.83
            old=white
            return exp(-(42 if bell else 81)*t)*(.52*high+.24*sin(TAU*(2420 if fast else 1570)*t)+.18*sin(TAU*3070*t))
        tone(offset,.085 if bell else .047,amp,value)

    def note(offset,pitch,amp,kind="bass"):
        f=440*2**((pitch-69)/12)
        if kind=="pad":
            tone(offset,.84,amp,lambda t:exp(-2.45*t)*(sin(TAU*f*t)+.17*sin(TAU*f*1.006*t)+.20*sin(TAU*2*f*t)))
        elif kind=="wood":
            tone(offset,.25,amp,lambda t:exp(-13*t)*(sin(TAU*f*t)+.35*sin(TAU*2.71*f*t)))
        else:
            tone(offset,.35,amp,lambda t:exp(-5.3*t)*(sin(TAU*f*t)+.26*sin(TAU*2*f*t)+.08*sin(TAU*3*f*t)))

    roots=(40,47,43,45,40,48,45,46) if fast else (45,41,48,43,45,42,47,40)
    voicings=((59,64,67),(57,64,69),(60,67,71),(62,65,70),(59,67,71),(57,64,69),(60,63,69),(62,66,71)) if fast else (
        (57,64,67),(53,60,64),(55,62,69),(55,60,65),(58,62,67),(54,61,65),(57,62,66),(56,62,68))
    for i,root in enumerate(roots):
        row=i*16
        if fast:
            for c in (0,6,9,13):
                punch(row+c,.48 if c==0 else .32)
                note(row+c+.10,root+(12 if c==13 else 0),.21)
            for c in (2,4,7,8,10,12,14,15):
                tick(row+c+.04,.17 if c in (4,12) else .11,c in (4,12))
            for c in (3,7,10,15):
                note(row+c,voicings[i][c%3]+12,.155,kind="wood")
            for c in (0,8):
                for p in voicings[i]:
                    note(row+c,p,.035,"pad")
        else:
            for c in (0,7,12) if i%2==0 else (0,5,11):
                punch(row+c,.46 if c==0 else .28)
                note(row+c+.14,root,.23)
            for c in (0,2,4,6,8,10,12,14):
                tick(row+c,.117 if c%8==0 else .08,c%8==0)
            for c in (3,11):
                for j,p in enumerate(voicings[i]):
                    note(row+c+j*.15,p,.065,"pad")
            if i in (1,3,5,7):
                note(row+14,voicings[i][-1]+12,.13,"wood")
                tick(row+15,.15,True)
    dly=round(step*3*SR)
    out=array("h",(round(29000*tanh(v+.07*mix[(i-dly)%size])) for i,v in enumerate(mix)))
    path=Path(__file__).with_name(f"{name}.mp3")
    with tempfile.TemporaryDirectory() as d:
        tmp=Path(d)/"loop.wav"
        with wave.open(str(tmp),"wb") as f:
            f.setparams((1,2,SR,0,"NONE","not compressed"))
            f.writeframes(out.tobytes())
        subprocess.run(["ffmpeg","-y","-hide_banner","-loglevel","error","-i",str(tmp),"-c:a","libmp3lame","-b:a","56k","-metadata",f"title={name}",str(path)],check=True)


if __name__=="__main__":
    render("quiz_score_drama_v1",92,False)
    render("quiz_score_race_v1",132,True)
