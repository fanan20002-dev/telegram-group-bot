"""Authoritative two-seat Seal maze rules. Stateless routing owns authentication."""
from collections import deque
import math
import time

STAGES = 30
GEM_VARIANTS = ("blue","purple","red")
GEM_POINTS = {"blue":10,"purple":15,"red":20,"gold":30}
DIRS = {"up": (0, -1), "right": (1, 0), "down": (0, 1), "left": (-1, 0)}
ACTORS = ("runner", "hunter", "ai")
MAX_CATCHUP = 1.2


def _key(s, p):
    return p[1] * s["width"] + p[0]


def _point(s, i):
    return i % s["width"], i // s["width"]


def _open(s, p):
    x, y = p
    return 0 <= x < s["width"] and 0 <= y < s["height"] and s["grid"][y][x] == 0


def _neighbors(s, p):
    x, y = p
    return [q for dx, dy in DIRS.values() if _open(s, q := (x + dx, y + dy))]


def _distances(s, start, blocked=-1):
    queue = deque([_key(s, start)])
    order = []
    dist = {queue[0]: 0}
    while queue:
        i = queue.popleft()
        order.append(i)
        for p in _neighbors(s, _point(s, i)):
            j = _key(s, p)
            if j != blocked and j not in dist:
                dist[j] = dist[i] + 1
                queue.append(j)
    return dist, order


