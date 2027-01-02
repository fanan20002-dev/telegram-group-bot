const $=id=>document.getElementById(id),tg=window.Telegram?.WebApp
tg?.ready();tg?.expand()
try{
 tg?.setHeaderColor?.('#0b3434')
 tg?.setBackgroundColor?.('#0b3434')
 tg?.setBottomBarColor?.('#0b3434')
}catch{}
const labels=['الساعة','التقويم','أذكار الصباح','أذكار المساء','مواقيت الصلاة','ملاحظاتي','حاسبة المعدل','جدول المتابعة','الطقس','مهام اليوم','حاسبة العمر','تحويل التاريخ','تحويل العملات','تحويل الوحدات','المناسبات والإجازات والرواتب','ختم القرآن','التقويم الجامعي','ذاكرة القروب','بطاقتك','موسوعة درع','ذاكر بذكاء']
const dateFormats=new Map()
const fmt=(d,opts,lang='ar-SA-u-ca-gregory')=>{
 const key=lang+JSON.stringify(opts)
 let cached=dateFormats.get(key)
 if(!cached){cached=new Intl.DateTimeFormat(lang,{timeZone:'Asia/Riyadh',...opts});dateFormats.set(key,cached)}
 return Number.isNaN(+d)?d.toLocaleDateString(lang,opts):cached.format(d)
}
const clockFormat=[false,true].map(seconds=>new Intl.DateTimeFormat('ar-SA-u-nu-arab',{
 timeZone:'Asia/Riyadh',hourCycle:'h12',hour:'numeric',minute:'2-digit',second:seconds?'2-digit':undefined,
}))
let sharedAppData=null
function appData(){
 const day=fmt(new Date(),{day:'numeric',month:'numeric',year:'numeric'},'sv-SE')
 if(sharedAppData?.day===day)return sharedAppData.pending
 const pending=fetch('/apps/data.json').then(r=>{if(!r.ok)throw Error();return r.json()}).catch(e=>{
  if(sharedAppData?.pending===pending)sharedAppData=null
  throw e
 })
 sharedAppData={day,pending}
 return pending
}
const dateText=d=>fmt(d,{dateStyle:'full'})+' • '+fmt(d,{dateStyle:'long'},'ar-SA-u-ca-islamic-umalqura')
const saudiTime=(date,seconds=true)=>Number.isNaN(+date)?'توقيت غير متاح':clockFormat[+!!seconds].format(date)
let city='riyadh',index=[0,0],selected,screen=-1,version=0,academicNew=false,academicCheck=0,shownDate=''
function tick(){
 const now=new Date()
 $('clock').textContent=saudiTime(now)
 const label=fmt(now,{dateStyle:'full'})
 if(label!==shownDate){shownDate=label;$('today').textContent=label}
}
tick();setInterval(tick,1000)
function display(html){
 $("view").inert=false
 $('usage').hidden=screen!==-1
 $('view').innerHTML=html
 $('view').getAnimations().forEach(a=>{a.cancel();a.play()})
}
function paintAcademicNews(){
 const badge=$('academic-new');if(badge)badge.hidden=!academicNew;
}
async function refreshAcademicNews(){
 if(Date.now()-academicCheck<60000)return;
 academicCheck=Date.now();
 try{
  const res=await fetch('/api/academic',{method:'POST',headers:{'Content-Type':'application/json'},
   cache:'no-store',body:JSON.stringify({action:'news'}),signal:AbortSignal.timeout?.(7000)});
  if(!res.ok)return;
  const data=await res.json();
  academicNew=Array.isArray(data.news)&&data.news.length>0;
  paintAcademicNews();
 }catch{}
}
const hubOrder=[0,19,20,...labels.map((_,i)=>i).slice(1,19)]
const hubIcons=['🕒','📅','🌤️','🌙','🕌','📝','🎓','📚','🌦️','✅','🎂','🗓️','💱','📏','⏳','📖','🎓','📚','🎨','🗺️','🧠']
function home(){
 window.scrollTo(0,0)
 screen=-1;version++;tg?.BackButton?.hide();$('home').hidden=true
 display('<h2>تطبيقاتي</h2><div class="grid">'+hubOrder.map(i=>'<button><i>'+hubIcons[i]+'</i>'+(i===16?'<span><strong id="academic-new" hidden>جديد<br></strong>'+labels[i]+'</span>':i===19?'<span class="museum-tile-label"><strong class="museum-new">جديد</strong> <b>'+labels[i]+'</b></span>':labels[i])+'</button>').join('')+'</div>')
 document.querySelectorAll('.grid button').forEach((b,i)=>b.onclick=()=>openApp(hubOrder[i]))
 paintAcademicNews();void refreshAcademicNews();
 queueMicrotask(()=>void refreshStats());
}
$('home').onclick=home;tg?.BackButton?.onClick(home);$('hero').onclick=()=>openApp(0)
function calendar(){
 const y=selected.getUTCFullYear(),m=selected.getUTCMonth(),day=selected.getUTCDate()
 const at=(month,d)=>new Date(Date.UTC(y,month,d,9))
 let html='<div class="row"><button id="prev">السابق</button><b>'+fmt(selected,{month:'long',year:'numeric'})+'</b><button id="next">التالي</button></div><div class="month">'
 html+=['ح','ن','ث','ر','خ','ج','س'].map(x=>'<span>'+x+'</span>').join('')+'<span></span>'.repeat(at(m,1).getUTCDay())
 for(let d=1;d<=at(m+1,0).getUTCDate();d++)html+='<button class="'+(d===day?'on':'')+'">'+d+'</button>'
 display(html+'</div><article>'+dateText(selected)+'</article><button id="now">اليوم</button>')
 document.querySelectorAll('.month button').forEach(b=>b.onclick=()=>{selected=at(m,+b.textContent);calendar()})
 $('prev').onclick=()=>{selected=at(m-1,1);calendar()}
 $('next').onclick=()=>{selected=at(m+1,1);calendar()}
 $('now').onclick=()=>openApp(1)
}
async function openApp(i){
 window.scrollTo(0,0)
 if(i===20){location.assign('/study/'+(location.hash.startsWith('#tgWebApp')?location.hash:''));return}
 if(i===19){location.assign('/dir3/?v=20270101-catalog-v2'+(location.hash.startsWith('#tgWebApp')?location.hash:''));return}
 if(i===18){location.assign('/cards/'+location.hash);return}
 if(i===17){location.assign('/memory/'+location.hash);return}
 if(i===16){location.assign('/academic/'+location.hash);return}
 if(i>=8){screen=i;version++;tg?.BackButton?.show();$("home").hidden=false;daily(i);return}
 if(i>=5){location.assign(['/notes/','/student/?tab=gpa','/student/?tab=study'][i-5]+location.hash);return}
 const ticket=++version;screen=i;$('home').hidden=false;tg?.BackButton?.show()
 if(i===0){
 display('<h2>توقيت السعودية • ١٢ ساعة</h2><article>'+dateText(new Date())+'</article>');return
 }
 if(i===1){selected=new Date(fmt(new Date(),{},'sv-SE')+'T09:00:00Z');calendar();return}
 display('<p>جارٍ التحميل…</p>')
 try{
 const data=await appData()
 if(ticket!==version)return
 if(i===4){
 display('<h2>مواقيت الصلاة اليوم</h2><select aria-label="المدينة" id="cities"></select><div id="times"></div><small>تقديرات فلكية بطريقة أم القرى حسب توقيت السعودية</small>')
 for(const [key,[name]] of Object.entries(data.cities))$('cities').add(new Option(name,key))
 $('cities').value=city
 $('cities').onchange=()=>{
 city=$('cities').value
 $('times').innerHTML=data.cities[city][1].map(([n,t])=>'<div class="line"><b>'+n+'</b><span>'+t+'</span></div>').join('')
 };$('cities').onchange();return
 }
 const items=data.readings[i-2]
 function read(){
 const n=index[i-2]
 display('<h2>'+labels[i]+' · '+(n+1)+' / '+items.length+'</h2><progress max="'+items.length+'" value="'+(n+1)+'"></progress><article id="text"></article><div class="row"><button id="back">السابق</button><button id="forward">'+(n===items.length-1?'إعادة القراءة':'التالي')+'</button></div>')
 $('text').textContent=items[n];$('back').disabled=!n
 $('back').onclick=()=>{index[i-2]--;read()}
 $('forward').onclick=()=>{index[i-2]=(n+1)%items.length;read()}
 };read()
 }catch(e){if(ticket===version){display('<button id="retry">تعذّر التحميل، اضغط للمحاولة مجددًا</button>');$('retry').onclick=()=>openApp(i)}}
}
home()
setInterval(()=>{if(screen===-1&&!document.hidden)void refreshAcademicNews()},60000)
const iso=()=>fmt(new Date(),{},'sv-SE'), dayMs=86400000
const field=(id,title,type='number',value='')=>`<label>${title}<input id="${id}" type="${type}" value="${value}"></label>`
const pick=(id,title)=>`<label>${title}<select id="${id}"></select></label>`
const result='<article class="stat" id="answer"></article>'
function options(id,list,value){
 $(id).replaceChildren(...list.map(([k,v])=>new Option(v,k)))
 if(value!==undefined)$(id).value=value
}
const hijriFmt=new Intl.DateTimeFormat('en-GB-u-ca-islamic-umalqura-nu-latn',{year:'numeric',month:'numeric',day:'numeric',timeZone:'UTC'})
function hijri(d){
 const parts=Object.fromEntries(hijriFmt.formatToParts(d).map(p=>[p.type,+p.value]))
 return [parts.year,parts.month,parts.day]
}
function greg(y,m,d){
 const target=y*10000+m*100+d
 let lo=-400000,hi=3200000
 while(lo<hi){
 const mid=Math.floor((lo+hi)/2),[a,b,c]=hijri(new Date(mid*dayMs))
 if(a*10000+b*100+c<target)lo=mid+1;else hi=mid
 }
 const out=new Date(lo*dayMs)
 return hijri(out).join()===[y,m,d].join()?out:null
}
const digits=new Intl.NumberFormat('ar-SA-u-nu-arab',{useGrouping:false})
const ar=n=>digits.format(n)
const partsOf=(d,h)=>h?hijri(d):[d.getUTCFullYear(),d.getUTCMonth()+1,d.getUTCDate()]
const longDate=(d,h)=>fmt(d,{dateStyle:'long'},h?'ar-SA-u-ca-islamic-umalqura':'ar-SA-u-ca-gregory')
// Count complete months from the original birthday. A missing day (e.g. 30
// in a short Hijri month) falls on that month's last day, without drifting.
function ageParts(birth,now,h){
 const [y,m,day]=partsOf(birth,h),[ty,tm]=partsOf(now,h)
 function anniversary(n){
  const ordinal=m-1+n,yr=y+Math.floor(ordinal/12),mo=ordinal%12
  if(h)return greg(yr,mo+1,day)||greg(yr,mo+1,29)
  const last=new Date(Date.UTC(yr,mo+1,0)).getUTCDate()
  return new Date(Date.UTC(yr,mo,Math.min(day,last)))
 }
 let months=(ty-y)*12+tm-m
 if(anniversary(months)>now)months--
 return [Math.floor(months/12),months%12,(now-anniversary(months))/dayMs]
}
function ageCard(birth,now,h){
 const numbers=ageParts(birth,now,h).map((n,i)=>'<span><b>'+ar(n)+'</b>'+['سنة','شهر','يوم'][i]+'</span>').join('')
 return '<div class="age-block"><div class="row"><strong>'+(h?'العمر الهجري':'العمر الميلادي')+'</strong><small>الميلاد · '+longDate(birth,h)+'</small></div><div class="age-counts">'+numbers+'</div></div>'
}
function dates(age){
 const ids=['yy','mm','dd']
 const inputs=ids.map((id,i)=>'<label>'+['السنة','الشهر','اليوم'][i]+'<input type="text" autocomplete="off" inputmode="numeric" id="'+id+'" maxlength="'+[4,2,2][i]+'"></label>').join('')
 display('<h2>'+(age?'حاسبة العمر':'تحويل التاريخ')+'</h2><div class="date-panel"><div class="switch" id="basis" role="group" aria-label="نوع التاريخ"><button>ميلادي</button><button>هجري · أم القرى</button></div><div id="fields" class="row">'+inputs+'</div></div><article aria-live="polite" id="answer" class="age-output"></article>')
 let h=false,chosen=age?null:new Date(iso())
 const out=$('answer')
 function update(){
  chosen=null
  const parts=ids.map(id=>$(id).value.trim().replace(/[٠-٩۰-۹]/g,c=>String(c.charCodeAt(0)%16)))
  if(parts.some(x=>!x)||parts[0].length<4){
   out.textContent=age?'أدخل تاريخ ميلادك لعرض عمرك بالتقويمين.':'أكمل السنة والشهر واليوم.';return
  }
  const [y,m,d]=parts.map(Number),now=new Date(iso())
  if(!parts.every(x=>/^\d+$/.test(x))||m<1||m>12||d<1||d>31||y<1000){
   out.textContent='تحقّق من السنة والشهر واليوم.';return
  }
  const date=h?greg(y,m,d):new Date(Date.UTC(y,m-1,d))
  if(!date||partsOf(date,h).join()!==[y,m,d].join()){
   out.textContent='هذا اليوم غير موجود في الشهر المحدد.';return
  }
  if(age&&date>now){out.textContent='تاريخ الميلاد لا يمكن أن يكون في المستقبل.';return}
  chosen=date
  if(!age){
   out.innerHTML='<div class="age-block">'+dateText(date)+'</div>';return
  }
  out.innerHTML=ageCard(date,now,false)+ageCard(date,now,true)+'<div class="total">إجمالي العمر بالأيام · <b>'+((now-date)/dayMs).toLocaleString('ar-SA')+'</b></div>'
 }
 const buttons=[...$('basis').querySelectorAll('button')]
 function useCalendar(next){
  h=next
  buttons.forEach((b,i)=>b.setAttribute('aria-pressed',String(Boolean(i)===h)))
  const values=chosen?partsOf(chosen,h):null
  ids.forEach((id,i)=>{
   $(id).placeholder=[h?'١٤٢٠':'٢٠٠٠','٠١','٠١'][i]
   $(id).value=values?ar(values[i]):''
  })
  update()
 }
 buttons.forEach((b,i)=>b.onclick=()=>{if(h!==Boolean(i))useCalendar(Boolean(i))})
 $('fields').oninput=update
 useCalendar(false)
}
function events(filter='0'){
 const today=new Date(iso()),year=Math.max(2027,today.getUTCFullYear())
 display('<h2>المناسبات والإجازات والرواتب</h2>'+pick('category','السعودية • ابتداءً من ٢٠٢٧')+'<div id="events"></div><small>رواتب القطاع الحكومي تقديرية يوم ٢٧ مع تعديل الجمعة للخميس والسبت للأحد. الأعياد حسب أم القرى، وبداية الإجازات ومدتها تختلف حسب الجهة والإعلان الرسمي.</small>')
 options('category',[[0,'كل المواعيد'],[1,'المناسبات والإجازات'],[2,'الرواتب']],filter)
 const list=[]
 function add(d,name,type=1){if(d>=today&&d.getUTCFullYear()>=2027&&d.getUTCFullYear()<=year+1)list.push([d,name,type])}
 for(let y=year;y<=year+1;y++){
 add(new Date(Date.UTC(y,1,22)),'إجازة يوم التأسيس')
 add(new Date(Date.UTC(y,8,23)),'إجازة اليوم الوطني')
 for(let m=0;m<12;m++){
 const d=new Date(Date.UTC(y,m,27))
 d.setUTCDate(27+(d.getUTCDay()===5?-1:d.getUTCDay()===6?1:0))
 add(d,'راتب '+fmt(d,{month:'long'}),2)
 }}
 const start=hijri(new Date(Date.UTC(year,0,1)))[0]
 for(let y=start;y<=start+3;y++){
 add(greg(y,9,1),'بداية رمضان')
 add(greg(y,10,1),'عيد الفطر')
 add(greg(y,12,9),'يوم عرفة')
 add(greg(y,12,10),'عيد الأضحى')
 }
 list.sort((a,b)=>a[0]-b[0])
 function render(){
 const category=+$('category').value
 $('events').innerHTML=list.filter(([, ,kind])=>!category||kind===category).map(([d,name])=>{
  const days=(d-today)/dayMs
  const left=days?'بعد<em>'+ar(days)+'</em>'+(days===1?'يوم':days===2?'يومان':days<=10?'أيام':'يومًا'):'اليوم'
  return '<div class="line"><span><strong>'+name+'</strong><small>'+longDate(d,false)+' م</small><small>'+longDate(d,true)+'</small></span><b aria-label="متبقي '+ar(days)+' يوم">'+left+'</b></div>'
 }).join('')
 }
 $('category').onchange=render;render()
}
const units={'الطول':{'متر':1,'كيلومتر':1000,'سنتيمتر':.01,'ميل':1609.344,'قدم':.3048,'بوصة':.0254},'الوزن':{'كيلوغرام':1,'غرام':.001,'رطل':.45359237,'طن':1000},'الحرارة':{'مئوية':1,'فهرنهايت':1},'الحجم':{'لتر':1,'ملليلتر':.001,'متر مكعب':1000},'المساحة':{'متر مربع':1,'هكتار':10000,'كيلومتر مربع':1e6},'الوقت':{'ساعة':1,'دقيقة':1/60,'ثانية':1/3600,'يوم':24}}
async function feed(key){
 const r=await fetch('/apps/feed/'+key)
 if(!r.ok)throw Error()
 return r.json()
}
let refreshDaily
function convert(fx){
 const ticket=version
 display((fx?'':pick('kind','نوع الوحدة'))+field('amount',fx?'المبلغ':'القيمة','number','1')+'<div class="row">'+pick('from','من')+'<button id="swap">⇄</button>'+pick('to','إلى')+'</div>'+result+'<small id="source"></small>')
 let factors
 function update(){
 const a=$('from').value,b=$('to').value,n=+$('amount').value
 if(!factors)return
 const v=fx?n*factors[b]/factors[a]:a===b?n:$('kind').value==='الحرارة'?a==='مئوية'?n*1.8+32:(n-32)/1.8:n*factors[a]/factors[b]
 $('answer').textContent=$('amount').value&&Number.isFinite(v)?Number(v.toPrecision(10))+' '+b:'أدخل قيمة'
 }
 function fill(){
 const names=fx?new Intl.DisplayNames(['ar'],{type:'currency'}):null
 const list=(fx?Object.keys(factors).sort():Object.keys(factors)).map(k=>[k,fx?k+' · '+names.of(k):k])
 options('from',list,fx?$('from').value||'SAR':list[0][0])
 options('to',list,fx?$('to').value||'USD':list[1][0]);update()
 }
 $('swap').onclick=()=>{const a=$('from').value;$('from').value=$('to').value;$('to').value=a;update()}
 for(const k of ['amount','from','to'])$(k).oninput=update
 if(!fx){
 options('kind',Object.keys(units).map(k=>[k,k]))
 $('kind').onchange=()=>{factors=units[$('kind').value];fill()};$('kind').onchange();return
 }
 refreshDaily=async()=>{
 try{
 const data=await feed('rates')
 if(version!==ticket)return
 factors=data.rates;fill()
 $('source').innerHTML='أسعار استرشادية • '+fmt(new Date(data.stamp*1000),{dateStyle:'medium'})+' · <a href="https://www.exchangerate-api.com" target="_blank" rel="noopener">ExchangeRate-API</a>'
 }catch{if(version===ticket)$('answer').textContent='تعذر تحديث الأسعار، أعد فتح المحوّل'}
 }
 $('answer').textContent='جارٍ تحديث الأسعار…';refreshDaily()
}
async function weather(){
 const ticket=version
 display(pick('town','المدينة')+result+'<small>توقيت السعودية · <a href="https://open-meteo.com/" target="_blank" rel="noopener">Open-Meteo</a></small>')
 $('answer').textContent='جارٍ التحميل…'
 try{
 const data=await appData()
 if(version!==ticket)return
 options('town',Object.entries(data.cities).map(([k,[n]])=>[k,n]),city)
 let weatherRequest=0
 refreshDaily=async()=>{
 const town=$('town').value,requestId=++weatherRequest
 try{
 const w=await feed(town)
 if(ticket!==version||town!==city||requestId!==weatherRequest)return
 const c=w.weather_code
 $('answer').textContent=(c===0?'صحو ☀️':c<=3?'غيوم 🌥️':c<=48?'ضباب':c>=95?'عواصف رعدية':c>=71&&c<=77?'ثلوج':'أمطار 🌧️')+' · '+w.temperature_2m+'°م\nالرطوبة '+w.relative_humidity_2m+'٪\nالرياح '+w.wind_speed_10m+' كم/س\n'+w.time.slice(0,10)+' • '+saudiTime(new Date(w.time+'+03:00'),false)
 }catch{if(ticket===version&&town===city&&requestId===weatherRequest)$('answer').textContent='تعذّر جلب الطقس. جرّب اختيار المدينة مجددًا.'}
 }
 $('town').onchange=()=>{city=$('town').value;$('answer').textContent='جارٍ التحديث…';refreshDaily()};refreshDaily()
 }catch{if(version===ticket)$('answer').textContent='تعذّر تحميل المدن'}
}
async function personal(q,day=q?'quran':iso()){
 const ticket=++version
 if(!tg?.initData){display('<article>افتح التطبيقات التفاعلية من الخاص في تيليجرام لحفظ بياناتك بأمان.</article>');return}
 display('<p>جارٍ التحميل…</p>')
 async function sync(body){
 const r=await fetch('/api/student/daily',{method:'POST',headers:{'Content-Type':'application/json','X-Telegram-Init-Data':tg.initData},body:JSON.stringify({day,...body})})
 const data=await r.json()
 if(!r.ok)throw Error(data.error||'تعذّر الاتصال')
 return data
 }
 async function save(body){
 try{
 $('view').inert=true
 const {value,rev}=await sync(body)
 if(version!==ticket)return
 const write=v=>save({value:v,rev})
 if(q){
 display('<h2>ختم القرآن • مصحف ٦٠٤ صفحات</h2><progress max="604" value="'+value+'"></progress><article class="stat">'+(value===604?'أتممت الختمة 🎉':'الصفحة التالية '+(value+1))+'\n'+(value*100/604).toFixed(1)+'٪ · المتبقي '+(604-value)+' صفحة</article>'+field('page','آخر صفحة أتممتها','number',value)+'<div class="row"><button class="on" id="save">حفظ</button><button id="plus">قرأت صفحة</button></div><small id="hint"></small>')
 $('save').onclick=()=>{const n=+$('page').value;if($('page').value&&Number.isInteger(n)&&n>=0&&n<=604)write(n);else $('hint').textContent='أدخل رقمًا من ٠ إلى ٦٠٤'}
 $('plus').disabled=value===604;$('plus').onclick=()=>write(value+1)
 }else{
 display(field('when','مهامي اليومية','date',day)+'<progress max="'+(value.length||1)+'" value="'+value.filter(t=>t[1]).length+'"></progress><b>أنجزت '+value.filter(t=>t[1]).length+' من '+value.length+'</b><div id="tasks"></div><div class="row">'+field('task','مهمة جديدة','text')+'<button class="on" id="add">إضافة</button></div>')
 $('when').onchange=()=>{if($('when').value)personal(false,$('when').value)}
 value.forEach(([name,done],j)=>{
 const line=document.createElement('div');line.className='line'
 line.innerHTML='<label><input type="checkbox"></label><button>حذف</button>'
 line.firstChild.append(name);const check=line.querySelector('input')
 check.checked=done;check.onchange=()=>write(value.map((t,k)=>k===j?[name,!done]:t))
 line.lastChild.onclick=()=>write(value.filter((_,k)=>j!==k))
 $('tasks').append(line)
 })
 $('task').maxLength=120;$('add').disabled=value.length>=60
 $('add').onclick=()=>{const n=$('task').value.trim();if(n)write([...value,[n,false]])}
 $('task').onkeydown=e=>{if(e.key==='Enter')$('add').click()}
 }
 }catch(e){if(version===ticket){display('<article id="fail"></article><button id="reload">إعادة التحميل</button>');$('fail').textContent=e.message;$('reload').onclick=()=>personal(q,day)}}
 finally{if(version===ticket)$('view').inert=false}
 }
 await save({})
}
function daily(i){
 refreshDaily=null
 ;[weather,()=>personal(false),()=>dates(true),()=>dates(false),()=>convert(true),()=>convert(false),events,()=>personal(true)][i-8]()
}
let lastDay=iso()
function renew(){
 const now=iso()
 if(lastDay!==now){
 if(screen===14)events($('category').value)
 if(screen===9&&$('when')?.value===lastDay&&!$('task')?.value)personal(false)
 if(screen===10)$('fields').oninput()
 if(screen===4)openApp(4)
 lastDay=now
 }
}
setInterval(renew,30000)
setInterval(()=>{if([8,12].includes(screen))refreshDaily?.()},900000)
document.addEventListener('visibilitychange',()=>{if(!document.hidden){renew();if([8,12].includes(screen))refreshDaily?.()}})

