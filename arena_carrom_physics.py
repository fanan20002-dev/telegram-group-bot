"""Deterministic digital carrom; local board rules, not a tournament umpire."""
from math import atan2, cos, hypot, isfinite, pi, sin
from random import Random

SIZE = 640
POCKETS = ((12, 12), (628, 12), (628, 628), (12, 628))
QUEEN = 19
STRIKER = 0
COIN_R, STRIKER_R = 13.2, 17.0
BASE, TRAVEL = 108.0, 184.0
DT, STEPS, EVERY = 1 / 240, 1440, 12
MIN_POWER = .12


def team_of(piece):
    return 0 if 1 <= piece <= 9 else 1 if 10 <= piece <= 18 else None


def rack(seed=0):
    """A central hexagonal flower: red queen, two rings, 9 pieces per color."""
    rng = Random(seed)
    rotation = rng.randrange(6) * pi / 3
    rows = [(0, 0, 0)]
    for q in range(-2, 3):
        for r in range(-2, 3):
            level = max(abs(q), abs(r), abs(q + r))
            if 1 <= level <= 2:
                rows.append((q, r, level))
    rows = sorted(rows, key=lambda t: (t[2], atan2(t[1] * .8660254, t[0] + t[1] * .5)))
    items = {QUEEN: [320.0, 320.0]}
    for index, (q, r, _) in enumerate(rows[1:]):
        dx, dy = (q + .5 * r) * 27.1, r * 27.1 * .866025403784
        x = 320 + dx * cos(rotation) - dy * sin(rotation)
        y = 320 + dx * sin(rotation) + dy * cos(rotation)
        items[(1 if index % 2 == 0 else 10) + index // 2] = [x, y]
    return items


def _number(x):
    return type(x) in (int, float) and abs(x) < 1e6 and isfinite(x)


def baseline(side, offset):
    if type(side) is not int or not 0 <= side <= 3 or not _number(offset) or abs(offset) > 1:
        raise ValueError("Invalid carrom baseline")
    p = SIZE / 2 + TRAVEL * offset
    if side == 0:
        return [p, SIZE - BASE]
    if side == 1:
        return [BASE, p]
    if side == 2:
        return [SIZE - p, BASE]
    return [SIZE - BASE, SIZE - p]


def valid_placement(board, side, offset):
    try:
        x, y = baseline(side, offset)
    except ValueError:
        return False
    return all(not n or hypot(x - a, y - b) > STRIKER_R + COIN_R + .2 for n, (a, b) in board.items())


def free_offset(board, side, preferred=0):
    for candidate in [preferred, 0, *[i / 40 for j in range(1, 41) for i in (-j, j)]]:
        if valid_placement(board, side, candidate):
            return candidate
    return None


def frame(board):
    return [[n, round(p[0], 1), round(p[1], 1)] for n, p in sorted(board.items())]


def simulate(board, side, offset, angle, power):
    if not valid_placement(board, side, offset) or not _number(angle) or not (-2*pi <= angle <= 2*pi):
        raise ValueError("Invalid carrom shot location/direction")
    if not _number(power) or not MIN_POWER <= power <= 1:
        raise ValueError("Invalid carrom shot power")
    active = {n: [x, y, 0., 0.] for n, (x, y) in sorted(board.items()) if n}
    x, y = baseline(side, offset)
    speed = 230 + 1320 * power
    active[STRIKER] = [x, y, speed * cos(angle), speed * sin(angle)]
    radii = {n: STRIKER_R if n == STRIKER else COIN_R for n in active}
    masses = {n: 1.39 if n == STRIKER else 1.0 for n in active}
    potted, events = [], [[0, "strike", power]]
    frames = [frame(active)]
    quiet, last_hit, last_rail = 0, -100, -100
    for step in range(1, STEPS + 1):
        timestamp = step * DT
        for n, p in list(active.items()):
            p[0] += p[2] * DT
            p[1] += p[3] * DT
            # Corner checking only; a piece can't fall through the side cushion.
            if (p[0] < 36 or p[0] > SIZE-36) and (p[1] < 36 or p[1] > SIZE-36):
                pocket = next((i for i, (u, v) in enumerate(POCKETS)
                               if (p[0]-u)**2+(p[1]-v)**2 < (21 if n else 19)**2), None)
                if pocket is not None:
                    del active[n]
                    potted.append((n, pocket))
                    events.append([timestamp, "pocket", n])
                    continue
            edge = radii[n]
            for axis in (0, 1):
                if p[axis] < edge or p[axis] > SIZE - edge:
                    direction = 1 if p[axis] < edge else -1
                    p[axis] = edge if direction == 1 else SIZE - edge
                    normal = p[axis + 2] * direction
                    if normal < 0:
                        p[axis + 2] *= -.81
                        p[3 - axis] *= .959
                        if -normal > 64 and step - last_rail > 14 and len(events) < 96:
                            events.append([timestamp, "rail", min(1., -normal / 850)])
                            last_rail = step
        keys = list(active)
        for i, n in enumerate(keys):
            a = active[n]
            for m in keys[i + 1:]:
                b = active[m]
                limit = radii[n] + radii[m]
                dx, dy = b[0] - a[0], b[1] - a[1]
                if abs(dx) >= limit or abs(dy) >= limit:
                    continue
                d2 = dx * dx + dy * dy
                if d2 >= limit * limit:
                    continue
                d = d2 ** .5
                nx, ny = (dx / d, dy / d) if d > 1e-6 else (1., 0.)
                push = (limit - d) * .5 + .004
                a[0] -= nx * push
                a[1] -= ny * push
                b[0] += nx * push
                b[1] += ny * push
                closing = (a[2] - b[2]) * nx + (a[3] - b[3]) * ny
                if closing <= 0:
                    continue
                impulse = 1.92 * closing / (1/masses[n] + 1/masses[m])
                a[2] -= impulse / masses[n] * nx
                a[3] -= impulse / masses[n] * ny
                b[2] += impulse / masses[m] * nx
                b[3] += impulse / masses[m] * ny
                if closing > 45 and step - last_hit > 10 and len(events) < 96:
                    events.append([timestamp, "hit", min(1., closing / 720)])
                    last_hit = step
        moving = False
        for n, p in active.items():
            speed = hypot(p[2], p[3])
            if speed <= 7:
                p[2] = p[3] = 0.
            else:
                factor = max(0., (speed * .9989 - (175 if n else 222) * DT) / speed)
                p[2] *= factor
                p[3] *= factor
                moving = True
        if step % EVERY == 0:
            frames.append(frame(active))
        quiet = 0 if moving else quiet + 1
        if quiet >= 5:
            break
    if step % EVERY:
        frames.append(frame(active))
    duration = max(.25, step * DT)
    return {"balls": {n: [round(x, 2), round(y, 2)] for n, (x,y,_,_) in active.items() if n},
            "potted": potted, "frames": frames,
            "events": [[round(t, 3), typ, val] for t, typ, val in events],
            "duration": round(duration, 3)}


def restore_piece(board, piece):
    if piece in board:
        return
    # Prefer the center, then spiral outward; never overlap a piece or pocket.
    for radius in range(0, 162, 7):
        for i in range(1 if not radius else 36):
            a = i * pi / 18
            x, y = 320 + radius * cos(a), 320 + radius * sin(a)
            if all(hypot(x-u, y-v) >= 2*COIN_R + .25 for u, v in board.values()):
                board[piece] = [round(x, 2), round(y, 2)]
                return
    raise RuntimeError("No space to restore carrom piece")


def _team_ids(team):
    return range(1, 10) if not team else range(10, 19)


def resolve(before, shot, team, queen_pending=None, queen_owner=None, debts=(0, 0)):
    """One-board club adaptation: automatic returns, scratch due, queen cover."""
    if type(team) is not int or team not in (0, 1):
        raise ValueError("Invalid team")
    board = {n: list(xy) for n, xy in shot["balls"].items() if n}
    own = [n for n, _ in shot["potted"] if team_of(n) == team]
    scratch = any(n == STRIKER for n, _ in shot["potted"])
    queen_in = any(n == QUEEN for n, _ in shot["potted"])
    owed = list(debts)
    note = "انتقل الدور."
    keep = False
    if scratch:
        if queen_pending is not None or queen_in:
            restore_piece(board, QUEEN)
            queen_pending = None
        # Pocketed same-color pieces return, plus one previously pocketed coin
        # as the scratch due; if unavailable, apply the due to a later pocket.
        for n in own:
            restore_piece(board, n)
        missing = next((n for n in _team_ids(team) if n not in board), None)
        if missing is not None:
            restore_piece(board, missing)
        else:
            owed[team] = min(9, owed[team] + 1)
        note = "دخل قرص الضرب: تُعاد قطعة من لون الفريق وينتقل الدور."
    else:
        paid = min(owed[team], len(own))
        for n in own[:paid]:
            restore_piece(board, n)
        owed[team] -= paid
        covered_now = bool(own[paid:])
        if queen_pending is not None:
            if queen_pending == team and covered_now:
                queen_owner = team
                note = "تمت تغطية الحمراء!"
            else:
                restore_piece(board, QUEEN)
                note = "لم تُغطَّ الحمراء، فعادت إلى الوسط."
            queen_pending = None
        if queen_in:
            already = any(n not in before for n in _team_ids(team))
            if queen_owner is not None:
                pass
            elif covered_now and (already or len(own[paid:]) >= 2):
                queen_owner = team
                note = "تمت تغطية الحمراء!"
            elif (already and not owed[team]) or (covered_now and not already):
                queen_pending = team
                note = "أدخل قطعة من لونك في الضربة التالية لتغطية الحمراء."
            else:
                restore_piece(board, QUEEN)
                note = "عادت الحمراء إلى الوسط: أدخل أولًا قطعة من لونك."
        keep = covered_now or queen_pending == team
        if keep and note == "انتقل الدور.":
            note = "دخلت قطعة من لونك، لك ضربة أخرى."
    # Both sides must have a chance to cover the queen; clearing while she is
    # uncovered never awards a win in this adaptation.
    if queen_owner is None:
        for side in (team, 1-team):
            ids = list(_team_ids(side))
            if not any(n in board for n in ids):
                if queen_pending != side:
                    restore_piece(board, ids[-1])
                    if note == "انتقل الدور." or side == team and not scratch:
                        note = "تُعاد القطعة الأخيرة حتى تُغطَّى الحمراء."
    winner = None
    if queen_owner is not None:
        for side in (team, 1-team):
            if not any(n in board for n in _team_ids(side)):
                winner = side
                break
    points = 0 if winner is None else sum(n in board for n in _team_ids(1-winner)) + (3 if queen_owner == winner else 0)
    if winner is not None:
        note = "أُغلقت الجولة بعد تغطية الحمراء وإنهاء قطع الفريق."
        keep = False
    return {"balls": board, "keep": keep, "winner": winner, "queen_pending": queen_pending,
            "queen_owner": queen_owner, "debts": tuple(owed), "foul": scratch, "points": points, "note": note}


def _blocks(board, x, y, a, b, limit, skip):
    dx, dy = a-x, b-y
    mag = dx*dx+dy*dy
    if mag < 1:
        return True
    for n, (u,v) in board.items():
        if n == skip:
            continue
        t=((u-x)*dx+(v-y)*dy)/mag
        if 0 < t < 1 and hypot(u-(x+t*dx), v-(y+t*dy)) < limit:
            return True
    return False


def computer_shot(board, side, team, seed=0):
    rng = Random(seed)
    options = [off for off in (0, -.44, .44, -.72, .72, -1, 1) if valid_placement(board, side, off)]
    if not options:
        off = free_offset(board, side)
        if off is None:
            raise ValueError("No free striker position")
        options = [off]
    targets = [(n,x,y) for n,(x,y) in board.items() if team_of(n) == team]
    best = None
    for offset in options:
        x,y = baseline(side, offset)
        for n,bx,by in targets:
            for px,py in POCKETS:
                distance=hypot(px-bx, py-by)
                if distance < 1:
                    continue
                ux,uy=(px-bx)/distance,(py-by)/distance
                gx,gy=bx-(COIN_R+STRIKER_R)*ux,by-(COIN_R+STRIKER_R)*uy
                run=hypot(gx-x,gy-y)
                if run < 2 or not (STRIKER_R < gx < SIZE-STRIKER_R and STRIKER_R < gy < SIZE-STRIKER_R):
                    continue
                alignment=((gx-x)*ux+(gy-y)*uy)/run
                if alignment < .38 or _blocks(board,x,y,gx,gy,COIN_R+STRIKER_R,n) or _blocks(board,bx,by,px,py,2*COIN_R,n):
                    continue
                cost=(run+distance*1.21)/alignment
                if best is None or cost < best[0]:
                    best=(cost,offset,atan2(gy-y,gx-x),min(.91,max(.27,.22+(run+distance)/1350)))
    if best:
        _,offset,angle,power=best
        return offset,angle+rng.uniform(-.009,.009),power
    offset=options[0]
    x,y=baseline(side,offset)
    if not targets:
        targets=[(n,a,b) for n,(a,b) in board.items()]
    _,tx,ty=min(targets,key=lambda t: hypot(t[1]-x,t[2]-y),default=(0,320,320))
    return offset,atan2(ty-y,tx-x)+rng.uniform(-.02,.02),.70
