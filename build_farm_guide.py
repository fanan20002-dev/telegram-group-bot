"""Render the Arabic in-game manual and an equivalent standalone PDF."""
import html
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
import farm_economy as e
from arena_farm import OWNER_START_COINS, SECOND_YARD_PRICE, MILESTONES

def n(value):
    return format(value, ",").translate(str.maketrans("0123456789,", "٠١٢٣٤٥٦٧٨٩٬"))

def duration(seconds):
    minutes, remainder=divmod(seconds,60)
    return " و".join(x for x in (n(minutes)+" د" if minutes else "", n(remainder)+" ث" if remainder else "") if x)

def animal_entry(key):
    label,product,qty,seconds,buy,sell=e.ANIMALS[key]
    return label, f"الشراء: {n(buy)}، البيع: {n(sell)}. الإنتاج بعد العلف: {n(qty)} {e.ITEMS[product][0]} خلال {duration(seconds)}."

def upgrade_entry(key,benefit):
    label,_,seconds,limit=e.BUILDINGS[key]
    initial=int(key in ("house","barn","store","land"))
    levels=[]
    for level in range(initial,limit):
        cost=e.price({"buildings":{key:level}},key)
        levels.append((f"المستوى {n(level+1)}" if level else "البناء")+" بـ"+n(cost))
    return label, "، ".join(levels)+f". المدة لكل مستوى: {duration(seconds)}. {benefit}"

def item_prices(*keys):
    return "؛ ".join(f"{label}: شراء {n(buy)} / بيع {n(sell)}"
                     for label,buy,sell in (e.ITEMS[key] for key in keys))+"."

def recipe_info(key):
    item,qty,out,out_qty,seconds,_=e.RECIPES[key]
    return f"{n(qty)} {e.ITEMS[item][0]} تعطيك {n(out_qty)} {e.ITEMS[out][0]} في {duration(seconds)}."


