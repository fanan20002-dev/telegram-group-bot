"""Virtual game scores only. No payments, wagers, withdrawals or cash value."""
START=50_000
LOSS=25_000
CASHOUT=500_000
MAX_ROUNDS=25
# Nominal balances with no mistakes; only the increment is added after a correct
# answer, so a previously deducted amount is never silently restored.
TARGETS=tuple(n*1000 for n in (50,50,50,75,100,125,150,180,210,245,280,320,360,
                               400,450,500,550,600,650,700,750,800,850,900,950,1000))
PRIZES=tuple(TARGETS[i] for i in (5,10,15,20,25))


def new(name):
    return dict(name=name,status="active",solved=0,speedwins=0,points=0,
                provisional=START,earned=0,decision=False,offered=False,half=False,audience=False,delta=0)


def next_gain(player):
    solved=player["solved"]
    if solved>=MAX_ROUNDS:
        return 0
    return min(TARGETS[solved+1]-TARGETS[solved], max(0,1_000_000-player["provisional"]))


def apply_answer(player, correct):
    old=player["provisional"]
    if correct:
        player["provisional"]=old+next_gain(player)
        player["solved"]+=1
        if player["provisional"]==1_000_000:
            settle(player,"winner")
        elif player["provisional"]>=CASHOUT and not player["offered"]:
            player["decision"]=True
            player["offered"]=True
    else:
        player["provisional"]=max(0,old-LOSS)
    player["delta"]=(player["earned"] or player["provisional"])-old


def settle(player,status):
    player.update(status=status,earned=player["provisional"],provisional=0,decision=False)


def decide(player,take):
    if player["status"]!="active" or not player.get("decision"):
        return False
    player["decision"]=False
    if take:
        settle(player,"cashed")
    return True
