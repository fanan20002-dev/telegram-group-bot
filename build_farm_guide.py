"""Render the Arabic in-game manual and an equivalent standalone PDF."""
import html
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont

PAGES=[
 ("ابدأ مزرعتك",[
  ("الدخول للمزرعة","من القروب افتح /games، ثم الألعاب التفاعلية، واختر مزرعة القروب. تفتح مزرعتك الخاصة بهذا القروب، واسمك ورقمك الثابت ظاهرين أعلى الشاشة."),
  ("هدية البداية","تبدأ بـ ٥٠٠ عملة افتراضية، و٣ أغنام، ودجاجتين، وبقرة، وأربع قطع أرض. عندك حظيرة ومخزن وبذور وعلف للبداية."),
  ("أول محصول","من تبويب المزرعة اضغط ازرع قمحًا أو ازرع طماطم. بعد اكتمال عداد القطعة، اضغط احصد. يذهب المحصول إلى المخزن ثم تقدر تبيعه أو تستخدمه للتصنيع."),
  ("أول إنتاج حيواني","من الحيوانات، اجمع الدفعة الجاهزة، ثم قدّم العلف حتى تبدأ دفعة جديدة. الدجاج يعطي بيضًا، والأغنام صوفًا، والبقرة حليبًا. تقدر لاحقًا تشتري ماعز ونحل."),
  ("الحفظ والعدادات","قفل النافذة ما يحذف مزرعتك أو عملاتك. المحصول والدفعة الجاهزة ينتظرونك. وقت العمل منفصل: يتجدد بعد ساعتين، ولا يمنع الجمع والسداد عند انتهائه.")]),
 ("ابنِ وبِع وحمِ القطيع",[
  ("النهار والليل","منظر المزرعة يتحوّل مع الوقت. وقت الغروب يظهر تحذير إذا بقيت حيوانات في المرعى، ومع تشغيل الصوت تسمع العواء. اضغط إدخال القطيع ثم سكّر باب الحظيرة."),
  ("إذا تأخرت","إذا تجاهلت التحذير وأنت موجود، قد تخسر حيوانًا واحدًا في تلك الليلة وتكمل اللعب. انقطاع الاتصال أو إغلاق اللعبة لا يسبب هجومًا. الباب الآلي يؤمّن القطيع عند زيارة المزرعة في الليل."),
  ("التوسّع والتصنيع","وسّع الأرض لقطع زرع أكثر، والمخزن لمنتجات أكثر، والحظيرة لحيوانات أكثر. طوّر البيت ليفتح المطحنة والمخبز ومعمل الألبان. تعرض كل ترقية سعرها وعداد بنائها."),
  ("سوق القرية","تشتري وتبيع مباشرة بالسعر الظاهر. وتقدر تعرض دفعة منتجات بسعر تختاره في سوق اللاعبين. البضاعة تُحجز إلى أن تُباع أو تلغي العرض وترجعها إلى مخزن يتسع لها."),
  ("مشروع القرية","ساهم بالمنتجات المطلوبة في المشروع المشترك. تحصل على مكافأة بقدر المساهمة، ويظهر أثر البناء في خريطة القروب بعد اكتماله.")]),
 ("المحفظة والجيران",[
  ("التحويل بالرقم الثابت","في المحفظة اختر حوّل برقم المزارع. أدخل الرقم الرباعي، راجع الاسم والمبلغ ثم أكّد. الرقم ثابت لحسابك. حد التحويل ثلاث دفعات أو ١٬٥٠٠ عملة خلال ٢٤ ساعة داخل القروب."),
  ("الدين الافتراضي","عرض الدين يبين المبلغ وتاريخ السداد. ما ينتقل المبلغ إلا بعد قبول المستلم واختيار الحيوانات المرهونة. العقد دون فوائد، ويمكن تسديد جزء من المتبقي من المحفظة."),
  ("عند التأخر","للدائن اختيار خصم المتاح، أو تشغيل الخصم الآلي عند توفر الرصيد، أو استلام الحيوانات المرهونة بالاتفاق وإرجاع فرق القيمة، أو اقتراح تمديد يقبله المدين. لا سحب من رصيد سالب أو من ممتلكات غير مرهونة."),
  ("زيارة الجيران","أرقام وأسماء الجيران تظهر على الخريطة داخل نفس القروب. الزيارة للمشاهدة فقط: ما تقدر تحصد أو تأخذ من أحد. الرسائل خاصة داخل المزرعة، وتقدر تحظر التواصل من لاعب."),
  ("قاعدة مهمة","كل الرصيد والمنتجات افتراضية، ولا تُسحب كنقود حقيقية ولا تتحول إلى نقاط الألقاب. إذا اختفت الأصوات، اضغط زر الصوت داخل المزرعة.")])
]
AUDIO=[
 ("عواء الذئب | betchkal","https://freesound.org/people/betchkal/sounds/500646/"),
 ("الهواء | cribbler","https://freesound.org/people/cribbler/sounds/380379/"),
 ("الأغنام | Yuval","https://freesound.org/people/Yuval/sounds/210511/"),
 ("الدجاج | elricadavis","https://freesound.org/people/elricadavis/sounds/764586/"),
 ("البقرة | manofham","https://freesound.org/people/manofham/sounds/700378/"),
 ("الماعز | satoristudios3","https://freesound.org/people/satoristudios3/sounds/677218/"),
]
def make_html():
    sections="".join("<section class='card'><h2>"+html.escape(x)+"</h2>"+''.join("<h3>"+html.escape(n)+"</h3><p>"+html.escape(s)+"</p>" for n,s in group)+"</section>" for x,group in PAGES)
    links="".join("<li><a href='"+url+"'>"+html.escape(label)+"</a></li>" for label,url in AUDIO)
    return """<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>دليل مزرعة القروب</title><link rel="stylesheet" href="/farm/style.css?v=1"></head><body><main><header class="mast"><div><small>دليل اللاعب الجديد</small><h1>مزرعة القروب</h1></div></header>"""+sections+"""<details class='card'><summary>مصادر الأصوات المسجلة، جميعها CC0</summary><ul>"""+links+"</ul></details></main></body></html>\n"

