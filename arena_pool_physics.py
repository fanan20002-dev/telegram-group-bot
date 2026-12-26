"""Deterministic 2D eight-ball simulation. Browser inputs describe a shot only."""
from math import asin, atan2, cos, hypot, pi as PI, sin, isfinite
from random import Random

WIDTH,HEIGHT,R=840,420,9.6
HEAD=WIDTH/4
POCKETS=((6,6),(WIDTH/2,3),(WIDTH-6,6),(6,HEIGHT-6),(WIDTH/2,HEIGHT-3),(WIDTH-6,HEIGHT-6))
DT=1/220
MAX_STEPS=1760
FRAME_EVERY=18
MIN_POWER=.08

def stripe(n):
    return ("solids" if 1<=n<=7 else "stripes" if 9<=n<=15 else None)

def rack(seed):
    rng=Random(seed)
    one=rng.choice(range(1,8));two=rng.choice(range(9,16))
    numbers=[n for n in range(1,16) if n not in (one,two,8)]
    rng.shuffle(numbers)
    for i,n in ((4,8),(10,one),(14,two)):numbers.insert(i,n)
    balls={0:[HEAD*.70,HEIGHT*.5]}
    j=0
    for row in range(5):
        for col in range(row+1):
            balls[numbers[j]]=[WIDTH*.71+row*R*1.747,HEIGHT*.5+(2*col-row)*(R+.07)]
            j+=1
    return balls

def pos_ok(balls,x,y,kitchen=False):
    return (R<=x<= (HEAD if kitchen else WIDTH-R) and R<=y<=HEIGHT-R
            and all(hypot(x-u,y-v)>23 for u,v in POCKETS)
            and all(n==0 or hypot(x-u,y-v)>2*R+.16 for n,(u,v) in balls.items()))

