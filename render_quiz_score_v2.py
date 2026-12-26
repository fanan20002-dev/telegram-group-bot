"""Original 'Second Hand' cue: a dry rhythmic competition underscore."""
from array import array
import math, random, subprocess, tempfile, wave
from pathlib import Path

SR=32000
BEAT=60/112
BAR=BEAT*4
SIZE=round(8*BAR*SR)
TAU=2*math.pi
rng=random.Random(741502)
data=array("f",[0])*SIZE


def write(t,d,fn):
    start=round(t*SR)
    for n in range(round(d*SR)):
        x=n/SR
        e=min(1,x/.005,(d-x)/.022)
        data[(start+n)%SIZE]+=e*fn(x)


def kick(t,strength=1):
    write(t,.29,lambda x:strength*.57*math.exp(-15*x)*math.sin(TAU*(48*x+49*(1-math.exp(-42*x))/42)))


def tom(t,key,strength):
    write(t,.19,lambda x:strength*math.exp(-19*x)*(math.sin(TAU*(key*x+31*(1-math.exp(-32*x))/32))+.21*math.sin(TAU*1.47*key*x)))


def snare(t,strength):
    last=0
    def wavelet(x):
        nonlocal last
        white=rng.uniform(-1,1);last+=(white-last)*.22
        return strength*math.exp(-28*x)*(.73*(white-last)+.27*math.sin(TAU*184*x))
    write(t,.16,wavelet)


def hat(t,strength):
    last=0
    def wavelet(x):
        nonlocal last
        white=rng.uniform(-1,1);high=white-last;last=white
        return strength*math.exp(-65*x)*(.54*high+.12*math.sin(TAU*2563*x))
    write(t,.062,wavelet)


def bass(t,n,amp):
    hz=440*2**((n-69)/12)
    write(t,.38,lambda x:amp*math.exp(-5.8*x)*(math.sin(TAU*hz*x)+.28*math.sin(TAU*2*hz*x)+.11*math.sin(TAU*3*hz*x)))


def chord(t,notes,amp):
    for j,n in enumerate(notes):
        hz=440*2**((n-69)/12)
        def tone(x,hz=hz,j=j):
            p=TAU*hz*x+j*.53
            return amp*math.exp(-7.1*x)*(math.sin(p+.64*math.exp(-10*x)*math.sin(2*p))+.13*math.sin(3*p))
        write(t+j*.009,.41,tone)


roots=(45,41,48,43,45,46,43,40)
hits=((57,60,67),(53,60,64),(55,60,67),(55,62,69),(57,64,67),(58,62,65),(55,60,65),(56,62,65))
for bar in range(8):
    t=bar*BAR
    for k in (0,1.5,2.75) if bar%2==0 else (0,1.75,2.5,3.5):
        kick(t+k*BEAT,1 if k==0 else .72)
        bass(t+k*BEAT+.022,roots[bar]+(12 if k>3 else 0),.22 if k==0 else .16)
    for k in (1,3):
        snare(t+k*BEAT,.39 if k==3 else .32)
    for j in range(8):
        hat(t+j*BEAT/2+.012*(j%2),.14 if j%2 else .095)
    for k in (0.75,2.25,3.5):
        if k!=3.5 or bar%2:chord(t+k*BEAT,hits[bar],.081 if k<2.5 else .065)
    for k,n in ((3.26,113),(3.68,148)) if bar in (1,3,7) else ((2.24,154),):
        tom(t+k*BEAT,n,.24)
    if bar in (3,7):
        for j in range(4):hat(t+(3.10+j*.20)*BEAT,.14+j*.025)

delay=round(SR*BEAT*.75)
pcm=array("h",(round(29000*math.tanh(1.03*(v+.075*data[(i-delay)%SIZE]))) for i,v in enumerate(data)))
out=Path(__file__).with_name("quiz_score_v2.mp3")
with tempfile.TemporaryDirectory() as d:
    tmp=Path(d)/"loop.wav"
    with wave.open(str(tmp),"wb") as f:
        f.setparams((1,2,SR,len(pcm),"NONE","not compressed"))
        f.writeframes(pcm.tobytes())
    subprocess.run(["ffmpeg","-y","-hide_banner","-loglevel","error","-i",str(tmp),"-c:a","libmp3lame","-b:a","56k","-metadata","title=Second Hand (original competition cue)",str(out)],check=True)
