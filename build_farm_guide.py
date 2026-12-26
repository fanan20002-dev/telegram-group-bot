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
 ("الدخول والمشاركة",[
  ("قبل اللعب","داخل القروب المفعّل أرسل أمر الألعاب /games، واختر الألعاب التفاعلية. على بطاقة «مزرعتي» تقدر تفتح القوانين، تحمّل الدليل، أو تشارك الرابط قبل الضغط على «افتح مزرعتي»."),
  ("الرابط والضيوف","شارك الرابط من البطاقة أو من داخل اللعبة. يوصّل إلى شاشة مزرعتي دون المرور ببقية الألعاب؛ إذا فتح محادثة البوت اضغط «افتح مزرعتي». لا ترسل رقم عضويتك إلا لمن تريد التواصل معه."),
  ("حسابك ومزرعتك","الرابط يفتح مع كل لاعب مزرعته هو بهوية تيليجرام. تكرار فتح الرابط لا ينشئ مزرعة ثانية. رقم العضوية الرباعي ثابت لحسابك، وتظهر محفظتك في أعلى الشاشة."),
  ("متى يكون اللاعب ضيفًا؟","اللي خارج القروب يقدر يدخل بالرابط ويزرع ويبني ويشتري ويبيع في السوق المباشر، ويزور المزارع للمشاهدة ويراسل بالأرقام. ما يدخل القروب، وسوق المنتجات بين اللاعبين والتحويل والدين ومشروع القرية لأعضاء القروب. سوق بيع المزارع متاح لزوار القرية أيضًا."),
  ("العداد على البطاقة","يعرض عدد الحسابات المختلفة التي بدأت في هذه المزرعة الجماعية. فتح الدليل أو مشاركة الرابط وحدها ما تزيد العداد.")]),
 ("أول يوم في مزرعتك",[
  ("ماذا تستلم؟",f"تبدأ بـ{n(e.START)} عملة افتراضية، و٣ أغنام ودجاجتين وبقرة و٤ قطع أرض. عندك بيت وحظيرة ومخزن من المستوى الأول، و٨ علف و٤ بذور قمح وبذرتا طماطم و٣ خشب. بداية مالك البوت الأساسي {n(OWNER_START_COINS)} عملة."),
  ("ازرع في القطعة الفاضية",f"افتح تبويب «المزرعة»، اختر قطعة أرض، ثم اختر بذرة قمح أو طماطم. كل قطعة تحتاج بذرة واحدة وتنتج ٣ وحدات. القمح يجهز خلال {duration(e.CROPS['wheat'][2])} والطماطم خلال {duration(e.CROPS['tomato'][2])} قبل تحسينات البئر."),
  ("احصد وبع أول دفعة","بعد وصول عداد القطعة للصفر اضغط «احصد». يذهب المحصول للمخزن. افتح «السوق»، اختر «بيع» وحدد الكمية، ثم راقب زيادة المحفظة. احتفظ ببعض القمح إذا ناوي تطحنه."),
  ("ابدأ بإنتاج الحيوانات","دفعات حيوانات البداية تجهز بعد نحو ٣ دقائق من فتح المزرعة لأول مرة. افتح «الحيوانات» واجمع المنتج؛ ثم قدّم العلف لبدء دفعة جديدة. اترك مساحة في المخزن قبل الجمع."),
  ("خطة أول جلسة","ازرع القطع الفاضية، اجمع أول إنتاج، بع ما تحتاجه للسيولة، وارجع للمزرعة عند انتهاء العدادات. أولويات التوسعة: مخزن إذا امتلأ، أرض إذا ما عاد عندك قطع، وحظيرة قبل شراء حيوانات جديدة.")]),
 ("العدادات والليل وحماية القطيع",[
  ("عداد العمل","لكل مزرعة ٢٠ دقيقة عمل تتجدد كل ساعتين. العمل يخصم عند تنفيذ عمليات مثل الزرع والبناء والتصنيع، مو لمجرد النظر للشاشة. عند نفاده يبقى التجميع والمحفظة متاحين متى توفرت شروطهما."),
  ("الإنتاج ما يضيع عند الخروج","إذا سكّرت اللعبة ينحفظ رصيدك ومخزونك وما زرعته، والعدادات تستمر. النتيجة تنتظر جمعك؛ ولكل مزرعة عداداتها إذا اشتريت الثانية."),
  ("جدول الليل والنهار","بتوقيت السعودية، الليل من ٩ مساءً إلى ١ صباحًا، والنهار باقي اليوم. يظهر العدّاد وقت التبدّل. قبل الليل بدقيقتين قد يظهر تحذير القطيع ويُسمع عواء إذا كان الصوت يعمل. أدخل القطيع وأغلق باب الحظيرة قبل الليل."),
  ("حماية الحيوان","قد تخسر حيوانًا واحدًا في الليلة إذا تجاهلت تحذير الغروب وأنت تتابع اللعبة. إغلاقها أو انقطاع الاتصال لا يسبب هجومًا بحد ذاته. الباب الآلي يساعد على تأمين القطيع أثناء فتح المزرعة ليلًا."),
  ("الصوت والتحكم","زر «أصوات المزرعة» يشغّل ويوقف المؤثرات. زر «تقريب الخريطة» يقرّب المنظر، وتقدر تختار الأرض من المشهد أو من أزرار القطع.")]),
 ("الحيوانات: الشراء والبيع والإنتاج",[
  *[animal_entry(key) for key in ("hen","sheep","goat","bee","cow")],
  ("كيف تنتج مرة ثانية؟","من «الحيوانات» قدّم وحدة علف، انتظر انتهاء العداد، ثم اجمع المنتج. شراء الحيوان يتطلب مكانًا في الحظيرة؛ والحيوان المرهون لا يُباع. كل الأسعار للحيوان الواحد.")]),
 ("الأرض والحظيرة والمخزن والتوسعة",[
  upgrade_entry("house","المستوى ٢ شرط لفتح المطحنة والمخبز ومعمل الألبان والباب الآلي والجرار."),
  upgrade_entry("barn","السعة تبدأ بـ٦ حيوانات ثم تصير ١٠، ثم ١٤، ثم ١٨."),
  upgrade_entry("store","السعة الكلية تبدأ بـ٤٨ وحدة ثم ٧٢، ٩٦، ١٢٠، ١٤٤."),
  upgrade_entry("land","الأرض تبدأ بـ٤ قطع، ثم ٦، ٨، ١٠، ١٢."),
  upgrade_entry("well","كل مستوى يقلل ١٥ ثانية عند الزراعة. بعد بناء البئر تقدر تسقي كل قطعة مرة واحدة، فتخصم حتى ٢٥ ثانية من وقتها.")]),
 ("التصنيع والمعدات",[
  upgrade_entry("mill","بعد بيت مستوى ٢. "+recipe_info("flour")+" "+recipe_info("feed")),
  upgrade_entry("oven","بعد بيت مستوى ٢ وبناء المطحنة. "+recipe_info("bread")),
  upgrade_entry("dairy","بعد بيت مستوى ٢. "+recipe_info("cheese")),
  upgrade_entry("feeder","يعلف الحيوان بعد الجمع إذا كان العلف متوفرًا."),
  upgrade_entry("gate","بعد بيت مستوى ٢. يؤمّن القطيع عند فتح المزرعة ليلًا."),
  upgrade_entry("tractor","بعد بيت مستوى ٢. يوفر ٨ ثوانٍ من وقت العمل لكل عملية."),
  ("كيف تستلم الدفعة؟","من «البناء» اختر الوصفة في المبنى المناسب. تُخصم المواد من المخزن، ثم يبدأ العداد. اجمع الدفعة الجاهزة قبل تشغيل وصفة ثانية في المبنى نفسه.")]),
 ("السوق والأسعار: كيف تربح العملات؟",[
  ("السوق المباشر","اشترِ البذور أو العلف حسب الحاجة، وبع المحصول والإنتاج بالسعر المعروض. السعر للوحدة، والكمية من ١ إلى ٣٠ وحدة في العملية. كل شراء ينقص المحفظة، وكل بيع يزيدها."),
  ("العلف والبذور والخشب",item_prices("feed","seed_wheat","seed_tomato","wood")),
  ("المحاصيل والمنتجات الحيوانية",item_prices("wheat","tomato","egg","milk","goatmilk","wool","honey")),
  ("المنتجات المصنّعة",item_prices("flour","bread","cheese")),
  ("سوق اللاعبين","اختر المنتج والكمية وحدد سعر الدفعة بالكامل من ١ إلى ٥٬٠٠٠ عملة. تُحجز البضاعة حتى تُباع، أو تلغي العرض وتسترجعها إذا في مخزنك مساحة. الحد ٥ عروض نشطة."),
  ("مشروع القرية","ساهم بمنتجات المشروع من قسم «المزرعة». مكافأة الوحدة تساوي سعر بيعها المباشر زائد عملة واحدة، وتظهر النتيجة على خريطة القروب عند اكتمال المشروع.")]),
 ("المحفظة والتحويل والدين",[
  ("العملات داخل اللعبة فقط","رصيدك ظاهر أعلى الشاشة. سجل المحفظة يبين الزيادة والنقص. العملات افتراضية، لا تتحول إلى نقد أو إلى نقاط الألقاب. المحفظة واحدة للمزرعتين داخل هذا القروب."),
  ("التحويل بالرقم الرباعي","من «المحفظة» اختر التحويل، أدخل رقم مزارع من نفس القروب، وراجع الاسم والمبلغ ثم أكّد. الحد ٣ عمليات وإجمالي ١٬٥٠٠ عملة خلال ٢٤ ساعة داخل القروب."),
  ("عرض دين بلا فوائد","أدخل رقم اللاعب والمبلغ وموعد السداد. الحد ١٬٢٠٠ عملة، والموعد خلال أسبوعين. ما ينتقل الرصيد حتى يقبل المستلم ويرهن من حيوان إلى ٣ بقيمة تغطي المبلغ."),
  ("السداد أو التمديد","يمكن سداد جزء من المتبقي. بعد الموعد يمكن للدائن خصم المتاح أو تشغيل الخصم من الرصيد المتاح، أو استلام الحيوانات المرتهنة مع إرجاع فرق القيمة، أو اقتراح تمديد يقبله المدين."),
  ("الحماية","لا يسحب الدين من رصيد سالب أو من حيوان غير مرهون. ما تقدر تبيع الحيوان المرهون قبل إنهاء الرهن.")]),
 ("رحلة المزارع: المراحل الثماني",[
  ("اقرأ شريط تقدمك","الشريط يبيّن اسم المرحلة، والرصيد المطلوب للمرحلة التالية، وكم بقي. تسجّل المرحلة عند بلوغ أعلى رصيد؛ إذا صرفت بعدها ما تخسر المرحلة."),
  *[(f"{title} · {n(coins)} عملة",tip) for coins,title,tip in MILESTONES],
 ]),
 ("المزرعة الثانية",[
  ("شرط الشراء",f"افتح «مزارعي» أعلى اللعبة واختر «شراء مزرعة ثانية». يلزم وجود {n(SECOND_YARD_PRICE)} عملة فعلية في المحفظة وقت التأكيد، حتى لو كنت وصلت للمبلغ في الماضي."),
  ("الاسم والرقم والمحفظة ما تتغير","تُخصم قيمة الشراء مرة واحدة. المزرعتان بنفس اسم اللاعب ورقم عضويته ومحفظته؛ ما تحتاج حسابًا جديدًا ولا رقمًا جديدًا."),
  ("لكل مزرعة مواردها","تبدأ الثانية بأرض وحيوانات ومخزون بداية. المخزون والزرع والمباني والحيوانات ووقت العمل والعدادات مستقلة، بينما مكسب البيع أو تكلفة الشراء تسجل في المحفظة نفسها."),
  ("التبديل بين المزرعتين","من أعلى الصفحة اضغط «المزرعة الأولى» أو «المزرعة الثانية». تأكد من اسم المزرعة المختارة قبل الزرع أو البيع. عدادات المزرعة الثانية تستمر حتى لو كنت تعمل في الأولى.")]),
 ("سوق المزارع: العرض والتفاوض والعقد",[
  ("شرط الأهلية","اختر المزرعة المراد بيعها من «مزارعي»، ثم افتح «سوق المزارع». يلزم أن تملك مزرعتين لتحتفظ بواحدة، وأن تكون نسبة البناء في المزرعة المختارة ٥٠٪ على الأقل ونسبة الإنتاج فيها ٥٠٪ على الأقل. رفع جانب واحد ما يغطي النقص في الجانب الآخر."),
  ("كيف ترتفع النسب؟","تظهر قائمة معالم البناء والمنتجات المؤهلة في السوق. تحتاج إلى ٥ من ١٠ في كل جانب: أكمل ترقيات أو مباني من القائمة، واحصد أو اجمع ٥ أنواع مختلفة من المنتجات المطلوبة. شراء المنتج من السوق ما يُحسب إنتاجًا."),
  ("اعرض وحدد السعر","اضغط «اعرض المزرعة المختارة للبيع» وحدد سعرًا بالعملات الافتراضية. ما تُعرض مزرعة فيها حيوانات مرهونة. تتوقف أعمال المزرعة أثناء العرض، وتظهر للآخرين مع السعر في سوق المزارع وعند زيارة القائمة. تقدر تلغي العرض قبل النقل؛ ينتهي العرض بعد ٧ أيام."),
  ("عاين وفاوض","من «سوق المزارع» اختر «معاينة» ثم «تفاوض» أو «اقترح سعرًا». الضيف يقدر يشوف ويتفاوض داخل نفس قرية اللعب. رسائل التفاوض والردود تُحسب ضمن ١٠ رسائل يوميًا، ولا تكشف الرقم الرباعي."),
  ("عقد البيع","يدخل السعر المقترح في «عقود البيع والشراء». البائع يضغط «اقبل السعر»، ثم المشتري يضغط «أكّد الشراء». يلزم رصيد كافٍ ومكان شاغر لمزرعة ثانية. لا ترسل العملات يدويًا."),
  ("وش ينتقل بعد الاتفاق؟","التأكيد ينقل العملات إلى البائع والمزرعة إلى المشتري في خطوة واحدة. تنتقل الأرض والمباني والحيوانات والمخزون والإنتاج الجاري؛ تبقى لكل لاعب محفظته وحسابه ورقمه ورسائله. تروح المزرعة المشتراة إلى الموضع الثاني، ويحتفظ البائع بمزرعته الأخرى."),
 ]),
 ("الجيران والرسائل والخصوصية",[
  ("كيف تزور جارًا؟","من «الجيران» اضغط «زيارة». تشوف اسم المزرعة ومبانيها وحيواناتها ومحاصيلها فقط، بدون رقم صاحبها أو رصيده. لا يمكنك الحصاد أو تغيير شيء."),
  ("كيف تراسل؟","في «بريد المزرعة» اختر «رسالة برقم العضوية»، واكتب الرقم الرباعي اللي أعطاك إياه صاحبه. ما فيه مراسلة من الزيارة العادية. التفاوض متاح فقط من عرض بيع منشور، ولا يكشف الرقم الرباعي."),
  ("الحد اليومي","لكل حساب ١٠ رسائل إجمالًا في اليوم، مو ١٠ لكل مستلم. يبين البريد كم تبقى لك، ويتجدد الحد عند منتصف الليل بتوقيت السعودية."),
  ("الحظر","تقدر تحظر أو تلغي حظر المرسل من الرسالة الواردة. مشاركة رابط اللعب ما تشارك رقم عضويتك وما تعطي أحد صلاحية على مزرعتك.")]),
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
    toc="".join(f"<li><a href='#section-{i}'><bdi>{n(i)}</bdi> {html.escape(title)}</a></li>" for i,(title,_) in enumerate(PAGES,1))
    sections=[]
    for i,(title,entries) in enumerate(PAGES,1):
        steps=[]
        for j,(heading,body) in enumerate(entries,1):
            copy=html.escape(body).replace("/games","<code dir='ltr'>/games</code>")
            steps.append(f"<li class='manual-step'><h3><bdi>{n(i)}.{n(j)}</bdi> {html.escape(heading)}</h3><p>{copy}</p></li>")
        sections.append(f"<section class='card manual-chapter' id='section-{i}'><h2><bdi>{n(i)}</bdi> {html.escape(title)}</h2><ol>"+"".join(steps)+"</ol></section>")
    links="".join("<li><a href='"+url+"'>"+html.escape(label)+"</a></li>" for label,url in AUDIO)
    return (
        "<!doctype html><html lang='ar' dir='rtl'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'><title>دليل مزرعتي الكامل</title>"
        "<link rel='stylesheet' href='/farm/style.css?v=numbered-manual1'></head><body class='manual'><main>"
        "<header class='mast'><div><small>دليل اللاعب الكامل</small><h1>مزرعتي</h1>"
        "<p>من أول بذرة إلى مزرعتين: طريقة اللعب والأسعار والمراحل والخصوصية.</p>"
        "<a class='manual-download' href='/farm/manual.pdf' download>تحميل نسخة PDF</a></div></header>"
        "<section class='card manual-contents'><h2>محتويات الدليل</h2><ol>"+toc+"</ol></section>"
        +"".join(sections)+"<details class='card manual-credits'><summary>مصادر الأصوات المسجلة (CC0)</summary><ul>"
        +links+"</ul></details></main></body></html>\n")

def draw_pdf(path):
    try:
        from weasyprint import CSS, HTML
    except ImportError:
        return draw_pdf_raster(path)
    root=Path(__file__).resolve().parent
    source=make_html().replace("<link rel='stylesheet' href='/farm/style.css?v=numbered-manual1'>","")
    HTML(string=source,base_url=str(root)).write_pdf(path,stylesheets=[CSS(filename=root/"farm.css")])


def draw_pdf_raster(path):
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
