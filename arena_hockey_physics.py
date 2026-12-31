"""Small deterministic air-hockey world; authoritative at 120 fixed steps/sec."""
import math

W,H=1000,540
R=45
PUCK=24
GOAL_HALF=105
MID=W/2
MAX_PADDLE_SPEED=2400
MAX_PUCK_SPEED=2600
CONTACT=R+PUCK
SKIN=.035
TIME_EPS=1e-8
GOAL_LO=H/2-GOAL_HALF+PUCK
GOAL_HI=H/2+GOAL_HALF-PUCK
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
            "puck":[W/2,H/2,0.,0.],"score":[0,0],"hit":0,"contact":0,"round":0,"serve":.8}

def control(world,slot,x,y):
    if type(slot) is not int or not 0<=slot<world["size"] or not finite(x) or not finite(y):
        return False
    world["targets"][slot]=list(limit(slot,world["size"],x,y))
    return True

def cap(vx,vy,maximum):
    speed=math.hypot(vx,vy)
    return (vx*maximum/speed,vy*maximum/speed) if speed>maximum else (vx,vy)

def circle_time(rx,ry,rvx,rvy,remaining,radius=CONTACT):
    """Earliest intersection of two swept circles in relative coordinates.

    End-point overlap tests miss grazing collisions even when the substep is
    shorter than the combined radii. Solve the quadratic for the entry root.
    """
    c=rx*rx+ry*ry-radius*radius
    b=rx*rvx+ry*rvy
    if c<=1e-6:
        return 0. if b<-1e-6 else None
    a=rvx*rvx+rvy*rvy
    if b>=0 or a<1e-10:return None
    discriminant=b*b-a*c
    if discriminant<0:return None
    t=(-b-math.sqrt(max(0.,discriminant)))/a
    return max(0.,t) if -TIME_EPS<=t<=remaining+TIME_EPS else None


def mouth(y):
    return GOAL_LO<=y<=GOAL_HI


def legal(x,y):
    lo,hi=(-PUCK+SKIN,W+PUCK-SKIN) if mouth(y) else (PUCK,W-PUCK)
    return clamp(x,lo,hi),clamp(y,PUCK,H-PUCK)


def overlaps(x,y,pads,margin=CONTACT-SKIN):
    return any((x-px)**2+(y-py)**2<margin*margin for px,py,*_ in pads)


