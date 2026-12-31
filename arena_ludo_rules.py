"""Deterministic, server-authoritative classic Ludo rules (no money or wagers)."""
import secrets
SAFE=frozenset((0,8,13,21,26,34,39,47))
HOME=56
BASE=-1

def new(slots):
    if len(slots) not in (2,3,4) or len(set(slots))!=len(slots) or any(type(x) is not int or x not in range(4) for x in slots):
        raise ValueError("invalid seats")
    return dict(slots=list(slots),pieces={i:[BASE]*4 for i in slots},turn=slots[0],die=None,sixes=0,winner=None,seq=0,forfeits=[],event="start")

def square(slot,p):
    return (slot*13+p)%52 if 0<=p<51 else None

def occupancy(g):
    out={}
    for s,ps in g["pieces"].items():
        if s in g["forfeits"]:continue
        for p in ps:
            k=square(s,p)
            if k is not None:out.setdefault(k,[]).append(s)
    return out

def legal(g,slot,die=None):
    if g["winner"] is not None or slot!=g["turn"] or slot in g["forfeits"]:return []
    d=g["die"] if die is None else die
    if type(d) is not int or not 1<=d<=6:return []
    occ=occupancy(g);ret=[]
    for idx,p in enumerate(g["pieces"][slot]):
        if p==BASE:
            if d!=6:continue
            target=0;path=[0]
        elif p>=HOME or p+d>HOME:continue
        else:
            target=p+d;path=range(p+1,target+1)
        blocked=False
        for q in path:
            k=square(slot,q)
            if k is None:continue
            others=occ.get(k,[])
            if any(others.count(r)>=2 for r in set(others) if r!=slot):
                blocked=True;break
        k=square(slot,target)
        if blocked or (k is not None and occ.get(k,[]).count(slot)>=2):continue
        ret.append(idx)
    return ret

def advance(g,extra=False):
    g["die"]=None
    if extra:return
    g["sixes"]=0
    slots=g["slots"];t=slots.index(g["turn"])
    g["turn"]=next(slots[(t+i)%len(slots)] for i in range(1,len(slots)+1) if slots[(t+i)%len(slots)] not in g["forfeits"])

def roll(g,slot,value=None):
    if g["winner"] is not None or slot!=g["turn"] or g["die"] is not None or slot in g["forfeits"]:raise ValueError("not your roll")
    d=secrets.randbelow(6)+1 if value is None else value
    if type(d) is not int or not 1<=d<=6:raise ValueError("invalid die")
    g["seq"]+=1;g["lastDie"]=d;g["event"]="roll";g["die"]=d
    g["sixes"]=g["sixes"]+1 if d==6 else 0
    if g["sixes"]==3:
        g["event"]="three_sixes";advance(g)
    elif not legal(g,slot):
        g["event"]="no_move";advance(g,d==6)
    return d

def move(g,slot,idx):
    if type(idx) is not int or idx not in legal(g,slot):raise ValueError("illegal move")
    d=g["die"];p=g["pieces"][slot][idx];target=0 if p==BASE else p+d
    g["pieces"][slot][idx]=target;g["seq"]+=1
    k=square(slot,target);captured=[]
    if k is not None and k not in SAFE:
        for s,ps in g["pieces"].items():
            if s==slot or s in g["forfeits"]:continue
            for i,other in enumerate(ps):
                if square(s,other)==k:ps[i]=BASE;captured.append([s,i])
    g["lastMove"]={"slot":slot,"piece":idx,"from":p,"to":target,"captured":captured}
    g["event"]="capture" if captured else "home" if target==HOME else "move"
    if all(x==HOME for x in g["pieces"][slot]):
        g["winner"]=slot;g["die"]=None;g["event"]="win"
    else:advance(g,d==6 or bool(captured) or target==HOME)

def forfeit(g,slot):
    if slot not in g["slots"] or slot in g["forfeits"] or g["winner"] is not None:return
    g["forfeits"].append(slot);g["seq"]+=1;g["event"]="forfeit"
    left=[x for x in g["slots"] if x not in g["forfeits"]]
    if len(left)==1:g["winner"]=left[0];g["die"]=None
    elif g["turn"]==slot:advance(g)

def choice(g,slot):
    opts=legal(g,slot)
    if not opts:return None
    occ=occupancy(g);d=g["die"]
    def rating(i):
        p=g["pieces"][slot][i];q=0 if p==BASE else p+d;k=square(slot,q)
        capture=(k is not None and k not in SAFE and any(x!=slot for x in occ.get(k,[])))
        return (100 if capture else 0)+(90 if q==HOME else 0)+(25 if p==BASE else 0)+(12 if k in SAFE else 0)+q/10
    return max(opts,key=rating)
