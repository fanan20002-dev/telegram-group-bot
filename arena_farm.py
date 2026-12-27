"""Persistent group farm; the Telegram lounge authorizes all actors before entry."""
import logging
import re
from contextlib import contextmanager

OWNER_START_COINS=50_000
MAIL_DAILY_LIMIT=10
SAUDI_OFFSET=3*3600
SECOND_YARD_PRICE=50_000
MILESTONES=(
    (500,"البداية","ازرع القمح والطماطم واجمع أول بيض وحليب."),
    (1_500,"الحصاد الأول","وسّع المخزن وبع الفائض بعد كل حصاد."),
    (5_000,"مزارع منتج","ابنِ المطحنة وابدأ تصنيع الدقيق والعلف."),
    (15_000,"تاجر القرية","نوّع البضاعة بالخبز والألبان واعرض الفائض."),
    (30_000,"مزرعة مزدهرة","وسّع الحظيرة وطوّر البئر لزيادة الإنتاج."),
    (SECOND_YARD_PRICE,"جاهز للتوسّع","إذا بقي معك ٥٠ ألف عملة، تقدر تشتري المزرعة الثانية."),
    (100_000,"رائد الزراعة","وزّع الزراعة والتصنيع بين المزرعتين لزيادة الإنتاج."),
    (250_000,"عميد المزارعين","وصلت لأعلى مرحلة. كمل تطوير المزرعتين وتجارتك."),
)
YARD_FIELDS=("animals","buildings","stock","plots","jobs","work","reset","door",
             "online","warn","warningAt","wolf","tab","produced")
import farm_economy as e
import arena_estates as estate
import farm_rewards as rewards