PAGES=[
 ("ابدأ مزرعتك",[
  ("من وين أدخل؟","في قروب مفعّل، افتح /games، ثم الألعاب التفاعلية، واختر مزرعتي. اسمك ورقم المزارع الثابت ورصيد محفظتك يظهرون أعلى الشاشة. لكل قروب مزرعته وسوقه."),
  ("مشاركة اللعبة","زر «مشاركة رابط المزرعة» تحت القوانين. اللي يفتح الرابط يلعب في مزرعته برقم حسابه، ما يدخل مزرعتك. الضيف يزرع ويبيع للسوق المباشر ويزور المزارع للمشاهدة؛ التحويل وسوق اللاعبين لأعضاء القروب."),
  ("رصيد البداية",f"يبدأ اللاعب بـ{n(e.START)} عملة افتراضية. بداية مالك البوت الأساسي {n(OWNER_START_COINS)} عملة. عندك ٣ أغنام، ودجاجتين، وبقرة، وأربع قطع أرض، وحظيرة ومخزن وبذور وعلف."),
  ("ازرع واحصد",f"من تبويب المزرعة، اختر قطعة فاضية ونوع البذور. القمح يجهز في {duration(e.CROPS['wheat'][2])} والطماطم في {duration(e.CROPS['tomato'][2])} قبل تحسينات البئر. بعد انتهاء العداد اضغط «احصد»."),
  ("الحفظ ووقت العمل","مزرعتك ورصيدك ينحفظون إذا قفلت. المحصول والمنتج يجهزون وأنت بعيد وينتظرونك. وقت العمل ٢٠ دقيقة تتجدد كل ساعتين؛ يظل التجميع والمحفظة متاحين.")]),
 ("أسعار الحيوانات وإنتاجها",[
  *[animal_entry(key) for key in ("hen","sheep","goat","bee","cow")],
  ("كيف أشتري أو أنتج؟","افتح «الحيوانات» للشراء والبيع. تحتاج مكانًا في الحظيرة. قدّم علفًا لكل دفعة، وانتظر العداد، ثم اجمع المنتج للمخزن. الحيوانات المرهونة لا تُباع.")]),
 ("التوسعة وأسعار المستويات",[
  upgrade_entry("house","المستوى ٢ يفتح المباني والمعدات المتقدمة."),
  upgrade_entry("barn","السعة تبدأ بـ٦ حيوانات ثم تصير ١٠، ثم ١٤، ثم ١٨."),
  upgrade_entry("store","السعة الكلية تبدأ بـ٤٨ وحدة ثم ٧٢، ٩٦، ١٢٠، ١٤٤."),
  upgrade_entry("land","الأرض تبدأ بـ٤ قطع، ثم ٦، ٨، ١٠، ١٢."),
  upgrade_entry("well","كل مستوى يقلل ١٥ ثانية عند الزراعة. بعد بناء البئر تقدر تسقي القطعة مرة لتقريب الحصاد.")]),
 ("رحلة المزارع والمزرعة الثانية",[
  ("هدف كل مرحلة","شريط رحلة المزارع يعرض المرحلة الحالية، والرصيد المطلوب للمرحلة التالية، وكم بقي للوصول. التقدم يعتمد على أعلى رصيد وصلت له؛ ما ينقص إذا اشتريت أو حولت."),
  ("سلم المراحل الأول","؛ ".join(f"{title}: {n(coins)} عملة" for coins,title,_ in MILESTONES[:4])+"."),
  ("المراحل المتقدمة","؛ ".join(f"{title}: {n(coins)} عملة" for coins,title,_ in MILESTONES[4:])+"."),
  ("شراء مزرعة ثانية",f"من «مزارعي»، اختر شراء مزرعة ثانية إذا كان رصيد محفظتك الحالي يكفي: {n(SECOND_YARD_PRICE)} عملة تُخصم مرة واحدة. اختر أي مزرعة من أعلى الشاشة للتنقل."),
  ("وش المشترك؟","يبقى الاسم والرقم والمحفظة نفسها. لكل مزرعة أرض وحيوانات ومخزن ومبانٍ ووقت عمل وعدادات إنتاج مستقلة. لا تُنشأ عضوية جديدة ولا يُصفّر رصيدك.")]),
 ("المباني والمعدات",[
  upgrade_entry("mill","بعد بيت مستوى ٢. "+recipe_info("flour")+" "+recipe_info("feed")),
  upgrade_entry("oven","بعد بيت مستوى ٢ وبناء المطحنة. "+recipe_info("bread")),
  upgrade_entry("dairy","بعد بيت مستوى ٢. "+recipe_info("cheese")),
  upgrade_entry("feeder","يعلف الحيوان بعد الجمع إذا كان العلف متوفرًا."),
  upgrade_entry("gate","بعد بيت مستوى ٢. يؤمّن القطيع عند فتح المزرعة ليلًا."),
  upgrade_entry("tractor","بعد بيت مستوى ٢. يوفر ٨ ثوانٍ من وقت العمل في كل عملية.")]),
 ("السوق وأسعار المنتجات",[
  ("العلف والبذور والخشب",item_prices("feed","seed_wheat","seed_tomato","wood")),
  ("المحاصيل والمنتجات الحيوانية",item_prices("wheat","tomato","egg","milk","goatmilk","wool","honey")),
  ("المنتجات المصنّعة",item_prices("flour","bread","cheese")),
  ("البيع للاعبين","من «السوق»، اختر المنتج والكمية وحدّد السعر الإجمالي للدفعة. تُحجز البضاعة حتى تُباع أو تلغي عرضك، وعند الإلغاء يلزم مكان في المخزن. الحد ٥ عروض نشطة."),
  ("مشروع القرية","ساهم من المزرعة بالمنتجات المطلوبة. مكافأة كل وحدة تساوي سعر بيعها المباشر زائد عملة، ويظهر أثر اكتمال المشروع في خريطة القروب.")]),
 ("المحفظة والديون",[
  ("حوّل بالرقم الرباعي","من «المحفظة» اختر التحويل، وحط رقم مزارع من نفس القروب. تأكد من الاسم والكمية ثم أكّد. الحد ٣ تحويلات وإجمالي ١٬٥٠٠ عملة خلال ٢٤ ساعة داخل القروب."),
  ("عرض دين افتراضي بلا فوائد","أدخل رقم المزارع والمبلغ والموعد. الحد ١٬٢٠٠ عملة للعرض، وموعد السداد خلال أسبوعين. لا ينتقل المال إلا بعد قبول الطرف الآخر ورهن ١ إلى ٣ حيوانات تغطي القيمة."),
  ("السداد والاستحقاق","من المحفظة يمكن السداد على دفعات. بعد الموعد، للدائن خصم الرصيد المتاح، أو تفعيل الخصم عند توفره، أو استلام الضمان المحدد وإرجاع فرق القيمة، أو عرض تمديد يحتاج موافقة المدين."),
  ("حدود الحماية","لا خصم من رصيد سالب ولا أخذ شيء غير مرهون. رقم المزارع ثابت، وما يغني عن تأكيد الاسم قبل التحويل. العملات افتراضية فقط، ولا تدخل في نقاط الألقاب.")]),
 ("حماية القطيع وزيارة الجيران",[
  ("تحذير الغروب","إذا بقيت حيوانات في المرعى يظهر تنبيه ويُسمع العواء عند تشغيل الصوت. اختر «إدخال القطيع»، ثم «باب الحظيرة» للإغلاق. تقدر تطلع القطيع بعد انتهاء الليل."),
  ("إذا تأخرت","قد تخسر حيوانًا واحدًا في الليلة إذا تجاهلت التحذير وأنت تتابع المزرعة. إغلاق اللعبة أو انقطاع الاتصال لا يسبب هجومًا بحد ذاته."),
  ("الجيران والرسائل","من «الجيران» تشوف أسماء وأرقام مزارعي القروب. الزيارة للمشاهدة فقط: ما تقدر تحصد أو تأخذ منهم. استخدم رقم المزارع لمراسلته، وتقدر تحظر التواصل."),
  ("الصوت والخريطة","زر «أصوات المزرعة» يشغّل المؤثرات أو يوقفها. زر «تقريب الخريطة» يكبّر المشهد. إذا ما اشتغل الصوت تلقائيًا، اضغط زر الصوت بعد الدخول.")])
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
    toc=" · ".join(f"<a href='#section-{i}'>{html.escape(x)}</a>" for i,(x,_) in enumerate(PAGES,1))
    sections="".join(f"<section class='card' id='section-{i}'><h2>"+html.escape(x)+"</h2>"+''.join("<h3>"+html.escape(n)+"</h3><p>"+html.escape(s)+"</p>" for n,s in group)+"</section>" for i,(x,group) in enumerate(PAGES,1))
    links="".join("<li><a href='"+url+"'>"+html.escape(label)+"</a></li>" for label,url in AUDIO)
    return """<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>دليل مزرعتي</title><link rel="stylesheet" href="/farm/style.css?v=1"></head><body><main><header class="mast"><div><small>دليل اللاعب الجديد</small><h1>مزرعتي</h1></div></header><section class='card'><h2>محتويات الدليل</h2><p>"""+toc+"</p></section>"+sections+"""<details class='card'><summary>مصادر الأصوات المسجلة، جميعها CC0</summary><ul>"""+links+"</ul></details></main></body></html>\n"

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
        for ring in range(3):dr.ellipse((110+ring*4,112+ring*6,153-ring*4,164-ring*6),outline='#513b26',width=2)
        dr.text((W-92,114),'مزرعتي',font=title,fill='#ffedbb',anchor='ra',direction='rtl')
        dr.text((W-92,183),'دليل اللاعب الجديد، '+part,font=fsmall,fill='#dce4d4',anchor='ra',direction='rtl')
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
        dr.text((76,H-90),f'{n(i)} من {n(len(PAGES))}',font=fsmall,fill='#4d5549',direction='rtl')
        art.append(im)
    art[0].save(path,save_all=True,append_images=art[1:],resolution=132)
    for i,page in enumerate(art,1):page.thumbnail((400,560));page.save(path.parent/f'farm-guide-preview-{i}.png')

if __name__=="__main__":
    import sys
    (Path(__file__).resolve().parent/'farm_guide.html').write_text(make_html(),encoding='utf-8')
    if len(sys.argv)>1:draw_pdf(Path(sys.argv[1]))
