"""Original navy/gold study tracker and green/gold Saudi prayer cards."""
import base64
import io
import zlib
from functools import lru_cache
from PIL import Image, ImageDraw, ImageFont, features
from student_font import FONT_ZLIB_B64

NAVY="#142F4C"; GOLD="#CBA75C"; PAPER="#F8FAFC"; GREEN="#167653"; DARK_GREEN="#124B38"
LIGHT="#E8EEF5"; MUTED="#65788B"; BRONZE="#80611E"
@lru_cache(maxsize=1)
def font_bytes():
    return zlib.decompress(base64.b64decode(FONT_ZLIB_B64))
def font(size):
    return ImageFont.truetype(io.BytesIO(font_bytes()),size,layout_engine=ImageFont.Layout.RAQM)
def fit(draw,text,box,size=34,color=NAVY,minimum=16):
    text=str(text or "").replace("\n"," ")
    if not text:return
    x0,y0,x1,y1=box
    for s in range(size,minimum-1,-2):
        f=font(s);bb=draw.textbbox((0,0),text,font=f)
        if bb[2]-bb[0]<=x1-x0-12 and bb[3]-bb[1]<=y1-y0-5:break
    while text and bb[2]-bb[0]>x1-x0-12:
        text=text[:-1];bb=draw.textbbox((0,0),text+"…",font=f)
    if text and bb!=draw.textbbox((0,0),text,font=f):text+="…"
    bb=draw.textbbox((0,0),text,font=f)
    draw.text(((x0+x1-bb[0]-bb[2])/2,(y0+y1-bb[1]-bb[3])/2),text,fill=color,font=f)
def frame(w,h,theme=NAVY):
    if not features.check("raqm"):
        raise RuntimeError("Arabic shaping support unavailable in Pillow")
    im=Image.new("RGB",(w,h),theme);d=ImageDraw.Draw(im)
    d.rounded_rectangle((13,13,w-14,h-14),radius=50,fill=GOLD)
    d.rounded_rectangle((20,20,w-21,h-21),radius=44,fill=theme)
    d.rounded_rectangle((28,28,w-29,h-29),radius=36,fill=PAPER)
    return im,d
def circle(d,x,y,r,done,outline):
    d.ellipse((x-r,y-r,x+r,y+r),fill=GREEN if done else "#FFFFFF",outline=GREEN if done else outline,width=3)
    if done:d.line([(x-r*.55,y),(x-r*.12,y+r*.42),(x+r*.6,y-r*.48)],fill="white",width=4,joint="curve")
def output(im,name,kind):
    out=io.BytesIO()
    if kind=="PNG":im.save(out,kind,optimize=True)
    else:im.save(out,kind,quality=95,subsampling=0,optimize=True)
    out.seek(0);out.name=name;return out
def tracker_image(data,png=False):
    w,h=1800,1180;im,d=frame(w,h)
    d.rounded_rectangle((58,52,w-58,174),radius=26,fill=NAVY)
    fit(d,"جدول متابعة الأعمال الفصلية",(80,61,w-80,165),56,"#F3D995")
    for i,(label,key) in enumerate([("المستوى الدراسي","level"),("التخصص","major"),("الاسم","name")]):
        x=60+i*562
        d.rounded_rectangle((x,198,x+544,292),radius=15,fill="#E8EEF5")
        fit(d,label,(x,200,x+544,235),25,MUTED)
        fit(d,data.get(key) or "ــــــــ",(x+8,236,x+536,288),36)
    # Left-to-right placement; subject is rightmost, matching the user's reference.
    edges=[60,260,476,1060,1400,1740]
    titles=["الواجبات","المحاضرة المباشرة","جدول المتابعة","المحاضرة / المناقشة","اسم المادة"]
    for j,label in enumerate(titles):
        d.rounded_rectangle((edges[j]+3,316,edges[j+1]-3,384),radius=12,fill=NAVY)
        fit(d,label,(edges[j]+4,320,edges[j+1]-4,380),30,"#F3D995")
    for i,s in enumerate(data["subjects"]):
        y=400+i*111
        for j in range(5):
            d.rounded_rectangle((edges[j]+3,y,edges[j+1]-3,y+101),radius=12,fill=LIGHT if i%2==0 else "#F0F4F8",outline="#D7E0EA",width=2)
        fit(d,s["name"] or "ــــــــ",(1408,y+2,1732,y+99),34)
        for k,key in enumerate(("lecture","discussion")):
            box=(1068,y+6+k*47,1392,y+46+k*47)
            d.rounded_rectangle(box,radius=8,fill="#FFFAEB" if k==0 else "#FFFFFF",outline=GOLD if k==0 else "#B8C8D6",width=2)
            fit(d,s[key] or "ــــــــ",box,27)
        for k in range(28):
            row,col=divmod(k,14)
            # Week 1 starts at right, preserving two complete rows.
            circle(d,1035-41*col,y+27+47*row,15,bool(s["follow"]&(1<<k)),NAVY if row==0 else GOLD)
        for j,key in enumerate(["homework","live"]):
            step=(edges[j+1]-edges[j])/3
            for k in range(3):
                circle(d,int(edges[j+1]-step*(k+.5)),y+50,22,bool(s[key]&(1<<k)),GOLD if j==0 else NAVY)
    d.rounded_rectangle((60,1080,w-60,1127),radius=12,fill="#E8EEF5")
    fit(d,"الدائرة الخضراء تعني إنجاز العمل",(75,1082,w-75,1124),27,GREEN)
    return output(im,"جدول_متابعة_الأعمال.png" if png else "study.jpg","PNG" if png else "JPEG")