def install(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS farm_profiles(uid INTEGER PRIMARY KEY, serial INTEGER UNIQUE NOT NULL, name TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS farm_yards(cid INTEGER NOT NULL, uid INTEGER NOT NULL,state TEXT NOT NULL,
      updated INTEGER NOT NULL, PRIMARY KEY(cid,uid));
    CREATE TABLE IF NOT EXISTS farm_log(id INTEGER PRIMARY KEY,cid INTEGER NOT NULL,uid INTEGER NOT NULL,
      at INTEGER NOT NULL, amount INTEGER NOT NULL, reason TEXT NOT NULL);
    CREATE INDEX IF NOT EXISTS farm_log_yard ON farm_log(cid,uid,at);
    CREATE TABLE IF NOT EXISTS farm_ops(cid INTEGER,uid INTEGER,op TEXT,action TEXT,at INTEGER,PRIMARY KEY(cid,uid,op));
    CREATE TABLE IF NOT EXISTS farm_mail(id INTEGER PRIMARY KEY,cid INTEGER NOT NULL,sender INTEGER NOT NULL,recipient INTEGER NOT NULL,
      at INTEGER NOT NULL,text TEXT NOT NULL);
    CREATE INDEX IF NOT EXISTS farm_mail_destination ON farm_mail(cid,recipient,id);
    CREATE INDEX IF NOT EXISTS farm_mail_sender_time ON farm_mail(sender,at);
    CREATE INDEX IF NOT EXISTS farm_mail_recipient_global ON farm_mail(recipient,id);
    CREATE TABLE IF NOT EXISTS farm_mail_blocks(owner INTEGER NOT NULL,other INTEGER NOT NULL,
      PRIMARY KEY(owner,other));
    CREATE TABLE IF NOT EXISTS farm_view_keys(cid INTEGER NOT NULL,uid INTEGER NOT NULL,
      key TEXT NOT NULL UNIQUE,PRIMARY KEY(cid,uid));
    INSERT OR IGNORE INTO farm_view_keys
      SELECT cid,uid,lower(hex(randomblob(12))) FROM farm_yards;
    CREATE TABLE IF NOT EXISTS farm_rule_migrations(name TEXT PRIMARY KEY);
    INSERT OR IGNORE INTO farm_mail_blocks
      SELECT y.uid,j.value FROM farm_yards y,json_each(y.state,'$.blocked') j
      WHERE j.type='integer' AND NOT EXISTS(SELECT 1 FROM farm_rule_migrations WHERE name='global_mail_block');
    INSERT OR IGNORE INTO farm_rule_migrations VALUES('global_mail_block');

    CREATE TABLE IF NOT EXISTS farm_offers(id INTEGER PRIMARY KEY,cid INTEGER NOT NULL,seller INTEGER NOT NULL,
      item TEXT NOT NULL,qty INTEGER NOT NULL,total INTEGER NOT NULL,at INTEGER NOT NULL);
    CREATE INDEX IF NOT EXISTS farm_offers_group ON farm_offers(cid,id);
    CREATE TABLE IF NOT EXISTS farm_debts(id INTEGER PRIMARY KEY,cid INTEGER NOT NULL,lender INTEGER NOT NULL,borrower INTEGER NOT NULL,
      level INTEGER NOT NULL,remaining INTEGER NOT NULL,due INTEGER NOT NULL,state TEXT NOT NULL,
      assets TEXT NOT NULL DEFAULT '[]',auto INTEGER NOT NULL DEFAULT 0,extend INTEGER,at INTEGER NOT NULL);
    CREATE INDEX IF NOT EXISTS farm_debts_players ON farm_debts(cid,lender,borrower,id);
    CREATE TABLE IF NOT EXISTS farm_guest_yards(cid INTEGER NOT NULL,uid INTEGER NOT NULL,
      PRIMARY KEY(cid,uid));
    CREATE TABLE IF NOT EXISTS farm_projects(cid INTEGER PRIMARY KEY,tier INTEGER NOT NULL,state TEXT NOT NULL);
    """)
    db.commit()
    estate.install(db)
    rewards.install(db)
    path=next((r[2] for r in db.execute("PRAGMA database_list") if r[1]=="main"),"")
    if path.startswith("/var/data/"):
        logging.getLogger("groupbot.farm").info("Farm storage initialized on the mounted persistent disk")


class Yard:
    def __init__(self,db,cid,uid,t):
        self.db=db;self.cid=cid;self.uid=uid;self.t=t
        row=db.execute("SELECT state FROM farm_yards WHERE cid=? AND uid=?",(cid,uid)).fetchone()
        self.s=e.decode(row[0]) if row else None
        self.root=self.s
        self.number=1

    def select(self,number):
        if type(number) is not int or number not in (1,2):
            raise e.FarmError("اختر المزرعة الأولى أو الثانية.")
        self.root=self.s
        if number==2:
            second=self.root.get("second")
            if not isinstance(second,dict):raise e.FarmError("ما اشتريت المزرعة الثانية.")
            self.s={k:v for k,v in self.root.items() if k not in YARD_FIELDS}
            self.s.update(second)
        self.number=number

    def write(self):
        remember_balance(self.s)
        if self.number==1:
            root=self.s
        else:
            root=self.root
            root.update((k,v) for k,v in self.s.items() if k not in YARD_FIELDS and k!="second")
            root["second"]={k:self.s[k] for k in YARD_FIELDS if k in self.s}
        self.db.execute("""INSERT INTO farm_yards(cid,uid,state,updated) VALUES(?,?,?,?)
         ON CONFLICT(cid,uid) DO UPDATE SET state=excluded.state,updated=excluded.updated""",
                        (self.cid,self.uid,e.encode(root),self.t))

    def log(self,n,msg):
        self.db.execute("INSERT INTO farm_log(cid,uid,at,amount,reason) VALUES(?,?,?,?,?)",
                        (self.cid,self.uid,self.t,n,msg))

def add_profile(db,uid,name):
    row=db.execute("SELECT serial,name FROM farm_profiles WHERE uid=?",(uid,)).fetchone()
    name=e.label_safe(name)
    if row:
        if row[1]!=name:db.execute("UPDATE farm_profiles SET name=? WHERE uid=?",(name,uid))
        return row[0],name
    serial=db.execute("SELECT COALESCE(MAX(serial),0)+1 FROM farm_profiles").fetchone()[0]
    if serial>9999:raise e.FarmError("امتلأت الأرقام الرباعية. لا تُعاد الأرقام القديمة.")
    db.execute("INSERT INTO farm_profiles VALUES(?,?,?)",(uid,serial,name))
    return serial,name

def serial(v):
    if not isinstance(v,str):raise e.FarmError("أدخل رقم المزارع من ٤ أرقام.")
    v=v.strip().translate(e.AR_DIGITS)
    if len(v)!=4 or not v.isascii() or not v.isdecimal():raise e.FarmError("أدخل رقم المزارع من ٤ أرقام.")
    return int(v)

def target(y,v):
    c=y.db.execute("""SELECT p.uid,p.serial,p.name FROM farm_profiles p JOIN farm_yards f ON f.uid=p.uid
       WHERE f.cid=? AND p.serial=?
       AND NOT EXISTS(SELECT 1 FROM farm_guest_yards g WHERE g.cid=f.cid AND g.uid=f.uid)""",(y.cid,serial(v))).fetchone()
    if c is None:raise e.FarmError("لا توجد مزرعة بهذا الرقم في القروب.")
    return c

def person(db,uid):
    row=db.execute("SELECT name FROM farm_profiles WHERE uid=?",(uid,)).fetchone()
    return {"name":row[0] if row else "مزارع"}


def day_start(t):
    return t-(t+SAUDI_OFFSET)%86400


def mail_count(db,uid,t):
    return db.execute("SELECT count(*) FROM farm_mail WHERE sender=? AND at>=?",
                      (uid,day_start(t))).fetchone()[0]


def preview(y,key):
    if not isinstance(key,str) or not re.fullmatch(r"[a-f0-9]{24}",key):
        raise e.FarmError("افتح المزرعة من قائمة الجيران.")
    row=y.db.execute("""SELECT p.name,f.state FROM farm_view_keys v
      JOIN farm_yards f ON f.cid=v.cid AND f.uid=v.uid JOIN farm_profiles p ON p.uid=v.uid
      WHERE v.cid=? AND v.key=? AND v.uid!=?""",(y.cid,key,y.uid)).fetchone()
    if row is None:raise e.FarmError("هذه المزرعة غير متاحة للزيارة.")
    name,raw=row;s=e.decode(raw)
    return {"name":name,"buildings":s["buildings"],
            "animals":[{"type":a["type"],"inside":a["inside"]} for a in s["animals"]],
            "plots":[{"item":p["item"],"slot":p.get("slot",i)} for i,p in enumerate(s["plots"])]}


def mail_action(y,act,b):
    db=y.db
    if act=="mail_block":
        mid=e.number(b.get("mail"),1,2**63-1)
        row=db.execute("SELECT sender FROM farm_mail WHERE id=? AND recipient=?",(mid,y.uid)).fetchone()
        if row is None:raise e.FarmError("هذه الرسالة غير متاحة.")
        other=row[0]
        if db.execute("DELETE FROM farm_mail_blocks WHERE owner=? AND other=?",(y.uid,other)).rowcount:
            y.s["notice"]="أُلغي حظر رسائل هذا المزارع."
        else:
            db.execute("INSERT INTO farm_mail_blocks VALUES(?,?)",(y.uid,other))
            y.s["notice"]="حُظر إرسال الرسائل من هذا المزارع."
        return
    code=serial(b.get("to"))
    row=db.execute("SELECT uid,name FROM farm_profiles WHERE serial=?",(code,)).fetchone()
    if not row or row[0]==y.uid:raise e.FarmError("راجع رقم عضوية المستلم.")
    other,name=row
    if estate.scope_block(db,y.uid,other):raise e.FarmError("المراسلة غير متاحة مع هذا اللاعب.")
    mail_to(y,other,name,b.get("text"))


def mail_to(y,other,name,msg):
    if not isinstance(msg,str) or not 1<=len(msg.strip())<=240:raise e.FarmError("الرسالة من حرف إلى ٢٤٠ حرفًا.")
    if mail_count(y.db,y.uid,y.t)>=MAIL_DAILY_LIMIT:
        raise e.FarmError("أرسلت ١٠ رسائل اليوم. يتجدد الحد عند منتصف الليل بتوقيت السعودية.")
    prev=y.db.execute("SELECT max(at) FROM farm_mail WHERE sender=?",(y.uid,)).fetchone()[0]
    if prev and y.t-prev<2:raise e.FarmError("انتظر لحظة قبل إرسال رسالة أخرى.")
    sent=y.db.execute("INSERT INTO farm_mail(cid,sender,recipient,at,text) VALUES(?,?,?,?,?)",
                      (y.cid,y.uid,other,y.t," ".join(msg.split())))
    y.s["notice"]="وصلت رسالتك إلى "+name+"."
    return sent.lastrowid


def blocked(one,older):
    return older.uid in one.s.get("blocked",[]) or one.uid in older.s.get("blocked",[])

def locked(y):
    return {a for (ids,) in y.db.execute("SELECT assets FROM farm_debts WHERE cid=? AND borrower=? AND state='active'",(y.cid,y.uid)) for a in e.decode(ids)}

def move(a,b,n,reason):
    e.spend(a.s,n);e.add(b.s,n)
    a.log(-n,reason);b.log(n,reason)
    if a.uid!=b.uid:b.write()

def phase_public(s,t):
    return e.world_clock(t)[0]

def open_yard(db,cid,user,name,t,*,is_bot_owner=False):
    n,title=add_profile(db,user.id,name)
    y=Yard(db,cid,user.id,t)
    if y.s is None:
        y.s=e.start(t)
        if is_bot_owner:
            y.s.update(coins=OWNER_START_COINS,owner_start_granted=True)
        y.write()
        y.log(y.s["coins"],"هدية بداية المزرعة")
    elif is_bot_owner and not y.s.get("owner_start_granted"):
        # Credit only the difference so any existing harvests, spending and
        # transfers are preserved. The flag lives in this same savepoint.
        bonus=OWNER_START_COINS-e.START
        if y.s["coins"]+bonus<=e.MAX_COINS:
            e.add(y.s,bonus)
            y.s["owner_start_granted"]=True
            y.log(bonus,"استكمال رصيد بداية المزرعة لمالك البوت")
    return y,{"serial":f"{n:04d}","name":title}

def remember_balance(s):
    s["highestBalance"]=max(s.get("highestBalance",0),s["coins"])


def progression(s):
    peak=max(s["coins"],s.get("highestBalance",0))
    stage=max((i for i,(target,_,_) in enumerate(MILESTONES) if peak>=target),default=-1)
    return {"index":stage,"peak":peak,
            "stages":[{"target":target,"title":title,"tip":tip} for target,title,tip in MILESTONES]}


def buy_second_yard(y):
    if y.s.get("second") or y.number!=1:
        raise e.FarmError("المزرعة الثانية موجودة بالفعل.")
    if y.s["coins"]<SECOND_YARD_PRICE:
        raise e.FarmError("شراء المزرعة الثانية يحتاج ٥٠ ألف عملة.")
    fresh=e.start(y.t)
    e.spend(y.s,SECOND_YARD_PRICE)
    y.s["second"]={k:fresh[k] for k in YARD_FIELDS if k in fresh}
    y.log(-SECOND_YARD_PRICE,"شراء المزرعة الثانية")
    y.s["notice"]="اشتريت المزرعة الثانية. تقدر تتنقل بين المزرعتين من أعلى الصفحة."


def owned_animal(y,aid):
    # A loan may pledge livestock from either plot. Keep the account and
    # collection together when transferring collateral after maturity.
    site_lists=[y.s["animals"]]
    if y.number==1 and y.s.get("second"):
        site_lists.append(y.s["second"]["animals"])
    elif y.number==2:
        site_lists.append(y.root["animals"])
    for animals in site_lists:
        for a in animals:
            if a["id"]==aid:return animals,a
    raise e.FarmError("الحيوان غير موجود في المزرعتين.")


def timed_units(y,t):
    for name,job in list(y.s["jobs"].items()):
        if not name.startswith("build:") or t<job["end"]:continue
        key=name.split(":",1)[1]
        y.s["buildings"][key]=job["level"];del y.s["jobs"][name]
        y.s["notice"]="اكتمل بناء "+e.BUILDINGS[key][0]+"."

def repay(y,other,loan,n,why):
    n=min(n,loan[4],y.s["coins"])
    if n<=0:return 0
    move(y,other,n,why)
    left=loan[4]-n
    y.db.execute("UPDATE farm_debts SET remaining=?,state=?,extend=CASE WHEN ?=0 THEN NULL ELSE extend END WHERE id=?",
                 (left,"paid" if not left else "active",left,loan[0]))
    return n

def auto_debts(y):
    for row in y.db.execute("""SELECT id,lender,borrower,level,remaining,due,state,assets,auto,extend,at
         FROM farm_debts WHERE cid=? AND borrower=? AND state='active' AND auto=1 AND due<=? ORDER BY due,id LIMIT 5""",(y.cid,y.uid,y.t)).fetchall():
        if y.s["coins"]<=0:break
        lender=Yard(y.db,y.cid,row[1],y.t)
        if lender.s:repay(y,lender,row,min(row[4],e.MAX_COINS-lender.s["coins"]),"سداد آلي لدين متأخر حسب العقد")

def cards(y,me,warning,guest=False):
    phase,left,cycle=warning;s=y.s
    listing=[]
    for oid,who,k,n,amt in y.db.execute("SELECT id,seller,item,qty,total FROM farm_offers o WHERE cid=? AND NOT EXISTS(SELECT 1 FROM farm_guest_yards g WHERE g.cid=o.cid AND g.uid=o.seller) ORDER BY id DESC LIMIT 36",(y.cid,)):
        listing.append(dict(id=oid,seller=person(y.db,who),item=k,qty=n,total=amt,mine=who==y.uid))
    debts=[]
    for row in y.db.execute("""SELECT id,lender,borrower,level,remaining,due,state,assets,auto,extend,at
      FROM farm_debts WHERE cid=? AND (borrower=? OR lender=?) ORDER BY state IN ('active','offer') DESC,id DESC LIMIT 16""",(y.cid,y.uid,y.uid)):
        ident,lender,borrower,origin,rem,due,status,assets,auto,extend,at=row
        if status=="offer" and at+86400<y.t:status="expired"
        debts.append(dict(id=ident,other=person(y.db,borrower if lender==y.uid else lender),
                          mine=lender==y.uid,total=origin,left=rem,due=due,state=status,assets=e.decode(assets),
                          auto=bool(auto),extend=extend,late=due<=y.t))
    neighbors=[dict(key=x[0],name=x[1],**({"sale":x[2],"asking":x[3]} if x[2] else {})) for x in y.db.execute("""
        SELECT v.key,p.name,o.id,o.asking FROM farm_view_keys v JOIN farm_profiles p ON p.uid=v.uid
        LEFT JOIN farm_estates o ON o.cid=v.cid AND o.seller=v.uid AND o.status='open' AND o.created>?
        WHERE v.cid=? AND p.uid!=? ORDER BY ABS(p.serial-?),p.serial LIMIT 10""",
        (y.t-estate.LIFETIME,y.cid,y.uid,int(me["serial"])))]
    logs=[dict(at=r[0],delta=r[1],text=r[2]) for r in y.db.execute("SELECT at,amount,reason FROM farm_log WHERE cid=? AND uid=? ORDER BY id DESC LIMIT 20",(y.cid,y.uid))]
    mail=[dict(id=r[0],sender=person(y.db,r[1]),to=person(y.db,r[2]),text=r[3],at=r[4],
               mine=r[1]==y.uid,blocked=bool(r[5]),negotiation=bool(r[6])) for r in y.db.execute("""
      SELECT m.id,m.sender,m.recipient,m.text,m.at,b.owner,x.id
      FROM farm_mail m LEFT JOIN farm_mail_blocks b ON b.owner=? AND b.other=m.sender
      LEFT JOIN farm_estate_mail x ON x.id=m.id
      WHERE m.sender=? OR m.recipient=? ORDER BY m.id DESC LIMIT 22""",(y.uid,y.uid,y.uid))]
    return dict(me=me,now=y.t,coins=s["coins"],phase=phase,untilNight=0 if phase=="night" else left,
                untilDay=left if phase=="night" else 0,worldEnds=y.t+left,worldCycle=cycle,nightAlert=phase=="dusk" and s["warn"]==cycle and any(not a["inside"] for a in s["animals"]),
                wolf=s["wolf"]==cycle,notice=s["notice"],door=s["door"],work=s["work"],reset=s["reset"],
                animals=s["animals"],stock=s["stock"],buildings=s["buildings"],jobs=s["jobs"],plots=s["plots"],
                barn=e.barn(s),field=e.plots(s),stockSpace=e.space(s),locked=sorted(locked(y)),neighbors=neighbors,
                listing=[] if guest else listing,debts=[] if guest else debts,ledger=logs,mail=mail,mailLeft=max(0,MAIL_DAILY_LIMIT-mail_count(y.db,y.uid,y.t)),
                guest=guest,project={"done":True} if guest else project_view(y),
                prices={k:e.price(s,k) for k in e.BUILDINGS},yard=y.number,
                yards=2 if s.get("second") else 1,yardPrice=SECOND_YARD_PRICE,progress=progression(s),yardEpoch=s.get("yardEpoch",0),estate=estate.info(y,__import__(__name__)))

def barn_action(y,act,b):
    s=y.s
    if act=="buy_animal":
        species=b.get("species")
        if not isinstance(species,str) or species not in e.ANIMALS:raise e.FarmError("الحيوان غير موجود في السوق.")
        if len(s["animals"])>=e.barn(s):raise e.FarmError("وسّع الحظيرة أولًا.")
        n=e.ANIMALS[species][4];e.spend(s,n);y.log(-n,"شراء "+e.ANIMALS[species][0])
        s["animals"].append(e.animal(species,y.t));return
    if act in ("herd","release","door"):
        if act=="herd":
            outside=[a for a in s["animals"] if not a["inside"]]
            if outside:
                e.work(s,12)
                for a in outside:a["inside"]=True
            s["notice"]="القطيع داخل الحظيرة." if s["door"] else "القطيع داخل الحظيرة. سكّر الباب."
        if act=="release":
            if phase_public(s,y.t)=="night":raise e.FarmError("انتظر النهار قبل إخراج القطيع.")
            s["door"]=False
            for a in s["animals"]:a["inside"]=False
        if act=="door":
            closed=b.get("closed",not s["door"])
            if type(closed) is not bool:raise e.FarmError("اختر فتح باب الحظيرة أو إغلاقه.")
            if closed and any(not a["inside"] for a in s["animals"]):raise e.FarmError("أدخل الحيوانات قبل إغلاق الباب.")
            s["door"]=closed
            s["notice"]="الحظيرة مؤمّنة." if closed else "فُتح باب الحظيرة."
        return
    a=e.pet(s,b.get("id"));name,goods,qty,duration,price,value=e.ANIMALS[a["type"]]
    if act=="feed":
        if a["ready"]:raise e.FarmError("انتظر الإنتاج أو اجمعه أولًا.")
        e.take(s,"feed",1);e.work(s,12);a["ready"]=y.t+duration
    elif act=="collect":
        if not a["ready"] or a["ready"]>y.t:raise e.FarmError("الإنتاج لم يجهز بعد.")
        e.put(s,goods,qty);estate.produced(s,goods);a["ready"]=0
        if e.level(s,"feeder") and e.count(s,"feed"):
            e.take(s,"feed",1);a["ready"]=y.t+duration
    elif act=="sell_animal":
        if a["id"] in locked(y):raise e.FarmError("الحيوان مرهون؛ سدّد الدين أو غيّر الاتفاق أولًا.")
        s["animals"].remove(a);e.add(s,value);y.log(value,"بيع "+name)

def work_action(y,act,b):
    s=y.s
    if act=="plant":
        q=b.get("crop")
        if not isinstance(q,str) or q not in e.CROPS:raise e.FarmError("اختر نوع البذور.")
        used={p.get("slot",i) for i,p in enumerate(s["plots"])}
        slots=[i for i in range(e.plots(s)) if i not in used]
        if not slots:raise e.FarmError("ما فيه أرض فاضية.")
        slot=b.get("slot",slots[0])
        if type(slot) is not int or slot not in slots:raise e.FarmError("اختر قطعة أرض فاضية.")
        seed,_,sec=e.CROPS[q]
        e.take(s,seed,1);e.work(s,30);s["plots"].append(dict(id=e.ident(),slot=slot,item=q,started=y.t,end=y.t+sec-15*e.level(s,"well"),watered=False))
    elif act=="water":
        plot=next((p for p in s["plots"] if p["id"]==b.get("id")),None)
        if not e.level(s,"well"):raise e.FarmError("ابنِ البئر أولًا.")
        if plot is None or plot.get("watered") or plot["end"]<=y.t:raise e.FarmError("ما تحتاج القطعة إلى سقاية الآن.")
        e.work(s,12);plot["end"]=max(y.t+5,plot["end"]-25);plot["watered"]=True
    elif act=="harvest":
        plot=next((p for p in s["plots"] if p["id"]==b.get("id")),None)
        if plot is None or plot["end"]>y.t:raise e.FarmError("المحصول لم يجهز.")
        e.put(s,plot["item"],e.CROPS[plot["item"]][1]);estate.produced(s,plot["item"]);s["plots"].remove(plot)
        rewards.record_harvest(y)
    elif act=="build":
        key=b.get("building")
        if not isinstance(key,str) or key not in e.BUILDINGS:raise e.FarmError("المبنى غير متاح.")
        label,_,duration,limit=e.BUILDINGS[key];active="build:"+key
        if active in s["jobs"] or e.level(s,key)>=limit:raise e.FarmError("المبنى قيد البناء أو بلغ أعلى مستوى.")
        if key in ("mill","oven","dairy","gate","tractor") and e.level(s,"house")<2:raise e.FarmError("ارفع البيت إلى المستوى الثاني أولًا.")
        if key=="oven" and not e.level(s,"mill"):raise e.FarmError("ابنِ المطحنة قبل المخبز.")
        cost=e.price(s,key);e.spend(s,cost);e.work(s,70);y.log(-cost,"بناء "+label)
        s["jobs"][active]={"end":y.t+duration,"level":e.level(s,key)+1}
    elif act=="craft":
        key=b.get("recipe")
        if not isinstance(key,str) or key not in e.RECIPES:raise e.FarmError("الوصفة غير متاحة.")
        i,m,o,n,sec,building=e.RECIPES[key]
        if not e.level(s,building):raise e.FarmError("ابنِ "+e.BUILDINGS[building][0]+" أولًا.")
        if building in s["jobs"]:raise e.FarmError("المبنى يعمل؛ اجمع الدفعة أولًا.")
        e.take(s,i,m);e.work(s,44);s["jobs"][building]={"item":o,"count":n,"end":y.t+sec}
    elif act=="craft_take":
        key=b.get("building")
        if not isinstance(key,str) or key not in ("mill","oven","dairy"):raise e.FarmError("المبنى غير متاح.")
        job=s["jobs"].get(key)
        if not job or job["end"]>y.t:raise e.FarmError("الدفعة لم تجهز.")
        e.put(s,job["item"],job["count"]);estate.produced(s,job["item"]);s["jobs"].pop(key)

def exchange(y,act,b):
    s=y.s
    if act in ("buy","sell","list"):
        key=e.item(b.get("item"));qty=e.number(b.get("qty"),1,30)
        _,cost,pay=e.ITEMS[key]
        if act=="buy":e.spend(s,cost*qty);e.put(s,key,qty);y.log(-cost*qty,"شراء "+e.ITEMS[key][0])
        elif act=="sell":e.take(s,key,qty);e.add(s,pay*qty);y.log(pay*qty,"بيع "+e.ITEMS[key][0])
        else:
            total=e.number(b.get("amount"),1,5000)
            if y.db.execute("SELECT count(*) FROM farm_offers WHERE cid=? AND seller=?",(y.cid,y.uid)).fetchone()[0]>=5:
                raise e.FarmError("الحد الأعلى ٥ عروض نشطة.")
            e.take(s,key,qty)
            y.db.execute("INSERT INTO farm_offers(cid,seller,item,qty,total,at) VALUES(?,?,?,?,?,?)",(y.cid,y.uid,key,qty,total,y.t))
        return
    ident=e.number(b.get("offer"),1,2**31-1)
    row=y.db.execute("SELECT seller,item,qty,total FROM farm_offers WHERE cid=? AND id=?",(y.cid,ident)).fetchone()
    if not row:raise e.FarmError("العرض غير متاح.")
    who,key,qty,total=row
    if act=="buy_offer" and y.db.execute("SELECT 1 FROM farm_guest_yards WHERE cid=? AND uid=?",(y.cid,who)).fetchone():
        raise e.FarmError("العرض غير متاح.")
    if act=="unlist":
        if y.uid!=who:raise e.FarmError("ما تقدر تلغي عرض لاعب آخر.")
        e.put(s,key,qty)
    else:
        if y.uid==who:raise e.FarmError("هذا عرضك.")
        buyer=Yard(y.db,y.cid,who,y.t)
        e.put(s,key,qty);move(y,buyer,total,"صفقة سوق اللاعبين")
    y.db.execute("DELETE FROM farm_offers WHERE cid=? AND id=?",(y.cid,ident))

def project_view(y):
    row=y.db.execute("SELECT tier,state FROM farm_projects WHERE cid=?",(y.cid,)).fetchone()
    tier,counts=(row[0],e.decode(row[1])) if row else (0,{})
    if tier>=len(e.PROJECTS):return {"done":True,"tier":tier}
    name,need=e.PROJECTS[tier]
    return {"tier":tier,"name":name,"need":need,"current":counts}

def contribute(y,b):
    project=project_view(y)
    if project.get("done"):raise e.FarmError("اكتملت مشاريع القرية.")
    key=e.item(b.get("item"))
    if key not in project["need"]:raise e.FarmError("المشروع ما يحتاج هذا المنتج.")
    current=project["current"];left=project["need"][key]-current.get(key,0)
    if left<=0:raise e.FarmError("اكتمل هذا المورد.")
    qty=min(left,e.number(b.get("qty"),1,30))
    e.take(y.s,key,qty);current[key]=current.get(key,0)+qty
    reward=qty*(e.ITEMS[key][2]+1)
    e.add(y.s,reward);y.log(reward,"مساهمة في "+project["name"])
    done=all(current.get(k,0)>=n for k,n in project["need"].items())
    y.db.execute("""INSERT INTO farm_projects VALUES(?,?,?) ON CONFLICT(cid) DO UPDATE SET tier=excluded.tier,state=excluded.state""",
                 (y.cid,project["tier"]+int(done),e.encode({} if done else current)))
    if done:y.s["notice"]="اكتمل "+project["name"]+" بمساهمات القروب!"

def borrower_assets(y,asset_ids,amount):
    if not isinstance(asset_ids,list) or not 1<=len(asset_ids)<=3 or any(not isinstance(x,str) for x in asset_ids) or len(set(asset_ids))!=len(asset_ids):
        raise e.FarmError("اختر من حيوان واحد إلى ثلاثة كضمان قبل الموافقة.")
    taken=locked(y)
    assets=[]
    for k in asset_ids:
        if k in taken:raise e.FarmError("أحد الحيوانات مرهون بالفعل.")
        a=e.pet(y.s,k)
        assets.append({"id":a["id"],"type":a["type"],"value":e.ANIMALS[a["type"]][5]})
    if sum(x["value"] for x in assets)<amount:raise e.FarmError("قيمة الضمان أقل من المبلغ.")
    return assets

def loan_action(y,act,b):
    d=y.db
    if act=="loan_offer":
        uid,_,_=target(y,b.get("to"))
        if uid==y.uid:raise e.FarmError("ما تقدر تدين نفسك.")
        other=Yard(d,y.cid,uid,y.t)
        if blocked(y,other):raise e.FarmError("التعامل غير متاح مع هذا المزارع.")
        amount=e.number(b.get("amount"),1,min(y.s["coins"],1200),"أدخل مبلغًا متاحًا من ١ إلى ١٢٠٠.")
        due=e.number(b.get("due"),y.t+120,y.t+14*86400,"اختر تاريخًا قادمًا خلال أسبوعين.")
        total=d.execute("SELECT count(*) FROM farm_debts WHERE cid=? AND lender=? AND (state='active' OR state='offer' AND at>?)",(y.cid,y.uid,y.t-86400)).fetchone()[0]
        if total>=4:raise e.FarmError("لديك الحد الأعلى من عروض الدين النشطة.")
        d.execute("INSERT INTO farm_debts(cid,lender,borrower,level,remaining,due,state,at) VALUES(?,?,?,?,?,?,?,?)",
                  (y.cid,y.uid,uid,amount,amount,due,"offer",y.t))
        s_name=person(d,uid)["name"];y.s["notice"]="أُرسل عرض الدين إلى "+s_name+" للمراجعة."
        return
    lid=e.number(b.get("loan"),1,2**31-1)
    row=d.execute("""SELECT id,lender,borrower,level,remaining,due,state,assets,auto,extend,at
        FROM farm_debts WHERE cid=? AND id=? AND (lender=? OR borrower=?)""",(y.cid,lid,y.uid,y.uid)).fetchone()
    if row is None:raise e.FarmError("العقد غير موجود.")
    _,lender,borrower,origin,left,due,status,assets,auto,extend,at=row
    am_lender=lender==y.uid
    other=Yard(d,y.cid,borrower if am_lender else lender,y.t)
    if status=="offer":
        if act=="loan_decline":
            d.execute("UPDATE farm_debts SET state='closed' WHERE id=?",(lid,))
            return
        if act!="loan_accept" or am_lender or y.t>=min(at+86400,due):raise e.FarmError("هذا العرض غير متاح الآن.")
        if blocked(y,other):raise e.FarmError("التعامل غير متاح مع هذا المزارع.")
        tagged=borrower_assets(y,b.get("assets"),origin)
        if d.execute("SELECT count(*) FROM farm_debts WHERE cid=? AND borrower=? AND state='active'",(y.cid,y.uid)).fetchone()[0]>=3:
            raise e.FarmError("الحد الأعلى ٣ ديون نشطة.")
        move(other,y,origin,"صرف دين افتراضي بلا فوائد");other.write()
        d.execute("UPDATE farm_debts SET state='active',assets=? WHERE id=?",(e.encode([a["id"] for a in tagged]),lid))
        return
    if status!="active":raise e.FarmError("انتهى هذا العقد.")
    if not am_lender and act=="loan_pay":
        amount=e.number(b.get("amount"),1,left)
        if amount>y.s["coins"]:raise e.FarmError("رصيدك لا يكفي لهذا السداد.")
        repay(y,other,row,amount,"سداد دين افتراضي")
    elif am_lender and act in ("loan_collect","loan_auto"):
        if y.t<due:raise e.FarmError("ما حلّ موعد السداد.")
        amount=repay(other,y,row,left,"خصم عند الاستحقاق حسب العقد");other.write()
        if act=="loan_auto" and amount<left:
            d.execute("UPDATE farm_debts SET auto=1 WHERE id=?",(lid,))
            y.s["notice"]="تفعّل خصم المتبقي من العوائد القادمة حسب الاتفاق."
        elif not amount:y.s["notice"]="ما فيه رصيد متاح للخصم."
    elif am_lender and act=="loan_asset":
        if y.t<due:raise e.FarmError("الضمان لا يُنفّذ قبل موعد السداد.")
        seized=[owned_animal(other,k) for k in e.decode(assets)]
        valuation=sum(e.ANIMALS[a["type"]][5] for _,a in seized)
        if valuation<left:raise e.FarmError("قيمة الضمان لا تغطي المتبقي؛ استخدم خيارات السداد.")
        if len(y.s["animals"])+len(seized)>e.barn(y.s):raise e.FarmError("وسّع حظيرتك حتى تتسع للحيوانات المرهونة.")
        excess=valuation-left
        if excess:move(y,other,excess,"إرجاع فائض قيمة الضمان لصاحبه")
        for animals,a in seized:
            animals.remove(a);a["inside"]=True;y.s["animals"].append(a)
        other.write()
        y.log(0,"استلام ضمان بقيمة "+str(valuation))
        other.log(0,"تنفيذ الضمان المتفق عليه")
        d.execute("UPDATE farm_debts SET remaining=0,state='secured',extend=NULL WHERE id=?",(lid,))
    elif am_lender and act=="loan_extend":
        proposed=e.number(b.get("due"),max(y.t+120,due+1),max(y.t,due)+14*86400,"اختر تاريخًا بعد الموعد الحالي.")
        d.execute("UPDATE farm_debts SET extend=? WHERE id=?",(proposed,lid))
    elif not am_lender and act=="loan_extend_ok" and extend and extend>y.t:
        d.execute("UPDATE farm_debts SET due=?,auto=0,extend=NULL WHERE id=?",(extend,lid))
    else:raise e.FarmError("الخيار غير متاح في هذا العقد.")

def social(y,act,b):
    uid,_,name=target(y,b.get("to"))
    if uid==y.uid:raise e.FarmError("اختر مزارعًا آخر.")
    other=Yard(y.db,y.cid,uid,y.t)
    if act=="block":
        ids=y.s["blocked"]
        if uid in ids:
            ids.remove(uid)
            y.db.execute("DELETE FROM farm_mail_blocks WHERE owner=? AND other=?",(y.uid,uid))
            y.s["notice"]="أُلغي حظر المزارع."
        else:
            if len(ids)>=50:raise e.FarmError("وصلت إلى الحد الأعلى للحظر.")
            ids.append(uid)
            y.db.execute("INSERT OR IGNORE INTO farm_mail_blocks VALUES(?,?)",(y.uid,uid))
            y.s["notice"]="حُظر التواصل من هذا المزارع."
        return
    if blocked(y,other):raise e.FarmError("التواصل غير متاح مع هذا المزارع.")
    if act=="transfer":
        qty=e.number(b.get("amount"),1,1500)
        gift=y.db.execute("SELECT count(*),COALESCE(-sum(amount),0) FROM farm_log WHERE cid=? AND uid=? AND amount<0 AND reason LIKE 'تحويل صادر%' AND at>=?",
                          (y.cid,y.uid,y.t-86400)).fetchone()
        if gift[0]>=3 or gift[1]+qty>1500:raise e.FarmError("حد التحويل: ثلاث عمليات أو ١٥٠٠ عملة خلال ٢٤ ساعة.")
        e.spend(y.s,qty);e.add(other.s,qty)
        y.log(-qty,"تحويل صادر إلى "+name);other.log(qty,"تحويل وارد من "+person(y.db,y.uid)["name"]);other.write()
    return None

BARN={"buy_animal","feed","collect","herd","release","door","sell_animal"}
WORK_ACTIONS={"plant","water","harvest","build","craft","craft_take"}
EXCHANGE={"buy","sell","list","unlist","buy_offer"}
SOCIAL={"visit","transfer","message","block","find","mail_block"}
DEBT={"loan_offer","loan_accept","loan_decline","loan_pay","loan_collect","loan_auto","loan_asset","loan_extend","loan_extend_ok"}
MUTATIONS=(BARN|WORK_ACTIONS|EXCHANGE|SOCIAL|DEBT|estate.WRITE|{"contribute","buy_yard"})-{"find","visit"}

@contextmanager
def farm_transaction(db):
    # The live bot passes a thread-local proxy: it forwards SQLite methods but
    # not Python's context-manager protocol. A savepoint also isolates the farm
    # from other pending writes on the event-loop connection.
    db.execute("SAVEPOINT farm_action")
    try:
        yield
        db.execute("RELEASE SAVEPOINT farm_action")
    except BaseException:
        db.execute("ROLLBACK TO SAVEPOINT farm_action")
        db.execute("RELEASE SAVEPOINT farm_action")
        raise

def coin_leaderboard(db,cid,owner_id):
    # Both yards share these coins. Read the stored wallet only: no ticking,
    # rewards, transfers, or private profile serials on this path.
    rows=db.execute("""
      SELECT p.name, json_extract(y.state,'$.coins') AS coins
      FROM farm_yards y JOIN farm_profiles p ON p.uid=y.uid
      WHERE y.cid=? AND y.uid!=?
        AND NOT EXISTS(SELECT 1 FROM farm_guest_yards g WHERE g.cid=y.cid AND g.uid=y.uid)
        AND json_type(y.state,'$.coins')='integer'
      ORDER BY coins DESC,y.uid ASC LIMIT 10
    """,(cid,owner_id))
    return [{"rank":rank,"name":name,"coins":coins} for rank,(name,coins) in enumerate(rows,1)]


def dispatch(db,cid,user,name,action,body,*,is_bot_owner=False,guest=False,owner_id=None):
    if action=="leaderboard":
        if guest or type(cid) is not int or cid>=0:
            raise e.FarmError("ترتيب عملات مزرعتي متاح لأعضاء القروب فقط.")
        if type(owner_id) is not int or owner_id<=0:
            raise e.FarmError("ترتيب عملات مزرعتي غير متاح حاليًا.")
        return {"farmLeaderboard":coin_leaderboard(db,cid,owner_id)}
    t=e.now()
    if action not in MUTATIONS|SOCIAL|estate.READ|{"state","away"}:raise e.FarmError("الإجراء غير متاح.")
    if guest and action not in BARN|WORK_ACTIONS|estate.ACTIONS|{"state","away","buy","sell","unlist","visit","message","mail_block","buy_yard"}:
        raise e.FarmError("الميزة لأعضاء القروب. تقدر تدير مزرعتك وتبيع وتشتري من السوق المباشر.")
    with farm_transaction(db):
        if guest:
            db.execute("INSERT OR IGNORE INTO farm_guest_yards VALUES(?,?)",(cid,user.id))
        elif action!="away":
            db.execute("DELETE FROM farm_guest_yards WHERE cid=? AND uid=?",(cid,user.id))
        y,me=open_yard(db,cid,user,name,t,is_bot_owner=is_bot_owner)
        db.execute("INSERT OR IGNORE INTO farm_view_keys VALUES(?,?,lower(hex(randomblob(12))))",(cid,user.id))
        requested=body.get("yard",1)
        if requested==2 and not y.s.get("second") and body.get("yardEpoch") not in (None,y.s.get("yardEpoch",0)):
            if action=="away":return {"parked":True}
            if action=="state":requested=1
        if action in MUTATIONS and "yardEpoch" in body and body["yardEpoch"]!=y.s.get("yardEpoch",0):
            raise e.FarmError("تغيّر ترتيب المزارع. حدّث الصفحة قبل تنفيذ الإجراء.")
        y.select(requested)
        if action in estate.WRITE:estate.expired(db,cid,t)
        frozen=estate.frozen(y)
        if frozen and action in BARN|WORK_ACTIONS|EXCHANGE|{"contribute","loan_accept","loan_asset"}:
            raise e.FarmError("هذه المزرعة معروضة للبيع. ألغِ العرض قبل تغيير مواردها.")
        remember_balance(y.s)
        timed_units(y,t)
        session=body.get("tab")
        if isinstance(session,str) and e.INDEX_PATTERN.fullmatch(session) and session!=y.s.get("tab"):
            y.s.update(tab=session,online=0,warn=-1)
        if action=="away":
            if session==y.s.get("tab"):y.s.update(online=0,warn=-1)
            y.write()
            return {"parked":True}
        wolf=e.tick(y.s,t,body.get("visible") is True and not frozen,locked(y))
        auto_debts(y)
        if action in MUTATIONS:
            op=body.get("op")
            if not isinstance(op,str) or not e.INDEX_PATTERN.fullmatch(op):raise e.FarmError("أعد تنفيذ العملية من المزرعة.")
            previous=db.execute("SELECT action FROM farm_ops WHERE cid=? AND uid=? AND op=?",(cid,y.uid,op)).fetchone()
            if previous is None:
                if action in BARN:barn_action(y,action,body)
                elif action in WORK_ACTIONS:work_action(y,action,body)
                elif action in EXCHANGE:exchange(y,action,body)
                elif action in DEBT:loan_action(y,action,body)
                elif action=="buy_yard":buy_second_yard(y)
                elif action in estate.WRITE:estate.execute(y,action,body,__import__(__name__))
                elif action in ("message","mail_block"):mail_action(y,action,body)
                elif action in SOCIAL:social(y,action,body)
                else:contribute(y,body)
                db.execute("INSERT INTO farm_ops VALUES(?,?,?,?,?)",(cid,y.uid,op,action,t))
                db.execute("DELETE FROM farm_ops WHERE cid=? AND uid=? AND at<?",(cid,y.uid,t-7*86400))
                auto_debts(y)
        reward=rewards.evaluate(y,allow_award=not frozen)
        result=cards(y,me,wolf,guest)
        result["milestoneGift"]=reward
        if action=="find":
            uid,n,username=target(y,body.get("to"))
            if uid==y.uid:raise e.FarmError("اختر مزارعًا آخر.")
            result["found"]={"serial":f"{n:04d}","name":username}
        if action=="visit":result["visit"]=preview(y,body.get("key"))
        if action=="estate_view":result["estateView"]=estate.view(y,body,__import__(__name__))
        y.write()
        return {"farmState":result}