def free_position(balls,kitchen=False):
    for x in (HEAD*.70,HEAD*.50,HEAD*.90,WIDTH*.30,WIDTH*.54,WIDTH*.72,WIDTH*.88):
        for y in (HEIGHT/2,HEIGHT*.30,HEIGHT*.70,HEIGHT*.14,HEIGHT*.86):
            if pos_ok(balls,x,y,kitchen):return [x,y]
    for ix in range(1,int(WIDTH//24)):
        for iy in range(1,int(HEIGHT//24)):
            if pos_ok(balls,24*ix,24*iy,kitchen):return [24*ix,24*iy]
    return [HEAD*.70,HEIGHT*.50]

def spot_eight(balls):
    for i in range(15):
        for direction in (1,-1):
            x=WIDTH*.71+direction*i*.5*R
            if R<=x<=WIDTH-R and all(hypot(x-a,HEIGHT*.5-b)>2*R+.1 for a,b in balls.values()):
                balls[8]=[x,HEIGHT*.5]
                return
    balls[8]=free_position(balls)

def frame(balls):
    return [[n,round(co[0],1),round(co[1],1)] for n,co in sorted(balls.items())]

def simulate(balls,angle,power):
    if (not isinstance(angle,(float,int)) or not isinstance(power,(float,int))
            or not isfinite(angle) or not isfinite(power) or not MIN_POWER<=power<=1 or 0 not in balls):
        raise ValueError("shot input")
    # x,y,vx,vy; sorted ordering also makes tied contacts reproducible.
    active={n:[*balls[n],0.,0.] for n in sorted(balls)}
    active[0][2:]=[(110+900*power)*cos(angle),(110+900*power)*sin(angle)]
    first=None;potted=[];rails=set();any_rail=False;events=[];frames=[frame(balls)]
    min_d=2*R;min_d2=min_d**2;last_impact=-35;quiet=0
    for step in range(1,MAX_STEPS+1):
        for n,b in tuple(active.items()):
            b[0]+=b[2]*DT;b[1]+=b[3]*DT
            pocket=next((i for i,(x,y) in enumerate(POCKETS)
                         if (b[0]-x)**2+(b[1]-y)**2<(21 if i not in (1,4) else 17.8)**2),None)
            if pocket is not None:
                potted.append((n,pocket));active.pop(n)
                events.append([step*DT,"pocket",n])
                continue
            wall=False
            for j,maxval in ((0,WIDTH),(1,HEIGHT)):
                if b[j]<R or b[j]>maxval-R:
                    b[j]=min(maxval-R,max(R,b[j]))
                    if (b[j]<=R and b[j+2]<0) or (b[j]>=maxval-R and b[j+2]>0):
                        b[j+2]*=-.79; b[3-j]*=.965; wall=True
            if wall and first is not None:
                any_rail=True
                if n:rails.add(n)
        keys=list(active)
        for i,n in enumerate(keys):
            a=active[n]
            for m in keys[i+1:]:
                b=active[m]
                dx,dy=b[0]-a[0],b[1]-a[1]; ds=dx*dx+dy*dy
                if ds>=min_d2:continue
                d=ds**.5;vx,vy=(dx/d,dy/d) if d>1e-6 else (1.,0.)
                separation=(min_d-d)*.5+.002
                a[0]-=separation*vx;a[1]-=separation*vy
                b[0]+=separation*vx;b[1]+=separation*vy
                closing=(a[2]-b[2])*vx+(a[3]-b[3])*vy
                if closing<=0:continue
                if n==0 and first is None and closing>0.05:first=m
                impulse=closing*.968
                a[2]-=impulse*vx;a[3]-=impulse*vy
                b[2]+=impulse*vx;b[3]+=impulse*vy
                if closing>36 and step-last_impact>=13 and len(events)<75:
                    events.append([step*DT,"hit",min(1,closing/550)]);last_impact=step
        moving=False
        for b in active.values():
            speed=hypot(b[2],b[3])
            if speed<=6:
                b[2]=b[3]=0.
            else:
                factor=max(0.,(speed-143*DT)/speed)
                b[2]*=factor;b[3]*=factor;moving=True
        if step%FRAME_EVERY==0:frames.append(frame({n:b[:2] for n,b in active.items()}))
        quiet=0 if moving else quiet+1
        if quiet>=7:break
    result={n:[round(x,2),round(y,2)] for n,(x,y,_,_) in active.items()}
    frames.append(frame(result))
    duration=max(.28,(len(frames)-1)*FRAME_EVERY*DT/1.26)
    return {"balls":result,"first":first,"potted":potted,"rails":sorted(rails),"rail":any_rail,
            "frames":frames,"events":[[round(t/1.26,3),typ,val] for t,typ,val in events],"duration":round(duration,3)}

def turn_rules(before,shot,group,breaking,called_ball=None,called_pocket=None):
    potted=shot["potted"];pocket_by_ball=dict(potted)
    first=shot["first"]
    left_of_group=any(stripe(n)==group for n in before if n) if group else False
    if breaking:
        # The digital table automatically chooses a rerack rather than prompting
        # for the incoming player's optional administrative choice.
        objects=[n for n,_ in potted if n]
        if first is None or (not objects and len(shot["rails"])<4):
            return {"keep":False,"foul":True,"rerack":True,"spot8":False,"win":None,"group":None,"note":"كسر غير قانوني. أُعيد ترتيب الكرات للمنافس."}
        foul=0 in pocket_by_ball
        return {"keep":bool(objects) and not foul,"foul":foul,"rerack":False,"spot8":8 in objects,
                "win":None,"group":None,"note":"دخلت البيضاء عند الكسر؛ للمنافس وضعها خلف الخط." if foul else "كسر قانوني؛ الطاولة مفتوحة."}
    proper=(first is not None and
            (stripe(first)==group if group and left_of_group else first==8 if group else stripe(first) is not None))
    foul=not proper or 0 in pocket_by_ball or not (shot["rail"] or any(n!=0 for n,_ in potted))
    if 8 in pocket_by_ball:
        won=(not foul and bool(group) and not left_of_group and called_ball==8 and called_pocket==pocket_by_ball[8])
        return {"keep":False,"foul":foul,"rerack":False,"spot8":False,"win":won,"group":None,
                "note":"دخلت الكرة ٨ في الجيب المحدد." if won else "دخلت الكرة ٨ بشكل غير قانوني."}
    called=(called_ball is not None and called_ball in pocket_by_ball and pocket_by_ball[called_ball]==called_pocket)
    assigned=stripe(called_ball) if not foul and called and not group else None
    keep=not foul and called and bool(stripe(called_ball)) and (not group or stripe(called_ball)==group)
    note="خطأ: للمنافس وضع البيضاء أينما يسمح المكان." if foul else "ضربة قانونية؛ تستمر في اللعب." if keep else "انتهت الضربة وانتقل الدور."
    return {"keep":keep,"foul":foul,"rerack":False,"spot8":False,"win":None,"group":assigned,"note":note}

def blocked(balls,origin,target,skip):
    dx,dy=target[0]-origin[0],target[1]-origin[1]; ss=dx*dx+dy*dy
    if ss<.1:return True
    for n,(x,y) in balls.items():
        if n in skip:continue
        t=((x-origin[0])*dx+(y-origin[1])*dy)/ss
        if .01<t<.99 and hypot(x-origin[0]-t*dx,y-origin[1]-t*dy)<R*1.97:return True
    return False

def computer_shot(balls,group,breaking,rng):
    x,y=balls[0]
    if breaking:
        obj=min((n for n in balls if n),key=lambda n:balls[n][0])
        xx,yy=balls[obj]
        return atan2(yy-y,xx-x)+rng.uniform(-.011,.011),.98,None,None
    targets=[n for n in balls if n not in (0,8) and (not group or stripe(n)==group)]
    if not targets:targets=[8] if 8 in balls else [n for n in balls if n]
    best=None
    for n in targets:
        bx,by=balls[n]
        for pi,(px,py) in enumerate(POCKETS):
            dist=hypot(px-bx,py-by)
            ux,uy=(px-bx)/max(dist,1),(py-by)/max(dist,1)
            gx,gy=bx-2*R*ux,by-2*R*uy
            run=hypot(gx-x,gy-y)
            if not R<gx<WIDTH-R or not R<gy<HEIGHT-R or run<1:continue
            cut=((gx-x)*ux+(gy-y)*uy)/run
            if cut<.35 or blocked(balls,(x,y),(gx,gy),{0,n}) or blocked(balls,(bx,by),(px,py),{0,n}):continue
            rating=(run+dist*1.25)/(cut+.18)
            if best is None or rating<best[0]:
                speed=min(.90,max(.28,(run*.48+dist/max(cut,.45)*1.65)**.5/34))
                theta=atan2(gy-y,gx-x)
                center=atan2(by-y,bx-x)
                clearance=asin(min(1.,(2*R-.4)/max(R,hypot(bx-x,by-y))))-abs((theta-center+PI)%(2*PI)-PI)
                error=min(.010,max(0.,clearance*.40))
                best=(rating,theta+rng.uniform(-error,error),speed,n,pi)
    if best:return best[1:]
    if not targets:return 0.,.4,None,None
    n=min(targets,key=lambda k:hypot(balls[k][0]-x,balls[k][1]-y)+2000*blocked(balls,(x,y),balls[k],{0,k}))
    bx,by=balls[n]
    pi=min(range(6),key=lambda i:hypot(POCKETS[i][0]-bx,POCKETS[i][1]-by))
    return atan2(by-y,bx-x)+rng.uniform(-.024,.024),.54,n,pi