def prayer_image(city,date_label,hijri_label,rows):
    w,h=1080,1050;im,d=frame(w,h,DARK_GREEN)
    d.rounded_rectangle((55,50,w-55,246),radius=24,fill=DARK_GREEN)
    fit(d,"مواقيت الصلاة",(75,62,w-75,123),48,"#F3D995")
    fit(d,city+"  |  السعودية",(75,130,w-75,185),40,"#FFFFFF")
    fit(d,date_label+"  |  "+hijri_label,(75,186,w-75,235),30,"#F3D995")
    edges=[55,370,680,1025]
    for i,label in enumerate(["الإقامة","الوقت / الأذان","الصلاة"]):
        d.rounded_rectangle((edges[i]+4,270,edges[i+1]-4,334),radius=12,fill=DARK_GREEN)
        fit(d,label,(edges[i],275,edges[i+1],329),35,"#FFFFFF")
    for j,(name,adhan,iqama) in enumerate(rows):
        y=350+j*91
        for i,label in enumerate([iqama,adhan,name]):
            d.rounded_rectangle((edges[i]+4,y,edges[i+1]-4,y+82),radius=12,fill="#E1EFE7" if j%2==0 else "#F0F4F8")
            fit(d,label,(edges[i]+4,y,edges[i+1]-4,y+82),35,DARK_GREEN if i!=1 else NAVY)
    fit(d,"الحساب الفلكي بطريقة أم القرى",(65,910,w-65,956),29,DARK_GREEN)
    fit(d,"الإقامة تقديرية حسب المدة المحددة وقد تختلف بين المساجد",(65,961,w-65,1012),26,BRONZE)
    return output(im,"prayer.jpg","JPEG")

def gpa_image(terms,result):
    """Four linked academic terms, navy and gold, matching the study tracker."""
    details=[(i,t) for i,t in enumerate(terms) if t.get("mode")=="courses" and any(any(c.values()) for c in t["courses"])]
    w,h=1200,980+len(details)*455;im,d=frame(w,h)
    d.rounded_rectangle((55,50,w-55,252),radius=24,fill=NAVY)
    fit(d,"حاسبة المعدل الجامعي",(65,55,w-65,126),50,"#F3D995")
    fit(d,(result.get("final") or "—")+" / 5.00",(65,128,w-65,200),62,"#FFFFFF")
    fit(d,"المعدل التراكمي",(65,202,w-65,246),31,"#F3D995")
    edges=[60,350,580,890,1140]
    for i,label in enumerate(["المعدل التراكمي","الساعات","المعدل الفصلي","الفصل الدراسي"]):
        d.rounded_rectangle((edges[i]+5,282,edges[i+1]-5,356),radius=13,fill=NAVY)
        fit(d,label,(edges[i],285,edges[i+1],353),33,"#F3D995")
    for j,t in enumerate(terms):
        y=373+j*110
        labels=[result["cumulative"][j] or "—",str(result["semester_hours"][j]) if result["semester_hours"][j] else "—",result["semester"][j] or "—",("الأول","الثاني","الثالث","الرابع")[j]]
        for i,label in enumerate(labels):
            d.rounded_rectangle((edges[i]+5,y,edges[i+1]-5,y+96),radius=12,fill="#E1EFE7" if i==0 else LIGHT)
            fit(d,label,(edges[i]+5,y,edges[i+1]-5,y+96),39,GREEN if i==0 else NAVY)
    d.rounded_rectangle((60,820,w-60,890),radius=15,fill=NAVY)
    fit(d,"مجموع الساعات المحتسبة: "+str(result["total_hours"]),(75,822,w-75,888),35,"#F3D995")
    fit(d,"الحساب مرجح بالساعات ويتضمن المواد المكتملة فقط",(65,905,w-65,946),27,BRONZE)
    for k,(i,t) in enumerate(details):
        y=970+k*455
        d.rounded_rectangle((60,y,w-60,y+58),radius=12,fill=NAVY)
        fit(d,"مواد الفصل "+("الأول","الثاني","الثالث","الرابع")[i],(65,y,w-65,y+58),33,"#F3D995")
        cols=[60,232,465,650,1140]
        for j,label in enumerate(["التقدير","الدرجة / 100","الساعات","اسم المادة"]):
            d.rounded_rectangle((cols[j]+3,y+66,cols[j+1]-3,y+105),radius=8,fill=NAVY)
            fit(d,label,(cols[j],y+66,cols[j+1],y+105),23,"#F3D995")
        for r,c in enumerate(t["courses"]):
            yy=y+111+r*52
            values=[result["grades"][i][r] or "—",c["score"] or "—",c["hours"] or "—",c["name"] or ("المادة "+str(r+1))]
            for j,value in enumerate(values):
                d.rounded_rectangle((cols[j]+3,yy,cols[j+1]-3,yy+47),radius=8,fill=LIGHT)
                fit(d,value,(cols[j]+3,yy,cols[j+1]-3,yy+47),26)
    return output(im,"المعدل_الجامعي.png","PNG")
