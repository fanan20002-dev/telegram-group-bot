"""Original color calendar card rendered locally from deterministic date data.
Seven-column grid and individually rasterized Arabic labels; no downloads, font
installation or Arabic shaping library needed in Render's running environment.
"""
from datetime import timedelta
from functools import lru_cache
import base64
import io
from PIL import Image, ImageDraw
from calendar_art_assets import ATLAS_PNG, RECTS

NAVY="#142F4C"; GOLD="#CBA75C"; PAPER="#F8FAFC"; INK="#142F4C"
FRIDAY="#DDEFE4"; TODAY="#167653"; LIGHT="#E8EEF5"; BRONZE="#80611E"
AR=str.maketrans("0123456789","٠١٢٣٤٥٦٧٨٩")
G_MONTHS=("يناير","فبراير","مارس","أبريل","مايو","يونيو","يوليو","أغسطس","سبتمبر","أكتوبر","نوفمبر","ديسمبر")
H_MONTHS=("محرم","صفر","ربيع الأول","ربيع الآخر","جمادى الأولى","جمادى الآخرة","رجب","شعبان","رمضان","شوال","ذو القعدة","ذو الحجة")
WEEK=("الأحد","الاثنين","الثلاثاء","الأربعاء","الخميس","الجمعة","السبت")
_ATLAS=None
def atlas():
    global _ATLAS
    if _ATLAS is None:
        with Image.open(io.BytesIO(base64.b64decode(ATLAS_PNG))) as im:_ATLAS=im.convert("L")
    return _ATLAS
@lru_cache(maxsize=160)
def glyph(label):
    if label in RECTS:return atlas().crop(RECTS[label])
    if label=="/":return Image.new("L",(5,58),255)
    if label=="—":return Image.new("L",(44,5),255)
    if all(c in "0123456789٠١٢٣٤٥٦٧٨٩" for c in label):
        return combine([glyph(c) for c in label],gap=5)
    raise ValueError("Unknown calendar label: "+label)
def combine(masks,gap=20):
    h=max(m.height for m in masks);w=sum(m.width for m in masks)+gap*(len(masks)-1)
    im=Image.new("L",(w,h));x=0
    for m in masks:
        im.paste(m,(x,(h-m.height)//2));x+=m.width+gap
    return im
def paint(im,mask,cx,cy,scale,color,max_width=None,max_height=None):
    ratio=min(scale,max_width/mask.width if max_width else scale,max_height/mask.height if max_height else scale)
    size=(max(1,round(mask.width*ratio)),max(1,round(mask.height*ratio)))
    layer=mask.resize(size,Image.Resampling.LANCZOS)
    x=round(cx-layer.width/2);y=round(cy-layer.height/2)
    im.paste(color,(x,y,x+layer.width,y+layer.height),layer)
def month_masks(first,last,basis,hijri):
    values=[]
    for i in range((last-first).days+1):
        d=first+timedelta(days=i)
        if basis=="h":
            try:y,m,_=hijri(d)
            except ValueError:continue
            value=(y,m)
        else:value=(d.year,d.month)
        if not values or values[-1]!=value:values.append(value)
    if not values:return glyph("—")
    labels=[]
    for y,m in values:
        names=H_MONTHS if basis=="h" else G_MONTHS
        year=str(y).translate(AR) if basis=="h" else str(y)
        # Visual left-to-right placement of a right-to-left month/year phrase.
        labels.append(combine([glyph("هـ" if basis=="h" else "م"),glyph(year),glyph(names[m-1])],gap=16))
    parts=[]
    for label in reversed(labels):
        if parts:parts.append(glyph("/"))
        parts.append(label)
    return combine(parts,gap=28)
def layout_days(first,last):
    days=[None]*((first.weekday()+1)%7)+[first+timedelta(days=i) for i in range((last-first).days+1)]
    return days+[None]*((-len(days))%7)
def calendar_photo(first,last,today,basis,hijri):
    days=layout_days(first,last);weeks=len(days)//7
    W=1080;pad=66;gap=11;cw=(W-2*pad-6*gap)//7;ch=126
    grid_y=330;grid_end=grid_y+weeks*(ch+gap)-gap;footer_y=grid_end+24
    H=footer_y+109
    im=Image.new("RGB",(W,H),NAVY);dr=ImageDraw.Draw(im)
    dr.rounded_rectangle((14,14,W-15,H-15),radius=48,fill=GOLD)
    dr.rounded_rectangle((21,21,W-22,H-22),radius=42,fill=NAVY)
    dr.rounded_rectangle((28,28,W-29,H-29),radius=36,fill=PAPER)
    dr.rounded_rectangle((pad,54,W-pad,244),radius=30,fill=NAVY)
    paint(im,glyph("التقويم الهجري والميلادي"),W/2,91,.35,"#F3D995",max_width=900,max_height=43)
    paint(im,month_masks(first,last,"g",hijri),W/2,148,.66 if basis=="g" else .48,"#FFFFFF",max_width=905,max_height=69)
    paint(im,month_masks(first,last,"h",hijri),W/2,208,.49 if basis=="g" else .58,"#F3D995",max_width=905,max_height=58)
    for col,label in enumerate(WEEK):
        x=pad+col*(cw+gap);fill=TODAY if col==5 else "#294661"
        dr.rounded_rectangle((x,265,x+cw-1,318),radius=13,fill=fill)
        paint(im,glyph(label),x+cw/2,291,.34,"#FFFFFF",max_width=cw-13,max_height=33)
    for idx,d in enumerate(days):
        row,col=divmod(idx,7);x=pad+col*(cw+gap);y=grid_y+row*(ch+gap)
        if d is None:continue
        highlight=d==today;bg=TODAY if highlight else FRIDAY if col==5 else LIGHT
        dr.rounded_rectangle((x,y,x+cw-1,y+ch-1),radius=15,fill=bg,outline=GOLD if highlight else None,width=3 if highlight else 1)
        try:hday=str(hijri(d)[2]).translate(AR)
        except ValueError:hday="—"
        paint(im,glyph(str(d.day)),x+cw/2,y+39,.78,"#FFFFFF" if highlight else INK,max_width=cw-16,max_height=65)
        paint(im,glyph(hday),x+cw/2,y+96,.54,"#F9DE9E" if highlight else BRONZE,max_width=cw-15,max_height=46)
    # Compact two-color legend in the approved frame.
    dr.rounded_rectangle((pad,footer_y,W-pad,footer_y+57),radius=16,fill="#EDF1F5")
    paint(im,glyph("الميلادي بالأعلى"),W*.245,footer_y+29,.34,INK,max_width=280,max_height=31)
    paint(im,glyph("الهجري بالأسفل"),W*.53,footer_y+29,.34,BRONZE,max_width=280,max_height=31)
    dr.rounded_rectangle((int(W*.71),footer_y+8,int(W*.865),footer_y+49),radius=11,fill=TODAY)
    paint(im,glyph("اليوم"),W*.7875,footer_y+28,.33,"#FFFFFF",max_height=30,max_width=110)
    # Telegram photos are displayed at chat width; upload a crisp JPEG.
    bio=io.BytesIO();im.save(bio,"JPEG",quality=94,subsampling=0,optimize=True)
    bio.seek(0);bio.name="calendar.jpg";return bio
