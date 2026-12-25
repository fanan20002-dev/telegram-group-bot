"""Saudi local prayer estimates using the solar hour-angle method.
Method parameters: Umm al-Qura (Fajr 18.5°, Isha 90 min / 120 in Ramadan).
Coordinates are approximate city centers; not official mosque schedules.
Solar equations: https://praytimes.org/docs/calculation
"""
from datetime import timedelta
from math import sin,cos,tan,asin,acos,atan,atan2,radians,degrees
import re

# Approximate city centers; city choice never reveals or queries a user's location.
CITIES={
 "riyadh":("الرياض",24.69,46.72),"makkah":("مكة المكرمة",21.43,39.83),"madinah":("المدينة المنورة",24.47,39.61),
 "jeddah":("جدة",21.49,39.19),"dammam":("الدمام",26.43,50.10),"tabuk":("تبوك",28.40,36.57),
 "hail":("حائل",27.52,41.69),"duba":("ضباء",27.35,35.70),"abha":("أبها",18.22,42.50),
 "taif":("الطائف",21.27,40.42),"buraydah":("بريدة",26.33,43.98),"hofuf":("الأحساء",25.36,49.59),
 "khobar":("الخبر",26.28,50.21),"jazan":("جازان",16.89,42.55),"najran":("نجران",17.49,44.13),
 "baha":("الباحة",20.01,41.47),"arar":("عرعر",30.98,41.04),"sakaka":("سكاكا",29.97,40.20),
 "yanbu":("ينبع",24.09,38.06),"jubail":("الجبيل",27.00,49.66),"hafr":("حفر الباطن",28.43,45.97),
 "khamis":("خميس مشيط",18.30,42.73),"unaizah":("عنيزة",26.08,43.99),"qurayyat":("القريات",31.33,37.34),
 "wajh":("الوجه",26.24,36.46),"umluj":("أملج",25.05,37.27),"haql":("حقل",29.29,34.95),
 "ula":("العلا",26.61,37.92),"rabigh":("رابغ",22.80,39.03),"kharj":("الخرج",24.15,47.33),
 "bisha":("بيشة",19.98,42.60),"ras":("الرس",25.87,43.50),"qatif":("القطيف",26.57,50.01),
 "dawadmi":("الدوادمي",24.51,44.39),"wadi":("وادي الدواسر",20.49,44.80),"majmaah":("المجمعة",25.91,45.35),
 "sharurah":("شرورة",17.49,47.11),"rafha":("رفحاء",29.62,43.49),"turaif":("طريف",31.68,38.66),
}
NAMES=("الفجر","الشروق","الظهر","العصر","المغرب","العشاء")
DEFAULT_OFFSETS=(25,10,15,10,15)
PRAY_INDEX=(0,2,3,4,5)
def norm(s):
    return re.sub(r"[^\w ]","",s.strip().lower().translate(str.maketrans("أإآىة","ااايه")))
ALIASES={norm(n):k for k,(n,*_) in CITIES.items()}
ALIASES.update({norm(a):k for a,k in [("مكة","makkah"),("مكه","makkah"),("المدينة","madinah"),("المدينه","madinah"),("الحسا","hofuf"),("الهفوف","hofuf"),("القصيم","buraydah"),("ضبا","duba"),("الجوف","sakaka"),("جيزان","jazan"),("الرياض","riyadh")]})
def city_key(text):
    s=norm(text)
    return s if s in CITIES else ALIASES.get(s)
def solar(jd):
    t=jd-2451545.0
    g=radians((357.529+0.98560028*t)%360)
    q=(280.459+0.98564736*t)%360
    l=radians((q+1.915*sin(g)+0.020*sin(2*g))%360)
    e=radians(23.439-0.00000036*t)
    ra=(degrees(atan2(cos(e)*sin(l),cos(l)))/15)%24
    dec=asin(sin(e)*sin(l))
    eq=((q/15-ra+12)%24)-12
    return dec,eq
def timings(day,city,ramadan=False):
    _,lat,lon=CITIES[city];lat=radians(lat)
    # Julian day at UTC midnight. Iterate apparent solar coordinates per event.
    jd=day.toordinal()+1721424.5
    def solve(kind,guess):
        for _ in range(3):
            dec,eq=solar(jd+(guess-3)/24)
            noon=12+3-lon/15-eq
            if kind=="noon":guess=noon+1/60;continue
            alt=radians(-18.5 if kind=="fajr" else -.833)
            if kind=="asr":alt=atan(1/(1+tan(abs(lat-dec))))
            hour=degrees(acos(max(-1,min(1,(sin(alt)-sin(lat)*sin(dec))/(cos(lat)*cos(dec))))))/15
            guess=noon-hour if kind in ("fajr","rise") else noon+hour
        return int(guess*60+.5)
    fajr=solve("fajr",5);rise=solve("rise",6);noon=solve("noon",12)
    asr=solve("asr",15);maghrib=solve("set",18)
    isha=maghrib+(120 if ramadan else 90)
    return (fajr,rise,noon,asr,maghrib,isha)
def fmt(minutes):
    h,m=divmod(minutes%1440,60)
    return f"{h%12 or 12:02d}:{m:02d} {'صباحًا' if h<12 else 'مساءً'}"
def rows(times,offsets):
    offs=dict(zip(PRAY_INDEX,offsets))
    return [(n,fmt(t),fmt(t+offs[i]) if i in offs else "—") for i,(n,t) in enumerate(zip(NAMES,times))]
def countdown(at,city,ramadan_for):
    day=at.date();current=at.hour*60+at.minute
    ts=timings(day,city,ramadan_for(day))
    for idx in PRAY_INDEX:
        if ts[idx]>=current:
            delta=ts[idx]-current
            return NAMES[idx],delta
    nxt=day+timedelta(days=1)
    return NAMES[0],1440-current+timings(nxt,city,ramadan_for(nxt))[0]