def repair(x,y,pads):
    """Resolve rare simultaneous rail/mallet or two-mallet pinches.

    Clamping a circle to a rail *after* separating it from a mallet can put it
    back inside that mallet. Pick the nearest legal non-overlapping point on
    the collision circle instead. This adjustment cannot award a score.
    """
    original=x,y
    x,y=legal(x,y)
    if not overlaps(x,y,pads):return x,y
    radius=CONTACT+SKIN*3
    candidates=[]
    for px,py,*_ in pads:
        dx,dy=x-px,y-py
        theta=math.atan2(dy,dx)
        # Exact primary normal first, then both directions around the circle.
        for i in range(64):
            a=theta+(i//2+1)*(1 if i%2 else -1)*math.tau/64 if i else theta
            xx,yy=legal(px+radius*math.cos(a),py+radius*math.sin(a))
            if not overlaps(xx,yy,pads):
                candidates.append(((xx-original[0])**2+(yy-original[1])**2,xx,yy))
    if not candidates:
        # A bounded emergency search for a multiple-paddle pinch. With at
        # most four mallets there is always free ice on this table.
        for xx in range(PUCK,W-PUCK+1,25):
            for yy in range(PUCK,H-PUCK+1,25):
                if not overlaps(xx,yy,pads):
                    candidates.append(((xx-original[0])**2+(yy-original[1])**2,xx,yy))
    return min(candidates)[1:] if candidates else (W/2,H/2)


def rail_events(x,y,vx,vy,remaining):
    """Continuous wall, goal-mouth and scoring-plane intersections."""
    events=[]
    def add(t,kind,axis=0,sign=0):
        if -TIME_EPS<=t<=remaining+TIME_EPS:
            events.append((max(0.,t),kind,axis,sign))
    if vy<0:add((PUCK-y)/vy,"wall",1,1)
    elif vy>0:add((H-PUCK-y)/vy,"wall",1,-1)
    if vx:
        sidewall=PUCK if vx<0 else W-PUCK
        t=(sidewall-x)/vx
        if -TIME_EPS<=t<=remaining+TIME_EPS and not mouth(y+vy*t):
            add(t,"wall",0,1 if vx<0 else -1)
        exitline=-PUCK if vx<0 else W+PUCK
        t=(exitline-x)/vx
        if -TIME_EPS<=t<=remaining+TIME_EPS and mouth(y+vy*t):
            add(t,"score",int(vx<0))
    # Open pockets have horizontal lips. A diagonal disc that is already in
    # the narrow throat cannot leak through the cabinet past those lips.
    if vy:
        t=((GOAL_LO if vy<0 else GOAL_HI)-y)/vy
        if -TIME_EPS<=t<=remaining+TIME_EPS:
            xx=x+vx*t
            if xx<PUCK-TIME_EPS or xx>W-PUCK+TIME_EPS:
                add(t,"wall",1,1 if vy<0 else -1)
    return events


def impact_velocity(vx,vy,pvx,pvy,nx,ny):
    rel=(vx-pvx)*nx+(vy-pvy)*ny
    if rel>=-1e-6:return vx,vy,0.
    impulse=-1.88*rel
    vx,vy=cap(vx+impulse*nx,vy+impulse*ny,MAX_PUCK_SPEED)
    # After limiting speed preserve at least the moving mallet's outward
    # normal speed. Otherwise a faster mallet can keep overtaking the puck.
    normal=vx*nx+vy*ny
    minimum=min(MAX_PUCK_SPEED,pvx*nx+pvy*ny+1.)
    if normal<minimum:
        tangent=clamp(-vx*ny+vy*nx,-math.sqrt(max(0.,MAX_PUCK_SPEED**2-minimum**2)),
                      math.sqrt(max(0.,MAX_PUCK_SPEED**2-minimum**2)))
        vx,vy=minimum*nx-tangent*ny,minimum*ny+tangent*nx
    return vx,vy,impulse


def step(world,dt=DT):
    """Authoritative continuous time-of-impact over each fixed 120Hz tick."""
    if dt<=0:return None
    served=world["serve"]>0
    motions=[]
    for slot,p in enumerate(world["paddles"]):
        startx,starty=p[:2]
        tx,ty=world["targets"][slot]
        vx,vy=cap((tx-startx)/dt,(ty-starty)/dt,MAX_PADDLE_SPEED)
        xx,yy=limit(slot,world["size"],startx+vx*dt,starty+vy*dt)
        vx,vy=(xx-startx)/dt,(yy-starty)/dt
        if served:
            # In the short centre serve pause, a mallet cannot cover the
            # stationary disc. It keeps its target and resumes at release.
            bx,by=world["puck"][:2]
            t=circle_time(bx-startx,by-starty,-vx,-vy,dt,CONTACT+SKIN)
            if t is not None:
                xx,yy=startx+vx*t,starty+vy*t
            dx,dy=xx-bx,yy-by
            distance=math.hypot(dx,dy)
            if distance<CONTACT+SKIN:
                nx,ny=(dx/distance,dy/distance) if distance>1e-8 else (-1. if side(slot)==0 else 1.,0.)
                xx,yy=limit(slot,world["size"],bx+nx*(CONTACT+SKIN),by+ny*(CONTACT+SKIN))
            vx,vy=(xx-startx)/dt,(yy-starty)/dt
        motions.append((startx,starty,vx,vy))
        p[:]=[xx,yy,vx,vy]
    if served:
        world["serve"]=max(0.,world["serve"]-dt)
        if world["serve"]==0:
            direction=1 if world["round"]%2==0 else -1
            world["puck"][2]=260*direction
            world["puck"][3]=90*(1 if world["round"]%3==0 else -1)
        return None
    x,y,vx,vy=world["puck"]
    initial=(x,y)
    x,y=repair(x,y,motions)
    if math.dist(initial,(x,y))>SKIN*2:world["contact"]=world.get("contact",0)+1
    elapsed=0.
    for _ in range(12):
        remaining=dt-elapsed
        if remaining<=TIME_EPS:break
        events=rail_events(x,y,vx,vy,remaining)
        for index,(px,py,pvx,pvy) in enumerate(motions):
            t=circle_time(x-px-pvx*elapsed,y-py-pvy*elapsed,vx-pvx,vy-pvy,remaining)
            if t is not None:events.append((t,"paddle",index,0))
        if not events:
            x+=vx*remaining;y+=vy*remaining
            break
        t,kind,index,sign=min(events,key=lambda event:(event[0],event[1]!="paddle"))
        x+=vx*t;y+=vy*t;elapsed+=t
        if kind=="score":
            world["score"][index]+=1
            world["round"]+=1
            world["puck"]=[MID,H/2,0.,0.]
            world["serve"]=.95;world["slow"]=0.
            world["contact"]=world.get("contact",0)+1
            # Immediately clear the centre of all mallets on a new serve.
            for slot,p in enumerate(world["paddles"]):
                dx,dy=p[0]-MID,p[1]-H/2
                distance=math.hypot(dx,dy)
                if distance<CONTACT+SKIN:
                    nx,ny=(dx/distance,dy/distance) if distance>1e-8 else (-1. if side(slot)==0 else 1.,0.)
                    p[:2]=limit(slot,world["size"],MID+nx*(CONTACT+SKIN),H/2+ny*(CONTACT+SKIN))
            return index
        if kind=="wall":
            if index==1:vy=sign*abs(vy)*.94;y+=sign*SKIN
            else:vx=sign*abs(vx)*.93;x+=sign*SKIN
            world["hit"]+=1;world["contact"]=world.get("contact",0)+1
        else:
            px,py,pvx,pvy=motions[index]
            px+=pvx*elapsed;py+=pvy*elapsed
            dx,dy=x-px,y-py
            distance=math.hypot(dx,dy)
            nx,ny=(dx/distance,dy/distance) if distance>1e-8 else (1.,0.)
            vx,vy,impulse=impact_velocity(vx,vy,pvx,pvy,nx,ny)
            x,y=px+nx*(CONTACT+SKIN),py+ny*(CONTACT+SKIN)
            if impulse>60:world["hit"]+=1
            world["contact"]=world.get("contact",0)+1
        # Prevent the rail clamp from reintroducing a mallet overlap.
        at_event=[(px+pvx*elapsed,py+pvy*elapsed) for px,py,pvx,pvy in motions]
        x,y=repair(x,y,at_event)
    # If a dense pinch used all event iterations, never advance the puck
    # unchecked. Project it into free ice relative to the final mallet positions.
    before=x,y
    x,y=repair(x,y,world["paddles"])
    if math.dist(before,(x,y))>SKIN*2:world["contact"]=world.get("contact",0)+1
    vx*=.9995;vy*=.9995
    if math.hypot(vx,vy)<18:
        world["slow"]=world.get("slow",0.)+dt
        if world["slow"]>2.5:
            x,y,vx,vy=MID,H/2,0.,0.;world["serve"]=.65;world["slow"]=0.
            world["contact"]=world.get("contact",0)+1
            # Same centre-clearance rule for an automatic stuck-disc restart.
            for slot,p in enumerate(world["paddles"]):
                dx,dy=p[0]-MID,p[1]-H/2
                distance=math.hypot(dx,dy)
                if distance<CONTACT+SKIN:
                    nx,ny=(dx/distance,dy/distance) if distance>1e-8 else (-1. if side(slot)==0 else 1.,0.)
                    p[:2]=limit(slot,world["size"],MID+nx*(CONTACT+SKIN),H/2+ny*(CONTACT+SKIN))
    else:world["slow"]=0.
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
                score=world["score"][:],hit=world["hit"],contact=world.get("contact",0),point=world["round"],
                serve=round(world["serve"],3),t=[[round(k,1) for k in target] for target in world["targets"]],slow=round(world.get("slow",0.),3))
