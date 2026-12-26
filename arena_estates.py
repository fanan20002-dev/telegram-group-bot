"""In-game farm listings and consented, atomic transfers of a single plot."""
import re
import farm_economy as e

BUILD=(("house",2),("barn",2),("store",2),("land",2),("well",1),
       ("mill",1),("oven",1),("dairy",1),("feeder",1),("gate",1))
PRODUCTS=("wheat","tomato","egg","milk","wool","honey","flour","bread","cheese","goatmilk")
READ={"estate_view"}
WRITE={"estate_list","estate_cancel","estate_bid","estate_accept","estate_decline",
       "estate_confirm","estate_message","estate_reply"}
ACTIONS=READ|WRITE
LIFETIME=7*86400


def install(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS farm_estates(
      id TEXT PRIMARY KEY,cid INTEGER NOT NULL,seller INTEGER NOT NULL,yard INTEGER NOT NULL,
      asking INTEGER NOT NULL,created INTEGER NOT NULL,status TEXT NOT NULL,
      buyer INTEGER,paid INTEGER,closed INTEGER);
    CREATE UNIQUE INDEX IF NOT EXISTS farm_estates_one ON farm_estates(cid,seller) WHERE status='open';
    CREATE INDEX IF NOT EXISTS farm_estates_market ON farm_estates(cid,status,created);
    CREATE TABLE IF NOT EXISTS farm_estate_contracts(
      id TEXT PRIMARY KEY,listing TEXT NOT NULL,buyer INTEGER NOT NULL,price INTEGER NOT NULL,
      state TEXT NOT NULL,updated INTEGER NOT NULL,UNIQUE(listing,buyer));
    CREATE UNIQUE INDEX IF NOT EXISTS farm_estates_one_accept ON farm_estate_contracts(listing) WHERE state='accepted';
    CREATE TABLE IF NOT EXISTS farm_estate_mail(id INTEGER PRIMARY KEY,listing TEXT NOT NULL);
    """)


def progress(s):
    builds=[{"name":e.BUILDINGS[k][0]+(" مستوى "+str(level) if level>1 else ""),
             "done":e.level(s,k)>=level} for k,level in BUILD]
    made=s.get("produced",[])
    goods=[{"name":e.ITEMS[k][0],"done":k in made} for k in PRODUCTS]
    b=sum(x["done"] for x in builds);p=sum(x["done"] for x in goods)
    return dict(build=b*100//len(builds),produce=p*100//len(goods),
                eligible=b*2>=len(builds) and p*2>=len(goods),buildings=builds,products=goods)


def produced(s,key):
    if key in PRODUCTS and key not in s.get("produced",[]):
        s.setdefault("produced",[]).append(key)


def listing(db,cid,key):
    if not isinstance(key,str) or not re.fullmatch(r"[a-f0-9]{12}",key):
        raise e.FarmError("اختر عرضًا من سوق المزارع.")
    r=db.execute("""SELECT id,cid,seller,yard,asking,created,status,buyer,paid,closed
      FROM farm_estates WHERE cid=? AND id=?""",(cid,key)).fetchone()
    if not r:raise e.FarmError("عرض المزرعة غير متاح.")
    return r


def live(row,now):
    return row[6]=="open" and row[5]+LIFETIME>now


def expired(db,cid,now):
    db.execute("""UPDATE farm_estate_contracts SET state='cancelled',updated=?
      WHERE state IN ('pending','accepted') AND listing IN
      (SELECT id FROM farm_estates WHERE cid=? AND status='open' AND created<=?)""",(now,cid,now-LIFETIME))
    db.execute("UPDATE farm_estates SET status='expired',closed=? WHERE cid=? AND status='open' AND created<=?",
               (now,cid,now-LIFETIME))


def own(y):
    return y.db.execute("SELECT id,yard,asking,created FROM farm_estates WHERE cid=? AND seller=? AND status='open' AND created>?",
                        (y.cid,y.uid,y.t-LIFETIME)).fetchone()


def frozen(y):
    r=own(y)
    return bool(r and r[1]==y.number)


def scope_block(db,a,b):
    return bool(db.execute("""SELECT 1 FROM farm_mail_blocks
      WHERE (owner=? AND other=?) OR (owner=? AND other=?)""",(a,b,b,a)).fetchone())


def info(y,f):
    offers=[]
    for ident,seller,yard,price,at in y.db.execute("""SELECT id,seller,yard,asking,created FROM farm_estates
      WHERE cid=? AND status='open' AND created>? ORDER BY created DESC LIMIT 24""",(y.cid,y.t-LIFETIME)):
        offers.append(dict(id=ident,seller=f.person(y.db,seller)["name"],yard=yard,price=price,
                           mine=seller==y.uid,expires=at+LIFETIME))
    contracts=[]
    for cid,key,buyer,price,state,seller,updated,created,listing_status in y.db.execute("""SELECT c.id,c.listing,c.buyer,c.price,c.state,o.seller,c.updated,o.created,o.status
       FROM farm_estate_contracts c JOIN farm_estates o ON o.id=c.listing
       WHERE o.cid=? AND (o.seller=? OR c.buyer=?) ORDER BY c.updated DESC LIMIT 24""",(y.cid,y.uid,y.uid)):
        if state in ("pending","accepted") and (listing_status!="open" or created+LIFETIME<=y.t):
            state="cancelled"
        contracts.append(dict(id=cid,listing=key,mine=seller==y.uid,price=price,state=state,updated=updated,
             other=f.person(y.db,buyer if seller==y.uid else seller)["name"]))
    return dict(offers=offers,contracts=contracts,qualification=progress(y.s),frozen=frozen(y))


def view(y,body,f):
    row=listing(y.db,y.cid,body.get("listing"))
    if not live(row,y.t):raise e.FarmError("انتهى عرض المزرعة.")
    seller=f.Yard(y.db,y.cid,row[2],y.t)
    if seller.s is None:raise e.FarmError("المزرعة غير متاحة.")
    seller.select(row[3]);s=seller.s
    return dict(name=f.person(y.db,row[2])["name"],price=row[4],id=row[0],yard=row[3],mine=row[2]==y.uid,
                buildings=s["buildings"],animals=[{"type":a["type"],"inside":a["inside"]} for a in s["animals"]],
                plots=[{"item":p["item"],"slot":p.get("slot",i)} for i,p in enumerate(s["plots"])],
                stock=s["stock"],qualification=progress(s))


def send(y,listing_key,other,body,f):
    if other==y.uid or scope_block(y.db,y.uid,other):
        raise e.FarmError("المراسلة غير متاحة مع هذا اللاعب.")
    mid=f.mail_to(y,other,f.person(y.db,other)["name"],body.get("text"))
    y.db.execute("INSERT INTO farm_estate_mail VALUES(?,?)",(mid,listing_key))


def contract(y,key):
    if not isinstance(key,str) or not re.fullmatch(r"[a-f0-9]{12}",key):
        raise e.FarmError("اختر عقدًا من سوق المزارع.")
    row=y.db.execute("""SELECT c.id,c.listing,c.buyer,c.price,c.state,o.seller,o.yard
       FROM farm_estate_contracts c JOIN farm_estates o ON o.id=c.listing
       WHERE c.id=? AND o.cid=? AND (c.buyer=? OR o.seller=?)""",(key,y.cid,y.uid,y.uid)).fetchone()
    if not row:raise e.FarmError("العقد غير متاح.")
    return row


def execute(y,act,b,f):
    db=y.db;t=y.t
    if act=="estate_list":
        if not y.s.get("second"):raise e.FarmError("تحتاج مزرعتين حتى تبيع واحدة وتحتفظ بالأخرى.")
        if own(y):raise e.FarmError("عندك عرض مزرعة مفتوح. ألغِه أولًا.")
        if not progress(y.s)["eligible"]:raise e.FarmError("يلزم ٥٠٪ في البناء و٥٠٪ في الإنتاج لكل مزرعة تُعرض.")
        if f.locked(y)&{a["id"] for a in y.s["animals"]}:raise e.FarmError("حرر الحيوانات المرهونة قبل عرض المزرعة.")
        asking=e.number(b.get("amount"),1,e.MAX_COINS,"أدخل سعرًا صحيحًا بالعملات الافتراضية.")
        db.execute("INSERT INTO farm_estates VALUES(?,?,?,?,?,?,'open',NULL,NULL,NULL)",
                   (e.ident(),y.cid,y.uid,y.number,asking,t))
        y.s["notice"]="عُرضت المزرعة. العمل فيها يتوقف حتى البيع أو إلغاء العرض."
        return
    if act=="estate_reply":
        mid=e.number(b.get("mail"),1,2**63-1)
        src=db.execute("""SELECT m.sender,x.listing FROM farm_mail m JOIN farm_estate_mail x ON x.id=m.id
          WHERE m.id=? AND m.recipient=?""",(mid,y.uid)).fetchone()
        if not src or not live(listing(db,y.cid,src[1]),t):
            raise e.FarmError("الرد متاح فقط على رسالة عرض قائم في هذه القرية.")
        return send(y,src[1],src[0],b,f)
    if act in ("estate_cancel","estate_bid","estate_message"):
        row=listing(db,y.cid,b.get("listing"))
        if not live(row,t):raise e.FarmError("انتهى عرض المزرعة.")
        key,cid,seller,yard,asking,at,state,_,_,_=row
        if act=="estate_cancel":
            if y.uid!=seller:raise e.FarmError("إلغاء العرض للبائع فقط.")
            db.execute("UPDATE farm_estates SET status='cancelled',closed=? WHERE id=?",(t,key))
            db.execute("UPDATE farm_estate_contracts SET state='cancelled',updated=? WHERE listing=? AND state IN ('pending','accepted')",(t,key))
            y.s["notice"]="أُلغي العرض وتقدر ترجع للعمل في المزرعة."
            return
        if y.uid==seller:raise e.FarmError("هذا عرضك.")
        if act=="estate_message":return send(y,key,seller,b,f)
        if y.s.get("second"):raise e.FarmError("تحتاج مكانًا لمزرعة ثانية قبل الشراء.")
        if scope_block(db,y.uid,seller):raise e.FarmError("التعامل غير متاح مع هذا اللاعب.")
        price=e.number(b.get("amount"),1,e.MAX_COINS,"أدخل السعر المقترح بالعملات الافتراضية.")
        if y.s["coins"]<price:raise e.FarmError("رصيدك الحالي لا يغطي السعر المقترح.")
        old=db.execute("SELECT state FROM farm_estate_contracts WHERE listing=? AND buyer=?",(key,y.uid)).fetchone()
        if old and old[0]=="accepted":raise e.FarmError("العرض مقبول؛ راجع العقد الحالي بدل تعديله.")
        db.execute("""INSERT INTO farm_estate_contracts VALUES(?,?,?,?,'pending',?)
           ON CONFLICT(listing,buyer) DO UPDATE SET price=excluded.price,state='pending',updated=excluded.updated""",
                   (e.ident(),key,y.uid,price,t))
        y.s["notice"]="أرسلت اقتراح سعر. لا يخصم الرصيد قبل تأكيد الشراء."
        return
    c=contract(y,b.get("contract"))
    ident,key,buyer,price,state,seller,slot=c
    row=listing(db,y.cid,key)
    if not live(row,t) or state not in ("pending","accepted"):
        raise e.FarmError("انتهى العقد أو أُلغي.")
    if act=="estate_decline":
        db.execute("UPDATE farm_estate_contracts SET state='cancelled',updated=? WHERE id=?",(t,ident))
        y.s["notice"]="أُلغي عقد البيع."
        return
    if act=="estate_accept":
        if y.uid!=seller or state!="pending":raise e.FarmError("قبول السعر من البائع فقط.")
        if scope_block(db,buyer,seller):raise e.FarmError("التعامل غير متاح مع هذا اللاعب.")
        if db.execute("SELECT 1 FROM farm_estate_contracts WHERE listing=? AND state='accepted'",(key,)).fetchone():
            raise e.FarmError("يوجد عقد مقبول ينتظر تأكيد المشتري.")
        db.execute("UPDATE farm_estate_contracts SET state='accepted',updated=? WHERE id=?",(t,ident))
        y.s["notice"]="وافقت على السعر. ينتظر العقد تأكيد المشتري."
        return
    if act!="estate_confirm" or y.uid!=buyer or state!="accepted":
        raise e.FarmError("لا ينفذ العقد إلا بتأكيد المشتري بعد قبول البائع.")
    if scope_block(db,buyer,seller):raise e.FarmError("التعامل غير متاح مع هذا اللاعب.")
    if y.number!=1 or y.s.get("second"):raise e.FarmError("ليس لديك مكان لمزرعة ثانية.")
    if y.s["coins"]<price:raise e.FarmError("رصيدك الحالي لا يكفي. لم يخصم شيء.")
    owner=f.Yard(db,y.cid,seller,t)
    if not owner.s or not owner.s.get("second"):raise e.FarmError("المزرعة لم تعد متاحة.")
    source=owner.s["second"] if slot==2 else owner.s
    if not progress(source)["eligible"] or f.locked(owner)&{a["id"] for a in source["animals"]}:
        raise e.FarmError("تعذر نقل المزرعة. لم يخصم شيء.")
    sold={k:source[k] for k in f.YARD_FIELDS if k in source}
    sold.pop("tab",None)
    sold.update(online=0,warn=-1,warningAt=0)
    if slot==1:
        kept=owner.s["second"]
        for k in f.YARD_FIELDS:owner.s.pop(k,None)
        owner.s.update(kept)
    owner.s.pop("second")
    y.s["second"]=sold
    y.s["yardEpoch"]=y.s.get("yardEpoch",0)+1
    owner.s["yardEpoch"]=owner.s.get("yardEpoch",0)+1
    e.spend(y.s,price);e.add(owner.s,price)
    y.log(-price,"شراء مزرعة بعقد "+ident)
    owner.log(price,"بيع مزرعة بعقد "+ident)
    owner.s["notice"]="اكتمل بيع مزرعتك وأضيف السعر لمحفظتك."
    y.s["notice"]="اكتمل الشراء. المزرعة المنقولة الآن ضمن مزارعك."
    owner.write()
    db.execute("UPDATE farm_estates SET status='sold',buyer=?,paid=?,closed=? WHERE id=?",(buyer,price,t,key))
    db.execute("UPDATE farm_estate_contracts SET state=CASE WHEN id=? THEN 'sold' ELSE 'cancelled' END,updated=? WHERE listing=? AND state IN ('pending','accepted')",
               (ident,t,key))
