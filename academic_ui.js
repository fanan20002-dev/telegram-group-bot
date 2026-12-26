'use strict';
const tg=window.Telegram && window.Telegram.WebApp;
if(tg){if(typeof tg.ready==='function')tg.ready();if(typeof tg.expand==='function')tg.expand();}
const $=id=>document.getElementById(id), program=$('program'), filter=$('filter'), status=$('status'), retry=$('retry'), freshness=$('freshness'), results=$('events');
const signed=Boolean(tg&&tg.initData);
if(signed&&window.location.hash.startsWith('#tgWebApp'))$('back').hash=window.location.hash;
const knownFilters=new Set(['current','upcoming','active','ended','all']);
const num=new Intl.NumberFormat('ar-SA',{maximumFractionDigits:0});
const dateFmt=new Intl.DateTimeFormat('ar-SA-u-ca-gregory',{timeZone:'Asia/Riyadh',day:'numeric',month:'long',year:'numeric'});
const hijriFmt=new Intl.DateTimeFormat('ar-SA-u-ca-islamic-umalqura',{timeZone:'Asia/Riyadh',day:'numeric',month:'long',year:'numeric'});
const timeFmt=new Intl.DateTimeFormat('ar-SA-u-ca-gregory',{timeZone:'Asia/Riyadh',hour:'numeric',minute:'2-digit'});
const MAX_AGE=45*60;
const labels={upcoming:'قادم',active:'جارٍ الآن',ended:'انتهى'};
let model={news:[],sources:[],events:[],subscriptions:{},subscriptionsTargets:{}},offset=0,busy=false,lastFetch=0,previousStates='',cards=[];
const currentTime=()=>Date.now()/1000+offset;
function node(tag,cls,content){const n=document.createElement(tag);if(cls)n.className=cls;if(content!==undefined)n.textContent=content;return n;}
function safeSource(url){
 try{const a=new URL(url);return a.protocol==='https:' && (a.hostname==='kfu.edu.sa'||a.hostname.endsWith('.kfu.edu.sa'))?a.href:null;}catch(_){return null;}
}
function link(url,label){const safe=safeSource(url);if(!safe)return null;const a=node('a','source',label);a.href=safe;a.target='_blank';a.rel='noopener noreferrer';return a;}
function state(e,t){return t<e.start?'upcoming':t<e.end?'active':'ended';}
function units(n){
 let sec=Math.max(0,Math.ceil(n));
 if(sec<60)return num.format(sec)+' ثانية';
 let minutes=Math.ceil(sec/60),days=Math.floor(minutes/1440),hours=Math.floor(minutes%1440/60),mins=minutes%60;
 return [days?num.format(days)+' يوم':null,hours?num.format(hours)+' ساعة':null,mins && !days?num.format(mins)+' دقيقة':null].filter(Boolean).join(' و');
}
function gregorian(iso,ts){
 const safe=typeof iso==='string' && /^\d{4}-\d{2}-\d{2}$/.test(iso)?Date.parse(iso+'T09:00:00Z'):NaN;
 return dateFmt.format(new Date(Number.isFinite(safe)?safe:ts*1000));
}
function hijri(value,iso,ts){
 if(value)return String(value).replace(/[0-9]/g,d=>'٠١٢٣٤٥٦٧٨٩'[+d]);
 const safe=typeof iso==='string'?Date.parse(iso+'T09:00:00Z'):NaN;
 return hijriFmt.format(new Date(Number.isFinite(safe)?safe:ts*1000));
}
function dateText(e,end){
 const key=end?'end':'start',stamp=e[key],iso=e[key+'Date'];
 return gregorian(iso,stamp)+' · '+hijri(e[key+'Hijri'],iso,stamp)+(e[key+'Timed']?' · '+timeFmt.format(new Date(stamp*1000)):'');
}
function setStatus(text,error){status.textContent=text;status.dataset.error=String(Boolean(error));}
function renderNews(){
 const banner=$('calendar-news');
 if(!banner)return;
 banner.replaceChildren();
 for(const notice of model.news){
  if(!['distance','general'].includes(notice.id)||!/^14[0-9]{2}-[1-3]$/.test(notice.edition))continue;
  const [year,term]=notice.edition.split('-').map(Number);
  const label=notice.id==='distance'?'التعليم عن بُعد':'الانتظام';
  const line=node('p');line.append(node('strong','','جديد'),node('span','',label+' · الفصل '+num.format(term)+' · '+num.format(year)+' هـ'));
  const official=link(notice.url,'المصدر الرسمي ↗');if(official)line.append(official);
  banner.append(line);
 }
 banner.hidden=banner.childElementCount===0;
}
function renderSources(){
 renderNews();
 const chosen=program.value;
 const options=model.sources.map(s=>new Option(s.id==='general'?'الانتظام':s.id==='distance'?'التعليم عن بُعد':s.label,s.id));
 program.replaceChildren(...options);
 program.value=model.sources.some(s=>s.id===chosen)?chosen:
  (model.sources.find(s=>s.id==='distance')||model.sources[0])?.id||'';
 const list=$('sources');list.replaceChildren();
 model.sources.filter(s=>!program.value||s.id===program.value).forEach(s=>{
  const li=node('li'); const a=link(s.url,s.label);li.append(a||node('span','',s.label));
  if(s.checkedAt)li.append(document.createTextNode(' · آخر تحقق: '+dateFmt.format(new Date(s.checkedAt*1000))+'، '+timeFmt.format(new Date(s.checkedAt*1000))+(currentTime()-s.checkedAt>MAX_AGE?' (قديم)':'')));
  else li.append(document.createTextNode(' · التحقق غير متاح بعد'));
  list.append(li);
 });
 $('footer').hidden=!model.sources.length;
 const stale=model.sources.filter(s=>(!program.value||program.value===s.id)&&(!s.checkedAt||currentTime()-s.checkedAt>MAX_AGE));
 freshness.hidden=!stale.length;
 freshness.textContent=stale.length?'قد لا تكون بعض المواعيد محدّثة. راجع المصدر الرسمي: '+stale.map(s=>s.label).join('، ')+'.':'';
}
function eventCard(e,t){
 const s=state(e,t),article=node('article','card'),badge=node('span','badge',e.point&&s==='active'?'اليوم':labels[s]);
 badge.dataset.state=s;article.append(badge,node('h2','',e.title));
 if(model.sources.length>1){const source=model.sources.find(v=>v.id===e.source);if(source) article.append(node('p','subhead',source.label));}
 const dates=node('div','date-list');dates.append(node('span','',(e.point?'التاريخ: ':'البداية: ')+dateText(e,false)));
 if(!e.point&&(e.endDate!==e.startDate||e.startTimed||e.endTimed))dates.append(node('span','','النهاية: '+dateText(e,true)));
 article.append(dates);
 const timer=node('p','countdown');article.append(timer);
 const selected=new Set(model.subscriptions[e.id]||[]);
 if(signed&&((s!=='ended'&&(!e.point||s==='upcoming'))||selected.size)){
  const options=node('div','remind');
  const target=model.subscriptionsTargets[e.id]||(s==='active'&&!e.point?'end':'start');
  const elapsed=target==='start'&&s!=='upcoming';
  const heading=node('p','subhead',s==='ended'?'تنبيهات محفوظة':elapsed?'تنبيه بداية الموعد انتهى. ألغِه أولًا لتفعيل تنبيه النهاية.':target==='end'?'نبّهني قبل نهاية الموعد':'نبّهني قبل بداية الموعد');
  for(const [lead,label] of [[1440,'قبل ٢٤ ساعة'],[60,'قبل ساعة']]){
   if((s==='ended'||elapsed)&&!selected.has(lead))continue;
   const button=node('button','',label);button.type='button';button.dataset.eventId=e.id;button.dataset.lead=String(lead);button.setAttribute('aria-pressed',String(selected.has(lead)));
   button.setAttribute('aria-label',label+' — '+e.title);button.disabled=busy;
   button.addEventListener('click',()=>{if(selected.has(lead))selected.delete(lead);else selected.add(lead);void request('set',{eventId:e.id,leads:[...selected]},button);});
   options.append(button);
  }
  article.append(heading,options);
 }
 const source=link(e.url,'المصدر الرسمي ↗');if(source)article.append(source);
 cards.push({e,timer});
 return article;
}
function render(){
 const t=currentTime(),selected=program.value,scope=knownFilters.has(filter.value)?filter.value:'current';
 previousStates=model.events.map(e=>state(e,t)).join(',');
 const visible=model.events.filter(e=>{
  if(selected&&selected!==e.source)return false;
  const s=state(e,t);return scope==='all'||scope===s||(scope==='current'&&s!=='ended');
 }).sort((a,b)=>{
  const sa=state(a,t),sb=state(b,t),order={active:0,upcoming:1,ended:2};
  return order[sa]-order[sb]||(sa==='active'?a.end-b.end:sa==='ended'?b.end-a.end:a.start-b.start)||a.title.localeCompare(b.title,'ar');
 });
 cards=[];
 results.replaceChildren(...(visible.length?visible.map(e=>eventCard(e,t)):[node('p','empty',selected==='distance'&&scope==='current'?'لا توجد مواعيد جارية أو قادمة في آخر تقويم منشور للتعليم عن بُعد. تقدر تعرض المواعيد المنتهية أو تراجع المصدر الرسمي أدناه.':'ما فيه مواعيد ضمن الحالة المختارة.')]));
 paint();
}
function paint(){
 const t=currentTime();
 if(!busy && previousStates!==model.events.map(e=>state(e,t)).join(',')){render();return;}
 for(const {e,timer} of cards){
  const s=state(e,t);timer.textContent=s==='upcoming'?'يبدأ بعد '+units(e.start-t):s==='active'?(e.point?'الموعد اليوم':'ينتهي بعد '+units(e.end-t)):(e.point?'مضى هذا الموعد':'هذا الموعد انتهى');
 }
}
async function request(action='list',extra={},button){
 if(busy)return;
 if(!signed && action==='set'){setStatus('افتح التقويم من «التطبيقات التفاعلية» داخل بوت تيليجرام لتفعيل التنبيهات.',true);return;}
 const restoreFocus=button&&document.activeElement===button;
 for(const b of results.querySelectorAll('button'))b.disabled=true;
 retry.hidden=true;busy=true;
 const requestTime=Date.now();
 let apiError='';
 const abort=new AbortController(),timeout=setTimeout(()=>abort.abort(),15000);
 try{
  const res=await fetch('/api/academic',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({initData:signed?tg.initData:'',action,...extra}),signal:abort.signal});
  const data=await res.json();
  if(!res.ok||!data.ok){if(typeof data?.error==='string')apiError=data.error.replace(/[\u0000-\u001f\u007f]/g,' ').trim().slice(0,350);throw new Error('request');}
  const server=Number(data.now);if(Number.isFinite(server)&&server>0)offset=server-(requestTime+Date.now())/2000;
  model={news:Array.isArray(data.news)?data.news:[],sources:Array.isArray(data.sources)?data.sources:[],events:Array.isArray(data.events)?data.events.filter(e=>Number.isFinite(e.start)&&Number.isFinite(e.end)&&e.end>e.start):[],subscriptions:data.subscriptions||{},subscriptionsTargets:data.subscriptionsTargets||{}};
  lastFetch=Date.now();
  setStatus(action==='set'?'تم حفظ إعدادات التنبيه.':model.events.length?(signed?'المواعيد أدناه بتوقيت السعودية.':'العرض بتوقيت السعودية. لتفعيل التنبيهات، افتح التقويم من داخل البوت.'):'المواعيد غير متاحة الآن. جرّب مرة ثانية.');
 }catch(_){
  setStatus(apiError||(action==='set'?'تعذّر حفظ التنبيه. جرّب مرة ثانية.':model.events.length?'تعذّر تحديث التقويم الآن. المعروض هو آخر بيانات وصلت.':(!signed?'افتح التقويم من «التطبيقات التفاعلية» داخل بوت تيليجرام.':'تعذّر تحميل التقويم. تأكد من الاتصال أو افتح التطبيق من البوت مجددًا.')),true);
  retry.hidden=false;
 }finally{
  clearTimeout(timeout);busy=false;
  if(model.sources.length||model.events.length){renderSources();render();}
  if(restoreFocus){const replacement=[...results.querySelectorAll('button')].find(b=>b.dataset.eventId===button.dataset.eventId&&b.dataset.lead===button.dataset.lead);if(replacement)replacement.focus();}
 }
}
program.addEventListener('change',()=>{renderSources();render();});filter.addEventListener('change',render);
retry.addEventListener('click',()=>void request());
document.addEventListener('visibilitychange',()=>{if(!document.hidden){paint();if(Date.now()-lastFetch>60000)void request();}});
setInterval(()=>{if(!document.hidden)paint();},1000);
setInterval(()=>{if(!document.hidden&&Date.now()-lastFetch>=60000)void request();},60000);
void request();