// Only a signed Telegram launch can register a visit. Public previews just
// read aggregate totals, without increasing the counter.
let visitPending=Boolean(tg?.initData),statsBusy=false,statsLast=0
async function refreshStats(){
 if(document.hidden||screen!==-1||statsBusy||Date.now()-statsLast<29000)return
 statsBusy=true
 try{
  if(visitPending){
   const visit=await fetch('/api/student/visit',{
    method:'POST',credentials:'omit',cache:'no-store',
    headers:{'Content-Type':'application/json','X-Telegram-Init-Data':tg.initData},
    body:'{}',signal:AbortSignal.timeout?.(8000)
   })
   if(visit.ok||visit.status===401)visitPending=false
  }
  const res=await fetch('/apps/stats.json',{cache:'no-store',signal:AbortSignal.timeout?.(8000)})
  if(!res.ok)throw Error()
  const {users,groups}=await res.json()
  if(![users,groups].every(n=>Number.isSafeInteger(n)&&n>=0))throw Error()
  $('userTotal').textContent=users.toLocaleString('ar-SA')
  $('groupTotal').textContent=groups.toLocaleString('ar-SA')
  statsLast=Date.now()
  $('statsError').hidden=true
 }catch{
  $('statsError').hidden=false
 }finally{statsBusy=false}
}
setInterval(refreshStats,30000)
document.addEventListener('visibilitychange',refreshStats)
