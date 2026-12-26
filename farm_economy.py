"""Economy and timing for the group farm. All balances are fictional integers."""
import json
import re
import time
import uuid

START=500
WORK=1200
WORK_RESET=7200
WORLD=24*60*60
SAUDI_OFFSET=3*60*60
NIGHT=21*60*60
DAY=1*60*60
DUSK=NIGHT-120
MAX_COINS=99_999_999

# label, item, produce count, seconds, buy, collateral appraisal
ANIMALS={
 'sheep':('غنمة','wool',2,20*60,145,105),
 'hen':('دجاجة','egg',2,10*60,92,65),
 'cow':('بقرة','milk',3,45*60,310,235),
 'goat':('ماعز','goatmilk',2,25*60,175,125),
 'bee':('خلية نحل','honey',2,60*60,220,165),
}
ITEMS={
 'feed':('علف',10,3),'seed_wheat':('بذور قمح',7,2),'seed_tomato':('بذور طماطم',10,3),
 'wheat':('قمح',14,8),'tomato':('طماطم',18,12),'egg':('بيض',13,9),'milk':('حليب',22,16),
 'goatmilk':('حليب ماعز',19,13),'wool':('صوف',17,12),'honey':('عسل',28,22),
 'flour':('دقيق',23,17),'bread':('خبز',32,25),'cheese':('جبن',39,32),'wood':('خشب',15,6),
}
# label, base price, built time seconds, max level
BUILDINGS={
 'house':('البيت',140,180,3),'barn':('الحظيرة',150,180,4),'store':('المخزن',110,90,5),
 'land':('الأرض',120,90,5),'well':('البئر',105,75,3),'mill':('المطحنة',300,150,1),
 'oven':('المخبز',260,120,1),'dairy':('معمل الألبان',340,180,1),
 'feeder':('المعلف الآلي',210,135,1),'gate':('الباب الآلي',200,100,1),'tractor':('الجرّار',420,180,1),
}
CROPS={'wheat':('seed_wheat',3,90),'tomato':('seed_tomato',3,150)}
# input, count, output, count, duration, building
RECIPES={'flour':('wheat',3,'flour',2,900,'mill'),
         'bread':('flour',2,'bread',2,720,'oven'),
         'cheese':('milk',3,'cheese',2,1200,'dairy'),
         'feed':('wheat',2,'feed',3,180,'mill')}
PROJECTS=[('سوق القرية',{'egg':12,'wheat':15,'wood':8}),('المخبز المشترك',{'flour':20,'egg':15,'milk':12}),('منحل القرية',{'honey':18,'bread':18,'wood':15})]
INDEX_PATTERN=re.compile(r"[0-9A-Za-z_-]{12,64}\Z")
AR_DIGITS=str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹","01234567890123456789")


class FarmError(Exception):
    pass


def ident():return uuid.uuid4().hex[:12]
def now():return int(time.time())
def encode(value):return json.dumps(value,ensure_ascii=False,separators=(",",":"))
def decode(value):return json.loads(value)
def number(value,low,high,error="أدخل رقمًا صالحًا."):
    if type(value) is not int or not low<=value<=high:raise FarmError(error)
    return value

def label_safe(name):
    return re.sub(r"[\u0000-\u001f\u007f\u202a-\u202e\u2066-\u2069]","",str(name or "مزارع")).strip()[:55] or "مزارع"

def animal(species,t,first=False):
    return {"id":ident(),"type":species,"ready":t+(180 if first else 0),"inside":True}

def start(t):
    return dict(coins=START,animals=[animal(k,t,True) for k in ("sheep","sheep","sheep","hen","hen","cow")],
                buildings={k:int(k in ("house","barn","store","land")) for k in BUILDINGS},
                stock={"feed":8,"seed_wheat":4,"seed_tomato":2,"wood":3},
                plots=[],jobs={},work=WORK,reset=t+WORK_RESET,door=True,online=0,warn=-1,
                warningAt=0,wolf=-1,notice="",blocked=[],historyVersion=1)

def count(s,key):return int(s["stock"].get(key,0))
def level(s,key):return int(s["buildings"].get(key,0))
def space(s):return 24+24*level(s,'store')-sum(s["stock"].values())
def barn(s):return 2+4*level(s,'barn')
def plots(s):return 2+2*level(s,'land')
def take(s,key,n):
    if count(s,key)<n:raise FarmError("المخزون غير كافٍ.")
    s["stock"][key]=count(s,key)-n
def put(s,key,n):
    if space(s)<n:raise FarmError("المخزن ممتلئ. بع بعض المنتجات أو وسّعه.")
    s["stock"][key]=count(s,key)+n
def work(s,seconds):
    seconds=max(1,seconds-(8 if level(s,"tractor") else 0))
    if s["work"]<seconds:raise FarmError("نفد وقت العمل. المحفظة والتجميع متاحان حتى يتجدد.")
    s["work"]-=seconds
def price(s,k):return BUILDINGS[k][1]*max(1,level(s,k))
def spend(s,n):
    if s["coins"]<n:raise FarmError("رصيدك لا يكفي.")
    s["coins"]-=n
def add(s,n):
    if s["coins"]+n>MAX_COINS:raise FarmError("بلغت المحفظة حدّها.")
    s["coins"]+=n
def item(key):
    if not isinstance(key,str) or key not in ITEMS:raise FarmError("المنتج غير متاح.")
    return key
def pet(s,asset_id):
    p=next((a for a in s["animals"] if a["id"]==asset_id),None)
    if p is None:raise FarmError("الحيوان غير موجود.")
    return p
def world_clock(t):
    """Saudi wall clock; one night identity spans 21:00 through the next date at 01:00."""
    date,part=divmod(t+SAUDI_OFFSET,WORLD)
    if part<DAY:
        return "night",DAY-part,date-1
    if part>=NIGHT:
        return "night",WORLD-part+DAY,date
    return ("dusk" if part>=DUSK else "day",NIGHT-part,date)


def tick(s,t,visible,locked):
    if t>=s['reset']:
        s["work"]=WORK;s["reset"]=t+WORK_RESET
    phase,left,cycle=world_clock(t)
    old=s["online"]
    # Link dusk exposure to a continuous, visible visit. A closed/backgrounded
    # client cannot cause a loss on its later return.
    if visible:
        if old and t-old>32:s["warn"]=-1
        s["online"]=t
        outside=[a for a in s["animals"] if not a["inside"]]
        if outside and phase=="dusk" and s["warn"]!=cycle:
            s["warn"]=cycle;s["warningAt"]=t
        if phase=="night" and level(s,'gate'):
            for a in s["animals"]:a["inside"]=True
            s["door"]=True
        elif (phase=="night" and old and t-old<=32 and s["warn"]==cycle and s["wolf"]!=cycle
              and t-s["warningAt"]>=25):
            targets=[a for a in s["animals"] if (not a["inside"] or not s["door"]) and a["id"] not in locked]
            s["wolf"]=cycle
            if targets:
                a=targets[0];s["animals"].remove(a)
                s["notice"]="الذئب هجم في الليل. خسرت "+ANIMALS[a["type"]][0]+"؛ أمّن بقية الحيوانات وكمل."
    return phase,left,cycle
