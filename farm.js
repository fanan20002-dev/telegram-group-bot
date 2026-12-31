'use strict';
const tg=window.Telegram?.WebApp,$=id=>document.getElementById(id);
const directStart=tg?.initDataUnsafe?.start_param;
const group=new URLSearchParams(location.search).get('group')||
 (typeof directStart==='string'&&/^f_[1-9]\d{0,15}_[a-f0-9]{32}$/.test(directStart)?directStart:null);
const tabId=window.crypto?.randomUUID?.()??(Date.now().toString(36)+Math.random().toString(36).slice(2));
const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const num=x=>Number(x||0).toLocaleString('ar-SA');
const tstamp=x=>new Date(x*1000).toLocaleString('ar-SA',{calendar:'gregory',month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'});
const codeFmt=x=>String(x).replace(/[0-9]/g,c=>'٠١٢٣٤٥٦٧٨٩'[Number(c)]);
const assets={sheep:['غنمة',145,105,'صوف'],hen:['دجاجة',92,65,'بيض'],cow:['بقرة',310,235,'حليب'],goat:['ماعز',175,125,'حليب ماعز'],bee:['خلية نحل',220,165,'عسل']};
const products={feed:['علف',10,3],seed_wheat:['بذور قمح',7,2],seed_tomato:['بذور طماطم',10,3],wheat:['قمح',14,8],tomato:['طماطم',18,12],egg:['بيض',13,9],milk:['حليب',22,16],goatmilk:['حليب ماعز',19,13],wool:['صوف',17,12],honey:['عسل',28,22],flour:['دقيق',23,17],bread:['خبز',32,25],cheese:['جبن',39,32],wood:['خشب',15,6]};
const buildings={house:['البيت','المستوى ٢ يفتح المصانع والمعدات المتقدمة.',3],barn:['الحظيرة','تزيد سعتها أربعة حيوانات لكل مستوى.',4],store:['المخزن','يضيف ٢٤ وحدة مساحة عند كل توسعة.',5],land:['الأرض','كل توسعة تضيف قطعتين للزراعة.',5],well:['البئر','يسرّع نمو المحاصيل.',3],mill:['المطحنة','تحوّل القمح إلى دقيق أو علف.',1],oven:['المخبز','يحوّل الدقيق إلى خبز.',1],dairy:['معمل الألبان','يحوّل الحليب إلى جبن.',1],feeder:['المعلف الآلي','يعلف الحيوان بعد جمع إنتاجه إذا كان العلف متوفرًا.',1],gate:['الباب الآلي','يدخل القطيع ويغلق الحظيرة ليلاً عندما تفتح المزرعة.',1],tractor:['الجرار','يوفّر ٨ ثوانٍ من وقت العمل في كل عملية.',1]};
const recipes={flour:['mill','٣ قمح ← ٢ دقيق · ١٥ دقيقة'],bread:['oven','٢ دقيق ← ٢ خبز · ١٢ دقيقة'],cheese:['dairy','٣ حليب ← ٢ جبن · ٢٠ دقيقة'],feed:['mill','٢ قمح ← ٣ علف · ٣ دقائق']};
let state,active='world',serverTime=0,busy=false,zoomed=false,visiting=null,animFrame=0,lastDraw=0,statusTimer;
let audio,sound=true,wind,warningKey='',lastAnimal=0,soundPick=0,lastMachinery=0,machineCursor=0;
let sceneFocus=null,sceneFx={},sceneSnapshot=null;
const machineSounds={tractor:'tractor',feeder:'feeder',gate:'gate',mill:'mill',oven:'oven',dairy:'dairy'};const audioCache={},pending=new Map();
try{sound=localStorage.farmSound!=='off';tg?.ready();tg?.expand();tg?.setHeaderColor?.('#081816')}catch{}
const now=()=>serverTime?Math.floor((Date.now()+serverTime)/1000):Math.floor(Date.now()/1000);
const product=k=>products[k]?.[0]||k;
const animal=k=>assets[k]?.[0]||k;
const money=n=>'<span class="tinycoin">'+num(n)+' ❋</span>';
const timer=end=>'<span class="timer" data-end="'+Number(end||0)+'"></span>';
const button=(act,label,params={},ghost=false)=>'<button type="button" '+(ghost?'class="ghost" ':'')+'data-act="'+esc(act)+'"'+Object.entries(params).map(([k,v])=>' data-'+k+'="'+esc(v)+'"').join('')+'>'+esc(label)+'</button>';
const person=p=>esc(p.name)+(p.serial?' · <bdi class="numbers">'+codeFmt(p.serial)+'</bdi>':'');
function say(text,isError=false){clearTimeout(statusTimer);$('status').textContent=text||'';$('status').classList.toggle('warn',isError);if(text)statusTimer=setTimeout(()=>{$('status').textContent=''},6400)}
function id(){return window.crypto?.randomUUID?.()??(Date.now().toString(36)+Math.random().toString(36).slice(2)+Math.random().toString(36).slice(2))}
const readonly=new Set(['state','find','visit','estate_view','leaderboard']);
const shelterActions=new Set(['herd','door','release']),foreground=new Map();
let flight=Promise.resolve(),penFeedback='',penError=false;
function penNotice(text,error=false){
 penFeedback=text;penError=error;
 for(const id of ['herdFeedback','animalsHerdFeedback']){
  const item=$(id);
  if(item){item.textContent=text;item.classList.toggle('warn',error);}
 }
}
function penSummary(s){
 if(!s?.animals)return '';
 const inside=s.animals.filter(a=>a.inside).length;
 return 'داخل الحظيرة: '+num(inside)+' من '+num(s.animals.length)+' · الباب '+(s.door?'مغلق':'مفتوح');
}
function call(act='state',data={},silent=false){
 if(!tg?.initData||!group)return Promise.resolve(null);
 const background=act==='state'&&silent;
 if(background&&(busy||foreground.size))return Promise.resolve(null);
 const context={yard:state?.yard??1,yardEpoch:state?.yardEpoch??0,...data};
 const k=JSON.stringify([act,context]);
 if(!background&&foreground.has(k))return foreground.get(k);
 if(shelterActions.has(act))penNotice(busy?'طلبك محفوظ، ننتظر انتهاء التحديث…':'جارٍ تنفيذ طلب الحظيرة…');
 const task=flight.then(()=>perform(act,context,k,silent));
 flight=task.catch(()=>null);
 if(!background){
  foreground.set(k,task);
  const release=()=>foreground.delete(k);
  task.then(release,release);
 }
 return task;
}
async function perform(act,context,k,silent){
 busy=true;
 const body={group,action:'farm_'+act,tab:tabId,visible:!document.hidden,...context};
 if(!readonly.has(act)){body.op=pending.get(k)||id();pending.set(k,body.op)}
 const feedback=(text,error=false)=>{
  if(shelterActions.has(act))penNotice(text,error);
  if(!silent||error&&act!=='state')say(text,error);
 };
 let clean=false,timeout,signal;
 try{
  if(typeof globalThis.AbortSignal?.timeout==='function')signal=AbortSignal.timeout(9000);
  else if(typeof AbortController==='function'){
    const controller=new AbortController();signal=controller.signal;
    timeout=setTimeout(()=>controller.abort(),9000);
  }
  const r=await fetch('/api/lounge',{method:'POST',credentials:'omit',cache:'no-store',headers:{'Content-Type':'application/json','X-Telegram-Init-Data':tg.initData},body:JSON.stringify(body),signal});
  const res=await r.json();
  if(!r.ok){
   clean=r.status>=400&&r.status<500;
   feedback(res.error||'تعذّر تحديث المزرعة.',true);
   if(silent&&act==='state'&&(r.status===401||r.status===403))say(res.error||'أعد فتح مزرعتك.',true);
   return null;
  }
  if(act==='leaderboard'){
   clean=true;
   if(Array.isArray(res.farmLeaderboard))return res.farmLeaderboard;
   feedback('تعذّر تحميل الترتيب.',true);return null;
  }
  const next=res.farmState;
  if(!next?.me){feedback('تعذّر تحميل المزرعة.',true);return null}
  clean=true;
  const previous=state,oldNotice=previous?.notice;
  if(previous?.yard!==undefined&&previous.yard!==next.yard){
   penNotice('');sceneFocus=null;sceneFx={};zoomed=false;showSceneFocus();
  }
  state=next;
  cacheScene();
  if(previous&&previous.yard===next.yard){
   if(next.buildings?.tractor&&['plant','harvest'].includes(act)&&previous.plots.length!==next.plots.length)equipmentPulse('tractor');
   if(next.buildings?.gate&&previous.door!==next.door)equipmentPulse('gate');
   if(next.buildings?.feeder&&act==='collect'&&next.stock.feed<(previous.stock.feed||0))equipmentPulse('feeder');
   if(act==='craft')for(const k of ['mill','oven','dairy']){
    if(next.jobs?.[k]&&!previous.jobs?.[k])equipmentPulse(k);
   }
  }
serverTime=next.now*1000-Date.now();
  if(shelterActions.has(act)){
    const outcome=act==='herd'
      ?(next.door?'القطيع داخل الحظيرة والباب مغلق.':'القطيع داخل الحظيرة. اضغط «إغلاق الباب» لتأمينه.')
      :act==='release'?'القطيع في المرعى.':(next.door?'أُغلق باب الحظيرة.':'فُتح باب الحظيرة.');
    feedback(outcome);
  }else if(state.notice&&state.notice!==oldNotice)say(state.notice);
  else if(!silent&&!readonly.has(act))say('تم الحفظ.');
  if(state.nightAlert&&warningKey!==String(state.worldCycle)){
   warningKey=String(state.worldCycle);playSound('wolf',.69);
  }
  if(act!=='find'&&act!=='visit')render();
  return next;
 }catch{
  if(!silent)feedback('الاتصال متقطع. جرّب نفس العملية مرة ثانية.',true);
  return null;
 }finally{
  if(timeout!==undefined)clearTimeout(timeout);
  if(clean)pending.delete(k);
  if(pending.size>70)pending.delete(pending.keys().next().value);
  busy=false;
 }
}
function soundLabel(){$('sound').textContent=sound?'🔊 أصوات المزرعة':'🔇 الأصوات مكتومة';$('sound').setAttribute('aria-pressed',String(sound))}
function equipmentPulse(k){
 sceneFx[k]=performance.now()/1000+3;
 if(machineSounds[k])playSound(machineSounds[k],k==='tractor'?.34:.26);
}
function cacheScene(){if(state)sceneSnapshot={...state,sceneFx,visualNow:now()};}
function audioGet(k){
 if(!audio)return Promise.resolve(null);
 if(audioCache[k])return audioCache[k];
 // A temporary network/decode failure must not permanently silence this sound.
 const job=fetch('/farm/audio/'+k+'.mp3',{credentials:'omit',signal:window.AbortSignal?.timeout?.(9000)})
  .then(r=>r.ok?r.arrayBuffer():Promise.reject()).then(x=>audio.decodeAudioData(x))
  .catch(()=>{if(audioCache[k]===job)delete audioCache[k];return null});
 audioCache[k]=job;return job;
}
function playSound(k,volume=.28){
 if(!sound||!audio||audio.state!=='running'||document.hidden)return;
 audioGet(k).then(buf=>{if(!buf||!sound||document.hidden)return;
 const src=audio.createBufferSource(),gain=audio.createGain();
 src.buffer=buf;gain.gain.value=volume;src.connect(gain);gain.connect(audio.destination);
 src.onended=()=>{src.disconnect();gain.disconnect()};src.start();
 });
}
function unlock(){
 if(!sound)return;
 try{
  audio??=new (window.AudioContext||window.webkitAudioContext)();
  audio.resume().then(()=>{
   if(state?.nightAlert)playSound('wolf',.69);
   if(wind||document.hidden)return;
   audioGet('wind').then(track=>{if(!track||wind||!sound||document.hidden)return;
    const src=audio.createBufferSource(),gain=audio.createGain();src.buffer=track;src.loop=true;gain.gain.value=.18;
    src.connect(gain);gain.connect(audio.destination);src.onended=()=>{src.disconnect();gain.disconnect()};
    wind=src;src.start()});
  }).catch(()=>{});
 }catch{}
}
function stopAudio(){if(wind){try{wind.stop()}catch{}wind=null}audio?.suspend().catch(()=>{})}
$('sound').onclick=()=>{sound=!sound;try{localStorage.farmSound=sound?'on':'off'}catch{}soundLabel();if(sound)unlock();else stopAudio()};
soundLabel();
document.addEventListener('pointerdown',unlock,{once:true,capture:true});
function gameTab(t){
 active=t;
 if(t!=='world')visiting=null;
 render();
}
document.querySelectorAll('[data-tab]').forEach(b=>b.onclick=()=>gameTab(b.dataset.tab));
function showSceneFocus(){
 $('zoom').setAttribute('aria-pressed',String(zoomed));
 $('zoom').textContent=zoomed?'إعادة العرض':'تقريب الخريطة';
 const box=$('terrainDetail');if(!box)return;
 box.hidden=!zoomed;
 if(!zoomed){box.textContent='';return;}
 const target=sceneFocus;
 if(target?.kind==='animal'){
  box.textContent=animal(target.key)+(target.inside?' · داخل الحظيرة. العلف من تبويب الحيوانات.':' · تتوقف لترعى عند الاقتراب. العلف من تبويب الحيوانات.');
 }else if(target?.kind==='machine'){
  const k=target.key;
  box.textContent=(window.FarmScene?.machineName?.[k]||buildings[k]?.[0]||'المعدة')+' · '+(buildings[k]?.[1]||'تظهر بحسب حالتها داخل المزرعة.');
 }else if(target?.kind==='plot'){
  const crop=state?.plots.find((p,i)=>(p.slot??i)===target.slot);
  box.textContent='قطعة '+num(target.slot+1)+' · '+(crop?product(crop.item)+(crop.end<=now()?' جاهز للحصاد':' قيد النمو'):'أرض فاضية للزراعة');
 }else box.textContent='منظر قريب للمرعى. اضغط على حيوان أو قطعة أرض أو معدة للتركيز عليها.';
}
$('zoom').onclick=()=>{zoomed=!zoomed;sceneFocus=null;showSceneFocus()};
$('barnLook')?.addEventListener('click',()=>{
 sceneFocus={kind:'machine',key:'barn',x:750,y:326};zoomed=true;showSceneFocus();
});
$('terrain').onclick=ev=>{
 if(!state||active!=='world')return;
 const hit=window.FarmScene?.pick?.($('terrain'),ev.clientX,ev.clientY);if(!hit)return;
 if(hit.kind==='ground'&&!zoomed)return;
 sceneFocus=hit;zoomed=true;showSceneFocus();
};

function renderWorld(){
 const s=state,project=s.project;
 $('worldDetails').innerHTML='<article class="card"><h2>وقت العمل</h2><div class="tags"><span class="tag">متبقي '+num(Math.floor(s.work/60))+' دقيقة و'+num(s.work%60)+' ث</span><span class="tag">يتجدد بعد '+timer(s.reset)+'</span><span class="tag">باب الحظيرة '+(s.door?'مغلق':'مفتوح')+'</span></div><p class="note">الإنتاج يكمل وأنت خارجها. المحفظة والتجميع متاحان إذا انتهى وقت العمل.</p></article>'+
 '<article class="card"><h2>الأرض · '+num(s.plots.length)+' / '+num(s.field)+'</h2>'+
 Array.from({length:s.field},(_,i)=>{
  const p=s.plots.find((q,j)=>(q.slot??j)===i);
  return '<div class="line"><span>قطعة '+num(i+1)+' · '+(p?esc(product(p.item))+' · '+timer(p.end):'فارغة')+'</span><div class="buttons">'+
   (p?button('harvest','احصد',{id:p.id})+(s.buildings.well&&!p.watered&&p.end>now()?button('water','اسقِها',{id:p.id},true):''):
    button('plant','ازرع قمحًا',{crop:'wheat',slot:i})+button('plant','ازرع طماطم',{crop:'tomato',slot:i},true))+'</div></div>';
 }).join('')+'</article>'+
 (s.guest?'':'<article class="card"><h2>مشروع القرية</h2>'+(project.done?'<p>اكتملت مشاريع القرية.</p>':'<p>'+esc(project.name)+'</p>'+Object.entries(project.need).map(([k,v])=>'<div class="line"><span>'+esc(product(k))+' '+num(project.current[k])+' / '+num(v)+'</span>'+button('contribute','ساهم',{item:k})+'</div>').join(''))+'</article>');
}
function renderAnimals(){
 const s=state;
 return '<article class="card"><h2>حظيرتك · '+num(s.animals.length)+' / '+num(s.barn)+'</h2><p class="note">العلف في المخزن: '+num(s.stock.feed)+'</p><p class="note" id="animalsHerdSummary">'+esc(penSummary(s))+'</p><div class="buttons">'+button('herd','إدخال القطيع')+button('door',s.door?'فتح الباب':'إغلاق الباب')+button('release','إخراج القطيع',{},true)+'</div><p class="note '+(penError?'warn':'')+'" id="animalsHerdFeedback" role="status">'+esc(penFeedback)+'</p></article><div class="cards">'+s.animals.map(a=>{
 const due=a.ready&&a.ready<=now();
 return '<article class="card"><h3>'+esc(animal(a.type))+'</h3><small>'+(a.inside?'في الحظيرة':'في المرعى')+' · '+esc(assets[a.type]?.[3])+'</small>'+
 '<p>'+(a.ready?timer(a.ready):'تحتاج علفًا')+'</p><div class="buttons">'+(a.ready?button('collect',due?'اجمع الإنتاج':'الجمع',{id:a.id}):button('feed','قدّم العلف',{id:a.id}))+
 (s.locked.includes(a.id)?'<small>مرهون</small>':button('sell_animal','بيع',{id:a.id},true))+'</div></article>';
 }).join('')+'</div><article class="card"><h2>شراء حيوانات</h2><div class="buttons">'+Object.entries(assets).map(([k,v])=>button('buy_animal',v[0]+' · '+num(v[1])+' ❋',{species:k})).join('')+'</div></article>';
}
function renderBuild(){
 const s=state;
 return '<div class="cards">'+Object.entries(buildings).map(([k,v])=>{
 const level=s.buildings[k]||0,job=s.jobs['build:'+k],block=['mill','oven','dairy','gate','tractor'].includes(k)&&s.buildings.house<2;
 return '<article class="card"><h3>'+esc(v[0])+(level?' · '+num(level):'')+'</h3><p class="note">'+esc(v[1])+'</p>'+
 (job?timer(job.end):level>=v[2]?'<small>اكتمل</small>':block?'<small>يفتح بعد ترقية البيت</small>':button('build',(level?'رقِّ':'ابنِ')+' · '+num(s.prices[k])+' ❋',{building:k}))+'</article>';
 }).join('')+'</div><article class="card"><h2>التصنيع</h2>'+Object.entries(recipes).map(([k,[building,text]])=>{
 if(!s.buildings[building])return '<div class="line">'+esc(product(k))+' <small>يحتاج '+esc(buildings[building][0])+'</small></div>';
 const job=s.jobs[building];
 return '<div class="line"><span>'+esc(text)+'</span>'+(job?(job.item===k?timer(job.end)+button('craft_take','اجمع',{building}):'<small>المبنى مشغول</small>'):button('craft','ابدأ',{recipe:k}))+'</div>';
 }).join('')+'</article>';
}
function renderMarket(){
 const s=state;
 return '<article class="card"><h2>سوق القرية</h2><p class="note">المساحة الفاضية في المخزن: '+num(s.stockSpace)+'</p>'+
 Object.entries(products).map(([k,[label,buy,sell]])=>'<div class="line"><div><strong>'+esc(label)+'</strong> <small>عندك '+num(s.stock[k])+'</small></div><div class="buttons">'+button('buy','شراء '+num(buy)+' ❋',{item:k})+(s.stock[k]?button('sell','بيع '+num(sell)+' ❋',{item:k},true)+(!s.guest?button('list','اعرض للاعبين',{item:k},true):''):'')+'</div></div>').join('')+'</article>'+
 (s.guest?'':'<article class="card"><h2>سوق اللاعبين</h2>'+(s.listing.length?s.listing.map(p=>'<div class="line"><span>'+num(p.qty)+' '+esc(product(p.item))+' · '+person(p.seller)+' · '+money(p.total)+'</span>'+button(p.mine?'unlist':'buy_offer',p.mine?'استرجع العرض':'اشترِ العرض',{offer:p.id},p.mine)+'</div>').join(''):'<p class="note">لا توجد عروض حاليًا.</p>')+'</article>');
}
function renderEstates(){
 const s=state,m=s.estate,q=m?.qualification;
 if(!m||!q)return '<p>سوق المزارع غير متاح الآن.</p>';
 const readiness='<p>البناء: <strong>'+num(q.build)+'٪</strong> · الإنتاج: <strong>'+num(q.produce)+'٪</strong>. لكل واحد حد أدنى ٥٠٪.</p>'+
  '<details><summary>ما الذي يُحسب؟</summary><p>البناء: '+q.buildings.map(x=>(x.done?'✓ ':'')+esc(x.name)).join('، ')+'</p><p>الإنتاج الفعلي الذي جمعته: '+q.products.map(x=>(x.done?'✓ ':'')+esc(x.name)).join('، ')+'</p></details>';
 const own=m.offers.find(x=>x.mine);
 const selling=own?(own.yard===s.yard?'<p>هذه المزرعة معروضة؛ أوقفنا العمل فيها إلى أن تُباع أو تُلغي العرض.</p>':'<p>مزرعتك الأخرى معروضة.</p>')+button('estate_cancel','إلغاء عرض مزرعتي',{listing:own.id},true):
  s.yards!==2?'<p class="note">تحتاج مزرعتين لتعرض واحدة وتحتفظ بالأخرى.</p>':q.eligible?button('estate_list','اعرض المزرعة المختارة للبيع'): '<p class="note">أكمل ٥٠٪ في البناء و٥٠٪ في الإنتاج حتى يتاح العرض.</p>';
 const offers=m.offers.length?m.offers.map(o=>'<div class="line"><span><strong>'+esc(o.seller)+'</strong> · المزرعة '+num(o.yard)+'<br>'+money(o.price)+'</span><div class="buttons">'+button('estate_view','معاينة',{listing:o.id},true)+(!o.mine?button('estate_message','تفاوض',{listing:o.id},true)+button('estate_bid','اقترح سعرًا',{listing:o.id,price:o.price}):'')+'</div></div>').join(''):'<p>ما فيه مزارع معروضة الآن.</p>';
 const labels={pending:'ينتظر قبول السعر',accepted:'مقبول وينتظر تأكيد المشتري',cancelled:'أُلغي',sold:'اكتمل البيع'};
 const contracts=m.contracts.length?m.contracts.map(c=>'<div class="line"><span>'+esc(c.other)+' · '+money(c.price)+'<br><small>'+esc(labels[c.state]||c.state)+' · '+esc(tstamp(c.updated))+'</small> <bdi>'+esc(c.id)+'</bdi></span><div class="buttons">'+
  (c.state==='pending'&&c.mine?button('estate_accept','اقبل السعر',{contract:c.id}):'')+
  (c.state==='accepted'&&!c.mine?button('estate_confirm','أكّد الشراء',{contract:c.id,price:c.price}):'')+
  (['pending','accepted'].includes(c.state)?button('estate_decline','إلغاء العقد',{contract:c.id},true):'')+'</div></div>').join(''):'<p>ما عندك عقود بيع أو شراء.</p>';
 return '<article class="card"><h2>أهلية بيع المزرعة '+num(s.yard||1)+'</h2>'+readiness+selling+'</article>'+
  '<article class="card"><h2>المزارع المعروضة للبيع</h2><p class="note">المفاوضة تُحسب ضمن رسائلك العشر اليومية. لا تحوّل رصيدك يدويًا؛ الدفع يتم عند تأكيد العقد.</p>'+offers+'</article>'+
  '<article class="card"><h2>عقود البيع والشراء</h2>'+contracts+'</article>';
}
function renderLeaderboard(rows){
 return '<p class="note">الترتيب حسب رصيد عملات مزرعتي الحالي في هذا القروب، وليس نقاط الألعاب.</p>'+
 (rows.length?rows.map(row=>'<div class="line"><span>'+num(row.rank)+' · '+esc(row.name)+'</span><strong>'+money(row.coins)+'</strong></div>').join(''):'<p>ما فيه مزارعون في الترتيب حتى الآن.</p>');
}
async function showLeaderboard(){
 const rows=await call('leaderboard');
 if(rows)form('ترتيب عملات مزرعتي · أفضل ١٠',renderLeaderboard(rows));
}
function renderWallet(){
 const s=state;
 return (s.guest?'<article class="card"><h2>محفظتي · '+money(s.coins)+'</h2><p>التحويل والدين متاحان لأعضاء القروب.</p></article>':'<article class="card"><h2>محفظتي · '+money(s.coins)+'</h2><p class="note">حد التحويل: ثلاث عمليات أو ١٬٥٠٠ عملة خلال ٢٤ ساعة، داخل القروب فقط.</p><div class="buttons">'+button('money_send','حوّل برقم المزارع')+button('loan_prepare','اعرض دينًا بلا فوائد',{},true)+button('leaderboard','🏆 ترتيب عملات مزرعتي',{},true)+'</div></article>'+
 '<article class="card"><h2>الدين والسداد</h2><p class="note">لا ينتقل المبلغ قبل الموافقة والضمان. بعد الموعد يمكن السداد أو الخصم وفق العقد أو تمديد يتفق عليه الطرفان.</p>'+
 (s.debts.length?s.debts.map(d=>'<div class="line"><span>'+person(d.other)+' · '+money(d.left)+' باقي · '+esc(tstamp(d.due))+' '+(d.late&&d.state==='active'?'<b class="warn">متأخر</b>':'')+'</span><div class="buttons">'+debtButtons(d)+'</div></div>').join(''):'<p class="note">لا توجد عقود.</p>')+'</article>')+
 '<article class="card"><h2>سجل المحفظة</h2>'+s.ledger.map(l=>'<div class="line"><span>'+esc(l.text)+'<br><small>'+esc(tstamp(l.at))+'</small></span><strong class="'+(l.delta<0?'warn':'good')+'">'+(l.delta>0?'+':'')+num(l.delta)+' ❋</strong></div>').join('')+'</article>';
}
function debtButtons(d){
 const prop={loan:d.id};
 if(d.state==='offer')return (d.mine?'بانتظار الموافقة':button('loan_accept','راجع ووافق',prop))+button('loan_decline',d.mine?'اسحب العرض':'ارفض',prop,true);
 if(d.state==='active'){
  let result=d.mine?(d.late?button('loan_collect','خصم المتاح',prop)+button('loan_auto','خصم آلي للمتبقي',prop,true)+button('loan_asset','نفّذ الضمان',prop,true):'')+button('loan_extend','اقترح تمديدًا',prop,true):button('loan_pay','سدّد',prop);
  if(!d.mine&&d.extend)result+=button('loan_extend_ok','وافق على التمديد',prop,true);
  return result+(d.auto?'<small>السداد الآلي مفعّل</small>':'');
 }
 return '<small>'+esc(({paid:'مسدّد',secured:'نُفذ الضمان',closed:'مغلق',expired:'انتهى العرض'})[d.state]||'مغلق')+'</small>';
}
function renderNeighbors(){
 const s=state;
 return '<article class="card"><h2>المزارع القريبة</h2><p class="note">هذه مزارع قريبة داخل اللعبة. الزيارة للمشاهدة ولا تظهر أرقام العضوية.</p>'+
 (s.neighbors.length?s.neighbors.map(p=>'<div class="line"><span>'+person(p)+'</span>'+button('visit','زيارة',{key:p.key})+(p.sale?button('estate_view','معروضة للبيع · '+num(p.asking),{listing:p.sale},true):'')+'</div>').join(''):'<p>ما فيه مزارع قريبة حتى الآن.</p>')+'</article>'+
 '<article class="card"><h2>بريد المزرعة</h2><p class="note">أرسل فقط لرقم عضوية أعطاك إياه صاحبه. المتبقي اليوم: '+num(s.mailLeft)+' من ١٠. يتجدد عند منتصف الليل بتوقيت السعودية.</p>'+
 (s.mailLeft===0?'':button('letter','رسالة برقم العضوية'))+
 (s.mail.length?s.mail.map(m=>'<div class="line"><div><small>'+person(m.mine?m.to:m.sender)+' · '+esc(tstamp(m.at))+'</small><p class="mline">'+esc(m.text)+'</p></div>'+
 (m.mine?'':(m.negotiation&&!m.blocked?button('estate_reply','رد على التفاوض',{mail:m.id},true):'')+button('mail_block',m.blocked?'إلغاء الحظر':'حظر الرسائل',{mail:m.id},true))+'</div>').join(''):'<p class="note">ما وصلتك رسائل.</p>')+'</article>';
}
function journey(s){
 const card=$('journey'),p=s.progress;
 if(!card||!Array.isArray(p?.stages)||!p.stages.length)return;
 const current=p.stages[p.index];
 const next=p.stages[p.index+1];
 const base=current?.target||0;
 $('stageName').textContent=current?current.title:'بداية الرحلة';
 $('stageProgress').max=Math.max(1,(next?.target??p.peak)-base);
 $('stageProgress').value=next?Math.max(0,Math.min(p.peak-base,$('stageProgress').max)):$('stageProgress').max;
 $('stageGoal').textContent=next?'التالي: '+next.title+' عند '+num(next.target)+' عملة · باقي '+num(Math.max(0,next.target-p.peak)): 'وصلت إلى آخر مرحلة.';
 $('stageTip').textContent=(next||current)?.tip||'';
 $('stageList').innerHTML=p.stages.map((x,i)=>'<li>'+(i<=p.index?'✓ ':'')+esc(x.title)+' · '+num(x.target)+' عملة</li>').join('');
 const gift=$('firstHarvestGift'),reward=s.milestoneGift;
 if(gift){
  gift.hidden=!reward||reward.status==='expired';
  gift.textContent=reward?.status==='received'?'🎁 استلمت هدية الحصاد الأول: '+num(reward.amount)+' عملة.':
   reward?'🎁 هدية '+num(reward.amount)+' عملة: احصد محصولًا وبلغ '+num(reward.target)+' عملة خلال أول ٣٠ يومًا.':'';
 }
 card.hidden=false;
}
function yardControls(s){
 const control=$('yards');
 if(!control)return;
 const two=s.yards===2;
 control.innerHTML='<small>مزارعي · نفس المحفظة</small><div class="buttons">'+
  button('switch_yard','المزرعة الأولى',{yard:1},s.yard===2)+
  (two?button('switch_yard','المزرعة الثانية',{yard:2},s.yard!==2):
  button('buy_yard','شراء مزرعة ثانية · '+num(s.yardPrice||50000)+' عملة',{},true))+'</div>';
 for(const b of control.querySelectorAll?.('[data-yard]')||[]){
   b.setAttribute('aria-pressed',String(Number(b.dataset.yard)===(s.yard||1)));
 }
}
function render(){
 if(!state)return;
 const usageBadge=$('gamePlayerCount'),usageCount=state.playerCount;
 if(usageBadge&&Number.isInteger(usageCount)&&usageCount>=0){
   usageBadge.hidden=false;
   usageBadge.textContent='عدد اللاعبين: '+usageCount.toLocaleString('ar-SA');
 }
 if($('shareFarm'))$('shareFarm').hidden=!state.shareUrl;
 if($('guestFarmNotice')){const note=$('guestFarmNotice');note.hidden=!state.guest;if(state.privateSolo)note.textContent='مزرعة فردية خاصة بحسابك. البيع والشراء من السوق المباشر، من دون تداول مع اللاعبين.';}
 yardControls(state);journey(state);
 $('app').hidden=false;$('who').textContent=state.me.name;$('serial').textContent=codeFmt(state.me.serial);$('money').textContent=num(state.coins)+' عملة';
 $('day').textContent=state.phase==='night'?'☾ ليل':state.phase==='dusk'?'🌇 غروب':'☀ نهار';
 $('danger').hidden=!state.nightAlert;
 if($('herdSummary'))$('herdSummary').textContent=penSummary(state);
 if($('doorControl'))$('doorControl').textContent=state.door?'فتح باب الحظيرة':'إغلاق باب الحظيرة';

 $('worldPanel').hidden=active!=='world';$('panel').hidden=active==='world';
 for(const tab of document.querySelectorAll('#tabs [data-tab]')){
   tab.hidden=!!state.privateSolo&&['neighbors','estates'].includes(tab.dataset.tab);
   tab.setAttribute('aria-selected',String(tab.dataset.tab===active));
 }
 if(active==='world'){renderWorld();showSceneFocus();}
 else $('panel').innerHTML=({animals:renderAnimals,build:renderBuild,market:renderMarket,estates:renderEstates,wallet:renderWallet,neighbors:renderNeighbors}[active]||renderAnimals)();
 refreshTimers();
 window.FarmTutorial?.onState(state);
}
let lastWorldRefresh=0;
function refreshTimers(){
 const t=now();
 if(state&&Number.isFinite(state.worldEnds)){
  const left=Math.max(0,state.worldEnds-t),night=state.phase==='night';
  const hours=Math.floor(left/3600),mins=Math.floor(left%3600/60);
  const time=hours?num(hours)+' س '+num(mins)+' د':mins?num(mins)+' د '+num(left%60)+' ث':num(left)+' ث';
  const tag=$('nightLeft');
  const value=left?(night?'النهار بعد ':'الليل بعد ')+time:'يتغيّر الوقت الآن…';
  if(tag&&tag.textContent!==value)tag.textContent=value;
  if(!left&&!document.hidden&&!busy&&t-lastWorldRefresh>=4){
   lastWorldRefresh=t;void call('state',{},true);
  }
 }

 for(const p of document.querySelectorAll('[data-end]')){
  const l=Math.max(0,Number(p.dataset.end)-t);
  const value=l?num(Math.floor(l/60))+':'+codeFmt(String(l%60).padStart(2,'0')):'جاهز';
  if(p.textContent!==value)p.textContent=value;
 }
}
setInterval(refreshTimers,500);
function drawFrame(t){
 if(t-lastDraw>53&&state&&!document.hidden){
  lastDraw=t;
  if(active==='world'&&sceneSnapshot){
   sceneSnapshot.visualNow=now();
   sceneSnapshot.inspectBarn=zoomed&&(sceneFocus?.key==='barn'||sceneFocus?.inside===true);
   const target=zoomed?{zoom:1.72,x:sceneFocus?.x??584,y:(sceneFocus?.y??364)-16}:1;
   window.FarmScene?.draw($('terrain'),sceneSnapshot,t/1000,target);
  }
  if(active==='world'&&audio?.state==='running'&&t-lastMachinery>8150){
   const jobs=['mill','oven','dairy'].filter(k=>state.buildings[k]&&state.jobs[k]?.end>now());
   if(jobs.length)playSound(machineSounds[jobs[machineCursor++%jobs.length]],.16);
   lastMachinery=t;
  }

  if(visiting&&$('modal').open)window.FarmScene?.draw($('visitCanvas'),{...visiting,phase:state.phase},t/1000,1);
  if(audio?.state==='running'&&(t-lastAnimal)>11000){
   const roster=state.animals.filter(a=>a.type!=='bee');
   if(roster.length&&state.phase!=='night')playSound(roster[soundPick++%roster.length].type,.37);
   lastAnimal=t;
  }
 }
 animFrame=requestAnimationFrame(drawFrame);
}
animFrame=requestAnimationFrame(drawFrame);
const modal=$('modal');
function closeModal(){visiting=null;if(modal.close&&modal.open)modal.close();else modal.removeAttribute('open');}
$('closeModal').onclick=closeModal;
modal.addEventListener('cancel',()=>{visiting=null});
function form(title,html,handler,verb='تأكيد'){
 $('modalTitle').textContent=title;$('modalStatus').textContent='';
 $('modalContent').innerHTML=html+(handler?'<form id="modalForm"><div id="inputs"></div><button type="submit">'+esc(verb)+'</button></form>':'');
 if(!modal.open){if(modal.showModal)modal.showModal();else modal.setAttribute('open','')}
 if(handler){
  const f=$('modalForm');
  f.onsubmit=async ev=>{
   ev.preventDefault();const b=f.querySelector('button');if(b.disabled)return;b.disabled=true;
   const fields=new FormData(f);
   try{await handler(fields)}finally{b.disabled=false}
  };
 }
}
function fields(html){$('inputs').innerHTML=html}
function field(name,label,type='text',extra=''){return '<label>'+esc(label)+'<input name="'+esc(name)+'" type="'+type+'" '+extra+' required></label>'}
async function done(act,data){const a=await call(act,data);if(a)closeModal();else $('modalStatus').textContent=$('status').textContent}
function digits(s){return String(s).trim().replace(/[٠-٩۰-۹]/g,c=>'٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹'.indexOf(c)%10)}
function confirm(title,html,act,data){form(title,html,()=>done(act,data))}
function farmForm(mode,initial=''){
 const titles={money_send:'تحويل عملات',loan_prepare:'إرسال عرض دين',letter:'رسالة برقم العضوية'};
 form(titles[mode],'<p class="note">'+(mode==='letter'?'اكتب رقم العضوية اللي أعطاك إياه صاحبه.':'راجع الاسم والرقم قبل الإرسال.')+'</p>',async f=>{
  const to=digits(f.get('to'));
  if(!/^\d{4}$/.test(to)){$('modalStatus').textContent='أدخل الرقم الرباعي.';return}
  if(mode==='letter'){
   const text=String(f.get('text'));
   return confirm('إرسال رسالة','<p>إلى رقم العضوية <bdi>'+codeFmt(to)+'</bdi></p><p class="modal-msg">'+esc(text)+'</p>','message',{to,text});
  }
  const hit=await call('find',{to},true);
  if(!hit?.found){$('modalStatus').textContent=$('status').textContent;return}
  const p=hit.found,lead='<p>المزارع: <strong>'+person(p)+'</strong></p>';
  if(mode==='money_send'){
   const amount=Number(f.get('amount'));
   confirm('مراجعة التحويل',lead+'<p>المبلغ: '+money(amount)+' من محفظتك. بعد التأكيد يسجل التحويل في المحفظتين.</p>','transfer',{to,amount});
  }else if(mode==='loan_prepare'){
   const amount=Number(f.get('amount')),due=Math.floor(new Date(f.get('due')).getTime()/1000);
   if(!Number.isFinite(due)){$('modalStatus').textContent='اختر تاريخ سداد صحيح.';return}
   confirm('مراجعة عرض الدين',lead+'<p>المبلغ: '+money(amount)+' · موعد السداد '+esc(tstamp(due))+'.</p><p>لا يُصرف المبلغ إلا إذا وافق اللاعب واختار الحيوانات المرهونة. العقد بلا فوائد.</p>','loan_offer',{to,amount,due});
  }
 },'مراجعة');
 fields(field('to','رقم المزارع','text','inputmode="numeric" maxlength="4" value="'+esc(mode==='letter'?'':initial)+'"')+
    (mode==='money_send'||mode==='loan_prepare'?field('amount','المبلغ بالعملات الافتراضية','number','min="1" max="'+(mode==='loan_prepare'?1200:1500)+'"'): '')+
    (mode==='loan_prepare'?field('due','تاريخ ووقت السداد','datetime-local'): '')+
    (mode==='letter'?'<label>رسالتك<textarea name="text" maxlength="240" rows="3" required></textarea></label>':''));
}
async function visit(key){
 const r=await call('visit',{key},true);if(!r?.visit)return;
 visiting=r.visit;
 form('مزرعة '+r.visit.name,'<p>'+person(r.visit)+' · زيارة فقط</p><canvas id="visitCanvas" width="720" height="420" aria-label="مزرعة الجار"></canvas><p class="note">المشاهدة فقط؛ ما تقدر تحصد أو تغيّر شيء، ورقم صاحب المزرعة ما يظهر هنا.</p>');
}
function marketForm(a,d){
 const k=d.item;
 if(!products[k])return;
 const [label,buy,sell]=products[k];
 const mode=a==='buy'?'شراء من سوق القرية':a==='sell'?'بيع لسوق القرية':a==='list'?'عرض في سوق اللاعبين':'المساهمة بمشروع القرية';
 form(mode,'<p>'+esc(label)+' · '+(a==='buy'?money(buy)+' للوحدة':a==='sell'?money(sell)+' للوحدة':a==='list'?'السعر للدفعة كلها.':'تحصل على مكافأة حسب ما تساهم به.')+'</p>',f=>{
  const qty=Number(f.get('qty')),amount=Number(f.get('amount'));
  const keys={item:k,qty,...(a==='list'?{amount}:{})};
  if(a==='contribute')return done(a,keys);
  const cost=(a==='buy'?buy:a==='sell'?sell:0)*qty||amount;
  confirm(mode,'<p>'+num(qty)+' '+esc(label)+' · الإجمالي '+money(cost)+'.</p>',a,keys);
 },'مراجعة');
 fields(field('qty','الكمية','number','min="1" max="30" value="1"')+(a==='list'?field('amount','سعر الدفعة بالعملات الافتراضية','number','min="1" max="5000"'): ''));
}
function debtForm(a,d){
 const loan=Number(d.loan),l=state.debts.find(p=>p.id===loan);
 if(!l)return;
 const lead='<p>'+person(l.other)+' · المتبقي '+money(l.left)+' · السداد '+esc(tstamp(l.due))+'</p>';
 if(a==='loan_accept'){
  const choices=state.animals.filter(p=>!state.locked.includes(p.id)).map((p,i)=>'<label class="check"><input type="checkbox" name="asset" value="'+esc(p.id)+'"> '+num(i+1)+'. '+esc(animal(p.type))+' · قيمة الضمان '+money(assets[p.type][2])+'</label>').join('');
  form('راجع شروط الدين',lead+'<p>اختر من حيوان واحد إلى ثلاثة بقيمة لا تقل عن المبلغ. إذا تأخرت، يقدر صاحب الدين يخصم من الفائض المتاح أو يأخذ الحيوانات اللي رهنْتها فقط ويرجع لك فرق قيمتها. لا فوائد.</p>',f=>done(a,{loan,assets:f.getAll('asset')}),'أوافق على العقد');
  fields(choices||'<p>لا توجد حيوانات متاحة للرهن.</p>');
 }else if(a==='loan_pay'){
  form('سداد الدين',lead,f=>done(a,{loan,amount:Number(f.get('amount'))}),'سدّد');
  fields(field('amount','المبلغ','number','min="1" max="'+l.left+'" value="'+l.left+'"'));
 }else if(a==='loan_extend'){
  form('اقتراح موعد جديد',lead+'<p>لا يتغير الموعد إلا بعد موافقة المزارع الآخر.</p>',f=>{
   const due=Math.floor(new Date(f.get('due')).getTime()/1000);
   if(!Number.isFinite(due)){$('modalStatus').textContent='اختر تاريخًا صحيحًا.';return}
   return done(a,{loan,due});
  },'أرسل التمديد');fields(field('due','الموعد الجديد','datetime-local'));
 }else{
  const word={loan_auto:'خصم آلي من الرصيد المتاح عند توفره بعد الاستحقاق.',loan_collect:'خصم المتاح الآن، بدون رصيد سالب.',loan_asset:'استلام الحيوانات المرهونة فقط وإرجاع فرق القيمة للمالك.',loan_extend_ok:'اعتماد الموعد الجديد: '+tstamp(l.extend),loan_decline:'إغلاق هذا العرض دون صرف عملات.'}[a];
  confirm('تأكيد إجراء المحفظة',lead+'<p>'+esc(word)+'</p>',a,{loan});
 }
}
async function estateUI(act,d){
 const listing=d.listing,contract=d.contract;
 if(act==='estate_view'){
  const response=await call(act,{listing}),v=response?.estateView;
  if(!v)return;
  visiting=v;
  const goods=Object.entries(v.stock).map(([k,n])=>esc(product(k))+' '+num(n)).join('، ');
  form('مزرعة '+v.name,'<p>السعر المعروض: '+money(v.price)+' · مزرعة '+num(v.yard)+'</p><canvas id="visitCanvas" width="720" height="420" aria-label="معاينة المزرعة المعروضة"></canvas><p>المخزون: '+(goods||'فارغ')+'</p>'+
    '<p>البناء '+num(v.qualification.build)+'٪ · الإنتاج '+num(v.qualification.produce)+'٪</p>'+
    (v.mine?'':'<div class="buttons">'+button('estate_message','تفاوض',{listing},true)+button('estate_bid','اقترح سعرًا',{listing,price:v.price})+'</div>'));
  return;
 }
 visiting=null;
 if(act==='estate_message'||act==='estate_reply'){
  form('رسالة تفاوض','<p>تُحسب من رصيد الرسائل اليومي. المتبقي: '+num(state.mailLeft)+' من ١٠.</p>',f=>
   done(act,{...(listing?{listing}:{mail:Number(d.mail)}),text:String(f.get('text'))}),'أرسل');
  fields('<label>الرسالة<textarea name="text" maxlength="240" rows="3" required></textarea></label>');
 }else if(act==='estate_list'||act==='estate_bid'){
  const listingMode=act==='estate_list';
  form(listingMode?'عرض المزرعة المختارة':'اقتراح سعر الشراء',listingMode?
    '<p>العمل في المزرعة المعروضة يتوقف من لحظة عرضها. المشتري يستلم الأرض والمباني والحيوانات والمخزون، دون حسابك أو محفظتك.</p>':
    '<p>ما يخصم شيء عند اقتراح السعر. تنتظر البائع يقبل، وبعدها تؤكد الشراء من العقود.</p>',
    f=>done(act,{...(listingMode?{}:{listing}),amount:Number(f.get('amount'))}),'اعتمد السعر');
  fields(field('amount','السعر بالعملات الافتراضية','number','min="1" max="99999999" value="'+Number(d.price||50000)+'"'));
 }else if(act==='estate_confirm'){
  form('تأكيد عقد الشراء','<p>سيُخصم '+money(Number(d.price))+' من محفظتك وتنتقل المزرعة للموضع الثاني. لا يشمل العقد هوية البائع أو محفظته.</p>',async()=>{
   const got=await call(act,{contract});
   if(!got){$('modalStatus').textContent=$('status').textContent;return}
   closeModal();await call('state',{yard:2});
  },'أكّد الدفع والنقل');
 }else{
  const wording={estate_accept:'قبول السعر المقترح، ثم ننتظر تأكيد المشتري قبل نقل أي شيء.',
   estate_cancel:'إلغاء العرض والعقود المعلّقة وإعادة فتح المزرعة للعمل.',estate_decline:'إلغاء العقد دون خصم أو نقل.'};
  confirm('تأكيد الإجراء','<p>'+esc(wording[act]||'')+'</p>',act,listing?{listing}:{contract});
 }
}
function shareFarm(){
 const link=state?.shareUrl;
 if(typeof link!=='string'||!/^https:\/\/t\.me\/[A-Za-z0-9_]+(?:\?start=lounge_f_|\/[A-Za-z0-9_]+\?startapp=f_)[0-9]+_[a-f0-9]{32}$/.test(link))return;
 const share='https://t.me/share/url?url='+encodeURIComponent(link)+'&text='+encodeURIComponent('🌾 العب مزرعتي: افتح مزرعتك بحسابك داخل القروب.');
 form('مشاركة مزرعتي','<p>أرسل الرابط لزميلك. يفتح مزرعته بحسابه، وما يعطيه صلاحية على مزرعتك أو يضيفه للقروب. الضيف يزرع ويزور المزارع للمشاهدة ويتاجر مع السوق المباشر.</p><label>رابط اللعبة<input id="farmInviteUrl" readonly dir="ltr" value="'+esc(link)+'"></label><p><a href="'+esc(share)+'" target="_blank" rel="noopener noreferrer">شارك في تيليجرام</a></p>',async()=>{
   const input=$('farmInviteUrl');
   try{
     await navigator.clipboard.writeText(link);
     $('modalStatus').textContent='تم نسخ الرابط.';
   }catch{
     input.focus();input.select();input.setSelectionRange?.(0,link.length);
     $('modalStatus').textContent='اضغط مطولًا على الرابط المحدد وانسخه.';
   }
 },'نسخ الرابط');
}
if($('shareFarm'))$('shareFarm').onclick=shareFarm;

document.addEventListener('click',async ev=>{
 const b=ev.target.closest('[data-act]');if(!b||!state)return;
 unlock();
 const d=b.dataset,a=d.act;
 if(['money_send','loan_prepare','letter'].includes(a)){visiting=null;farmForm(a,d.to||'');return}
 if(a==='leaderboard'){await showLeaderboard();return}
 if(a==='visit'){await visit(d.key);return}
 if(a.startsWith('estate_')){await estateUI(a,d);return}
 if(a==='switch_yard'){
  const yard=Number(d.yard);
  if(yard===state.yard)return;
  parkFarm();
  await call('state',{yard});
  return;
 }
 if(a==='buy_yard'){
  const cost=state.yardPrice||50000;
  form('شراء المزرعة الثانية','<p>تُخصم '+money(cost)+' من محفظتك المشتركة مرة واحدة. المزرعة الثانية لها أرض وحيوانات ومخزون ووقت عمل مستقل، وتبقى باسمك ورقمك.</p>',async()=>{
    const purchased=await call('buy_yard');
    if(!purchased){$('modalStatus').textContent=$('status').textContent;return}
    closeModal();
    parkFarm();
    await call('state',{yard:2});
  },'أكيد، اشتر المزرعة');
  return;
 }

 if(['buy','sell','list','contribute'].includes(a)){marketForm(a,d);return}
 if(a.startsWith('loan_')){debtForm(a,d);return}
 const params={...d};delete params.act;
 if(a==='door')params.closed=!state.door;
 if('offer' in params)params.offer=Number(params.offer);
 if('mail' in params)params.mail=Number(params.mail);
 if('slot' in params)params.slot=Number(params.slot);
 if(a==='buy_animal'||a==='build'||a==='buy_offer'||a==='sell_animal'||a==='block'){
  const terms=a==='buy_animal'?esc(assets[d.species]?.[0])+' · '+money(assets[d.species]?.[1]):a==='build'?esc(buildings[d.building]?.[0])+' · '+money(state.prices[d.building]):a==='buy_offer'?money(state.listing.find(o=>o.id===params.offer)?.total):a==='sell_animal'?'بيع الحيوان نهائيًا من المزرعة.':'تغيير حظر التواصل مع صاحب هذه المزرعة.';
  confirm('مراجعة العملية','<p>'+terms+'</p>',a,params);return
 }
 const result=await call(a,params);
 if(result&&(a==='collect'||a==='feed')){
  const pet=state.animals.find(p=>p.id===d.id);
  if(pet&&pet.type!=='bee')playSound(pet.type,.42);
 }
});
function parkFarm(){
 if(!state||!group||!tg?.initData)return;
 fetch('/api/lounge',{method:'POST',credentials:'omit',cache:'no-store',keepalive:true,
  headers:{'Content-Type':'application/json','X-Telegram-Init-Data':tg.initData},
  body:JSON.stringify({group,action:'farm_away',tab:tabId,visible:false,yard:state.yard??1,yardEpoch:state.yardEpoch??0})}).catch(()=>{});
}
window.addEventListener('pagehide',parkFarm);
document.addEventListener('visibilitychange',()=>{
 if(document.hidden){stopAudio();parkFarm()}
 else {if(sound&&audio)unlock();void call('state',{},true)}
});
if(!tg?.initData||!group)say('افتح مزرعتي من زر الألعاب في تيليجرام.',true);
else{
 call('state');
 setInterval(()=>{if(!document.hidden&&!busy&&(!modal.open||visiting))void call('state',{},true)},10000);
}

// A background read is safe to leave; don't interrupt a queued or running write.
window.AppsNavigation?.beforeLeave(()=>{
 const saving=[...foreground.keys()].some(k=>!readonly.has(JSON.parse(k)[0]));
 if(saving){say('لحظة، ننتظر حفظ تغييرات المزرعة قبل الرجوع.',true);return false}
 // Existing pagehide handling parks the farm independently of this explicit return.
 return true;
});