def draw_pdf(path):
    fontroot=Path('/usr/share/fonts/truetype/noto')
    C=lambda filename,size:ImageFont.truetype(str(fontroot/filename),size,layout_engine=ImageFont.Layout.RAQM)
    title=C('NotoSansArabic-Bold.ttf',52); sub=C('NotoSansArabic-Bold.ttf',35)
    mid=C('NotoSansArabic-Bold.ttf',27); body=C('NotoSansArabic-Regular.ttf',25)
    fsmall=C('NotoSansArabic-Regular.ttf',21)
    W,H=1100,1540
    art=[]
    for i,(part,entries) in enumerate(PAGES,1):
        im=Image.new('RGB',(W,H),'#f5f0df');dr=ImageDraw.Draw(im)
        dr.rounded_rectangle((34,36,W-34,H-36),radius=24,outline='#b1945f',width=3)
        dr.rounded_rectangle((59,59,W-59,231),radius=20,fill='#16372b')
        dr.ellipse((89,96,174,181),fill='#d4b16a',outline='#f6db91',width=3)
        for n in range(3):dr.ellipse((110+n*4,112+n*6,153-n*4,164-n*6),outline='#513b26',width=2)
        dr.text((W-92,114),'مزرعة القروب',font=title,fill='#ffedbb',anchor='ra',direction='rtl')
        dr.text((W-92,183),'دليل اللاعب الجديد   |   '+part,font=fsmall,fill='#dce4d4',anchor='ra',direction='rtl')
        y=267
        dr.text((W-77,y),part,font=sub,fill='#174532',anchor='ra',direction='rtl');y+=66
        for name,body_text in entries:
            lines=[];scratch=''
            for w in body_text.split():
                candidate=(scratch+' '+w).strip()
                if dr.textlength(candidate,font=body,direction='rtl')>W-180 and scratch:
                    lines.append(scratch);scratch=w
                else:scratch=candidate
            if scratch:lines.append(scratch)
            ending=y+57+44*len(lines)
            dr.rounded_rectangle((67,y-9,W-67,ending),radius=13,fill='#fffaf0',outline='#d1c7aa')
            dr.text((W-87,y+5),name,font=mid,fill='#234f39',anchor='ra',direction='rtl')
            for j,ln in enumerate(lines):
                dr.text((W-87,y+49+j*44),ln,font=body,fill='#222d20',anchor='ra',direction='rtl')
            y=ending+17
        assert y<H-109,(i,y)
        dr.line((70,H-107,W-70,H-107),fill='#c4ae77',width=2)
        dr.text((W-75,H-90),'العملات افتراضية داخل اللعبة فقط',font=fsmall,fill='#4d5549',anchor='ra',direction='rtl')
        dr.text((76,H-90),f'{i} / {len(PAGES)}',font=fsmall,fill='#4d5549')
        art.append(im)
    art[0].save(path,save_all=True,append_images=art[1:],resolution=132)
    for i,page in enumerate(art,1):page.thumbnail((400,560));page.save(path.parent/f'farm-guide-preview-{i}.png')

if __name__=="__main__":
    import sys
    (Path(__file__).resolve().parent/'farm_guide.html').write_text(make_html(),encoding='utf-8')
    if len(sys.argv)>1:draw_pdf(Path(sys.argv[1]))
