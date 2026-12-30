"""Small deterministic air-hockey world; authoritative at 120 fixed steps/sec."""
import math

W,H=1000,540
R=45
PUCK=24
GOAL_HALF=105
MID=W/2
MAX_PADDLE_SPEED=1700
MAX_PUCK_SPEED=2100
DT=1/120
TARGET=7

def clamp(v,lo,hi):
    return max(lo,min(v,hi))

def finite(v):
    return type(v) in (int,float) and math.isfinite(v)

def side(slot):
    return slot%2

def bounds(slot,size):
    """Two independent zones per team in doubles, never overlapping center."""
    lo,hi=(R,MID-R) if side(slot)==0 else (MID+R,W-R)
    a,b=R,H-R
    if size==4:
        a,b=(R,H/2-R) if slot<2 else (H/2+R,H-R)
    return lo,hi,a,b

def limit(slot,size,x,y):
    lo,hi,a,b=bounds(slot,size)
    return clamp(x,lo,hi),clamp(y,a,b)

def new(size):
    slots=range(size)
    paddles=[]
    for slot in slots:
        x,y=(W*.18 if side(slot)==0 else W*.82), (H/2 if size==2 else H*(.25 if slot<2 else .75))
        paddles.append([x,y,0.,0.])
    return {"size":size,"paddles":paddles,"targets":[p[:2] for p in paddles],
            "puck":[W/2,H/2,0.,0.],"score":[0,0],"hit":0,"round":0,"serve":.8}

def control(world,slot,x,y):
    if type(slot) is not int or not 0<=slot<world["size"] or not finite(x) or not finite(y):
        return False
    world["targets"][slot]=list(limit(slot,world["size"],x,y))
    return True

def cap(vx,vy,maximum):
    speed=math.hypot(vx,vy)
    return (vx*maximum/speed,vy*maximum/speed) if speed>maximum else (vx,vy)

def step(world,dt=DT):
    """Collision substeps are small compared with puck diameter; avoid tunneling."""
    for slot,p in enumerate(world["paddles"]):
        tx,ty=world["targets"][slot]
        vx,vy=cap((tx-p[0])/dt,(ty-p[1])/dt,MAX_PADDLE_SPEED)
        p[0],p[1]=limit(slot,world["size"],p[0]+vx*dt,p[1]+vy*dt)
        p[2],p[3]=vx,vy
    if world["serve"]>0:
        world["serve"]=max(0.,world["serve"]-dt)
        if world["serve"]==0:
            direction=1 if world["round"]%2==0 else -1
            world["puck"][2]=260*direction
            world["puck"][3]=90*(1 if world["round"]%3==0 else -1)
        return None
    x,y,vx,vy=world["puck"]
    x+=vx*dt;y+=vy*dt
    for px,py,pvx,pvy in world["paddles"]:
        dx,dy=x-px,y-py
        dist=math.hypot(dx,dy)
        if dist<PUCK+R:
            nx,ny=(dx/dist,dy/dist) if dist>1e-6 else (1.,0.)
            x,y=px+nx*(PUCK+R+.05),py+ny*(PUCK+R+.05)
            rel=(vx-pvx)*nx+(vy-pvy)*ny
            if rel<0:
                impulse=-1.88*rel
                vx,vy=vx+impulse*nx,vy+impulse*ny
                vx,vy=cap(vx,vy,MAX_PUCK_SPEED)
                if impulse>60:world["hit"]+=1
    if y<PUCK:
        y=PUCK
        if vy<0:vy=-vy*.94;world["hit"]+=1
    elif y>H-PUCK:
        y=H-PUCK
        if vy>0:vy=-vy*.94;world["hit"]+=1
    goal=abs(y-H/2)<=GOAL_HALF-PUCK
    if goal and (x<-PUCK or x>W+PUCK):
        scored=int(x<0)
        world["score"][scored]+=1
        world["round"]+=1
        world["puck"]=[MID,H/2,0.,0.]
        world["serve"]=.95
        return scored
    if not goal:
        if x<PUCK:
            x=PUCK
            if vx<0:vx=-vx*.93;world["hit"]+=1
        elif x>W-PUCK:
            x=W-PUCK
            if vx>0:vx=-vx*.93;world["hit"]+=1
    # Uniform tiny friction preserves the fast rebound. A stuck disc serves
    # anew rather than allowing indefinite deadlock behind the mid-line.
    vx*=.9995;vy*=.9995
    if math.hypot(vx,vy)<18:
        world["slow"]=world.get("slow",0.)+dt
        if world["slow"]>2.5:
            x,y,vx,vy=MID,H/2,0.,0.;world["serve"]=.65;world["slow"]=0.
    else:
        world["slow"]=0.
    world["puck"]=[x,y,vx,vy]
    return None

def computer(world,level=4):
    x,y,vx,vy=world["puck"]
    # Predict incoming disc but limit reaction speed by level, no teleporting.
    slot=1;p=world["paddles"][slot]
    aggressive=x>MID+50
    tx=clamp(x+48,MID+R,W-100) if aggressive else W-155
    ty=clamp(y+vy*.08,R,H-R) if x>MID-100 or vx>100 else H/2
    reach=6+level*4
    dx,dy=cap(tx-p[0],ty-p[1],reach)
    control(world,slot,p[0]+dx,p[1]+dy)

def compact(world):
    return dict(p=[round(k,1) for k in world["puck"]],
                m=[[round(k,1) for k in u] for u in world["paddles"]],
                score=world["score"][:],hit=world["hit"],point=world["round"],
                serve=round(world["serve"],2))