def layout(stage=1):
    if type(stage) is not int or not 1 <= stage <= STAGES:
        raise ValueError("Seal stage must be 1–30")
    width, height = 11 + 2 * ((stage - 1) // 5), 15 + 2 * ((stage - 1) // 7)
    grid = [[1] * width for _ in range(height)]
    s = dict(stage=stage, width=width, height=height, grid=grid)
    seed = (0xcab13a7d ^ (stage * 7919)) & 0xffffffff

    def rng(n):
        nonlocal seed
        seed = (seed * 1664525 + 1013904223) & 0xffffffff
        return seed * n >> 32

    start = (1, 1)
    stack = [start]
    grid[1][1] = 0
    while stack:
        x, y = stack[-1]
        possible = [(dx, dy) for dx, dy in DIRS.values()
                    if 0 < x + 2 * dx < width - 1 and 0 < y + 2 * dy < height - 1
                    and grid[y + 2 * dy][x + 2 * dx] == 1]
        if not possible:
            stack.pop()
            continue
        dx, dy = possible[rng(len(possible))]
        grid[y + dy][x + dx] = grid[y + 2 * dy][x + 2 * dx] = 0
        stack.append((x + 2 * dx, y + 2 * dy))
    walls = [(x, y) for y in range(1,height-1) for x in range(1,width-1)
             if grid[y][x] == 1 and x % 2 != y % 2]
    for _ in range(min(len(walls), max(4, math.floor(len(walls) * .42 + .5)))):
        x, y = walls.pop(rng(len(walls)))
        grid[y][x] = 0
    grid[1][2] = grid[2][1] = 0  # Two initial escape routes, matching the browser.
    dist, order = _distances(s,start)
    exit_id = next(i for i in reversed(order) if i!=_key(s,start) and len(_distances(s,start,i)[1])==len(order)-1)
    gate_dist, gate_order = _distances(s,_point(s,exit_id))
    route = []
    cell = next(i for i in gate_order if gate_dist[i] == 4)
    for depth in range(4,1,-1):
        p = _point(s,cell)
        route.insert(0,p)
        cell = next(_key(s,q) for q in _neighbors(s,p) if gate_dist[_key(s,q)] == depth-1)
    second = _key(s,route[0])
    far = max(10, math.floor(dist[exit_id] * .55))
    spawns = [i for i in order if dist[i] >= far and i != exit_id and gate_dist[i] > 4]
    selection = rng(len(spawns))
    first = spawns[selection] if spawns else next(i for i in reversed(order) if gate_dist[i] > 4)
    excluded = {_key(s, start), exit_id, first, second}
    candidates = [i for i in order if i not in excluded]
    count = min(len(candidates),12 + stage + (stage-1)//4)
    collectibles = []
    for i in range(count):
        begin, end = i * len(candidates) // count, (i+1) * len(candidates) // count
        collectibles.append(candidates[begin + rng(end-begin)])
    gold=collectibles[count*7//10]
    gem_types={str(i):GEM_VARIANTS[(index+stage)%3] for index,i in enumerate(collectibles) if i!=gold}
    s.update(start=start, exit=_point(s,exit_id), spawns=(_point(s,first),_point(s,second)),
             guard_route=tuple(route), keyCell=None, hasKey=False, collectibles=set(collectibles), gold=gold, gemTypes=gem_types, playerMs=max(78,107-stage), enemyMs=790-14*stage,
             hunterMs=max(125,153-stage))
    return s


def create(stage=1, score=0, now=None):
    now = time.monotonic() if now is None else now
    s = layout(stage)
    s.update(score=score, positions=dict(zip(ACTORS,(s["start"],*s["spawns"]))),
             remaining=len(s["collectibles"]), status="playing", winner=None,
             direction={"runner":None,"hunter":None}, buffered={"runner":None,"hunter":None}, next_at={"runner":now,"hunter":now,"ai":now+3},
             interval=dict(zip(ACTORS,(s["playerMs"]/1000,s["hunterMs"]/1000,s["enemyMs"]/1000))),
             last_tick=now, boost_until=0.0, ai_step=0, revision=0)
    return s


def _reveal_key(s):
    blocked=_key(s,s["exit"])
    forbidden={blocked,*(_key(s,p) for role,p in s["positions"].items() if role!="runner"),
               *(_key(s,p) for p in s["guard_route"])}
    dist,order=_distances(s,s["positions"]["runner"],blocked)
    choices=[i for i in order if dist[i]>0 and i not in forbidden]
    limit=min(9,5+s["stage"]//8)
    s["keyCell"]=next((i for i in choices if dist[i]>=limit),choices[-1])


def _step(s,actor,when):
    p=s["positions"]
    if actor=="ai":
        route=s["guard_route"]
        if p["ai"] not in route:return []
        index=route.index(p["ai"])
        s["ai_step"]+=1
        wave=s["ai_step"]%4
        target=wave if wave<=2 else 4-wave
        q=route[index+(target>index)-(target<index)]
        if q in (p["hunter"],p["ai"]):return []
    else:
        direction=s["buffered"][actor] or s["direction"][actor]
        s["buffered"][actor]=None
        if direction is None:return []
        x,y=p[actor];dx,dy=DIRS[direction];q=(x+dx,y+dy)
        if not _open(s,q):return []
        if actor=="hunter" and (q==p["ai"] or sum(abs(a-b) for a,b in zip(q,s["exit"]))<=1):return []
        if actor=="runner" and not s["hasKey"] and q==s["exit"]:
            return []
    p[actor]=q
    events=[dict(type="move",role=actor)]
    if p["runner"] in (p["hunter"],p["ai"]):
        s.update(status="caught",winner="hunter")
        return events+[dict(type="caught",by=actor if actor!="runner" else
                            ("hunter" if p["runner"]==p["hunter"] else "ai"))]
    if actor=="runner":
        i=_key(s,q)
        if i in s["collectibles"]:
            s["collectibles"].remove(i)
            s["remaining"]=len(s["collectibles"])
            gold=i==s["gold"]
            gem="gold" if gold else s.get("gemTypes",{}).get(str(i),"blue")
            points=GEM_POINTS[gem]
            s["score"]+=points
            if gold:s["boost_until"]=when+2.4
            events.append(dict(type="collect",points=points,gold=gold,gem=gem))
            if not s["remaining"]:
                _reveal_key(s)
                events.append(dict(type="key_reveal",keyCell=s["keyCell"]))
        if i==s["keyCell"]:
            s.update(keyCell=None,hasKey=True)
            events.append(dict(type="key_pickup"))
        if q==s["exit"] and s["hasKey"]:
            s.update(status="won" if s["stage"]==STAGES else "cleared",winner="runner")
            events.append(dict(type="win" if s["stage"]==STAGES else "clear"))
    return events


def tick(s,now=None):
    """Advance the shared core. Bound catch-up so a server stall cannot burst old input."""
    if s["status"]!="playing":return []
    now=time.monotonic() if now is None else max(s["last_tick"],now)
    s["last_tick"]=now
    deadlines=s["next_at"]
    slowest=now-MAX_CATCHUP
    for actor in ACTORS:
        deadlines[actor]=max(deadlines[actor],slowest)
    events=[]
    while s["status"]=="playing":
        actor=min(ACTORS,key=deadlines.__getitem__)
        when=deadlines[actor]
        if when>now:break
        events.extend(_step(s,actor,when))
        rate=.70 if actor=="runner" and when<s["boost_until"] else 1
        deadlines[actor]=when+s["interval"][actor]*rate
    if events:s["revision"]+=1
    return events


def input_direction(s,role,direction,now=None):
    """Apply only authenticated role input; never accept motion coordinates from clients."""
    if role not in ("runner","hunter") or (direction is not None and
            (not isinstance(direction,str) or direction not in DIRS)):
        return False
    if s["status"]!="playing":return False
    now=time.monotonic() if now is None else max(s["last_tick"],now)
    tick(s,now)
    if s["status"]!="playing":return False
    s["direction"][role]=direction
    if direction is not None:s["buffered"][role]=direction
    return True


def view(s):
    as_xy=lambda p:dict(x=p[0],y=p[1])
    result={key:s[key] for key in ("stage","score","width","height","grid","remaining","status","winner",
                                  "playerMs","hunterMs","enemyMs","revision","gold","gemTypes","keyCell","hasKey")}
    result.update(player=as_xy(s["positions"]["runner"]),
                  pursuers=[as_xy(s["positions"][role]) for role in ("hunter","ai")],
                  exit=as_xy(s["exit"]),collectibles=sorted(s["collectibles"]),boost=s["boost_until"]>s["last_tick"])
    return result


def next_stage(s,now=None):
    return create(s["stage"]+1,s["score"],now) if s["status"]=="cleared" and s["stage"]<STAGES else s
