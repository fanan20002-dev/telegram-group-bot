'use strict';
(()=>{
 const $=id=>document.getElementById(id), tg=window.Telegram?.WebApp;
 if(tg?.initData){tg.ready?.();tg.expand?.()}
 const categories={nature:'طبيعة ومناظر',wedding:'زواج',baby:'مواليد',events:'دعوات ومناسبات',greetings:'تهاني وإهداءات',other:'أخرى'};
 const statuses={pending:'قيد المراجعة',approved:'منشور',rejected:'لم يُعتمد',withdrawn:'مسحوب'};
 const MIME=new Set(['image/jpeg','image/png','image/webp','application/pdf']);
 const MAX_BYTES=5*1024*1024;
 let mode='gallery',seq=0,detailSeq=0,pending=false,source='upload',snapshot=null,snapshotUrl='',snapshotSeq=0;
 const el=(tag,v,c)=>{const n=document.createElement(tag);if(v!==undefined)n.textContent=v;if(c)n.className=c;return n};
 function button(label,action,type='secondary'){const b=el('button',label,type);b.type='button';b.onclick=action;return b}
 function status(msg){$('designer-status').textContent=msg}
 function listEmpty(t){$('designer-list').replaceChildren(el('p',t,'hint'))}
 async function request(action,payload={}){
  if(!tg?.initData)throw Error('افتح معرض المصممين من «بطاقتك» في تيليجرام.');
  const r=await fetch('/api/card-gallery',{method:'POST',credentials:'omit',cache:'no-store',
   headers:{'Content-Type':'application/json','X-Telegram-Init-Data':tg.initData},body:JSON.stringify({action,...payload})});
  let data;
  try{data=await r.json()}catch{throw Error('تعذّر الاتصال بالمعرض الآن. جرّب مرة أخرى.')}
  if(!r.ok)throw Error(data.error||'تعذّر تنفيذ الطلب.');
  return data;
 }
 function safeAsset(base64){
  if(typeof base64!=='string'||base64.length>1600000||!(/^[A-Za-z0-9+/]+={0,2}$/).test(base64))
   throw Error('تعذّر فتح الصورة.');
  return 'data:image/webp;base64,'+base64;
 }
 function makeCard(item,tab){
  const card=el('article',undefined,'designer-card'), caption=el('div');
  caption.append(el('strong',item.title),el('small',[categories[item.category],item.displayLabel].filter(Boolean).join(' · ')));
  if(tab!=='gallery')caption.append(el('small',statuses[item.status]||''));

  card.append(caption);
  if(['pending','approved'].includes(item.status)){
   const pic=el('img',undefined,'designer-tile');pic.alt='';pic.hidden=true;
   pic.dataset.item=item.id;card.prepend(pic);
  }
  if(['pending','approved'].includes(item.status))card.append(button('عرض',()=>openItem(item.id,tab)));
  return card;
 }
 async function openItem(id,from){
  const marker=++detailSeq,view=seq,dialog=$('designer-dialog');
  try{
   const {item,imageBase64}=await request('open',{id});
   if(marker!==detailSeq||view!==seq)return;
   const pic=$('designer-detail-image');pic.src=safeAsset(imageBase64);pic.alt=item.title;pic.hidden=false;
   $('designer-detail-title').textContent=item.title;
   $('designer-detail-meta').textContent=[categories[item.category],item.displayLabel,statuses[item.status]].filter(Boolean).join(' · ');
   const actions=$('designer-detail-actions');actions.replaceChildren();
   function confirm(label,action,question){
    return button(label,e=>{
     const b=e.currentTarget;
     b.replaceWith(button(question,async e2=>{
      const t=e2.currentTarget;t.disabled=true;
      try{await request(action,{id});dialog.close();await choose(from);status(action==='approve'?'اعتمدت التصميم، وصار ظاهرًا للأعضاء.':action==='reject'?'لم يُعتمد التصميم.':'سُحب التصميم من المعرض.')}
      catch(err){$('designer-detail-meta').textContent=err.message;t.disabled=false}
     },action==='approve'?'primary':'secondary'));
    },action==='approve'?'primary':'secondary')
   }
   if(from==='review'){
    actions.append(confirm('اعتماد للنشر','approve','تأكيد النشر'),confirm('رفض','reject','تأكيد الرفض'));
   }else if(from==='mine'&&['pending','approved'].includes(item.status)){
    actions.append(confirm('سحب التصميم','withdraw','تأكيد السحب'));
   }
   if(!dialog.open)dialog.showModal();
  }catch(e){if(marker===detailSeq&&view===seq)status(e.message)}
 }
 async function choose(next='gallery'){
  if(!tg?.initData){
   $('designer-auth').hidden=false;$('designer-tools').hidden=true;status('');return;
  }
  $('designer-auth').hidden=true;$('designer-tools').hidden=false;
  mode=next;const n=++seq;
  document.querySelectorAll('[data-designer-view]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.designerView===next)));
  $('designer-list').classList.toggle('designer-grid',next==='gallery');
  $('designer-submit').hidden=next!=='submit';$('designer-list').hidden=next==='submit';
  if(next==='submit'){status('');return;}
  listEmpty('جارٍ تحميل التصاميم…');status('');
  try{
   const data=await request('list',{scope:next});
   if(n!==seq)return;
   $('designer-review').hidden=data.canReview!==true;
   const items=Array.isArray(data.items)?data.items:[];
   if(!items.length){listEmpty(next==='gallery'?'لا توجد تصاميم معتمدة في المعرض الآن.':next==='review'?'لا توجد تصاميم بانتظار المراجعة.':'لم ترفع أي تصميم بعد.');return;}
   $('designer-list').replaceChildren(...items.map(item=>makeCard(item,next)));
   loadThumbs(n);appendMore(next,n,data.nextOffset);

  }catch(e){if(n===seq){listEmpty(e.message);status('')}}
 }
 function loadThumbs(marker){
  const tiles=Array.from($('designer-list').querySelectorAll('img[data-item]')).filter(pic=>!pic.dataset.queued);
  tiles.forEach(pic=>pic.dataset.queued='1');
  async function worker(){
   while(marker===seq&&tiles.length){
    const pic=tiles.shift();
    try{
     const out=await request('open',{id:pic.dataset.item,purpose:'thumbnail'});
     if(marker!==seq)return;
     pic.src=safeAsset(out.imageBase64);pic.hidden=false;
    }catch{}
   }
  }
  void worker();void worker();
 }
 function setSource(next){
  const marker=++snapshotSeq;
  source=next;snapshot=null;
  if(snapshotUrl){URL.revokeObjectURL(snapshotUrl);snapshotUrl=''}
  const preview=$('designer-snapshot');preview.hidden=true;preview.removeAttribute('src');
  $('designer-file').parentElement.hidden=next==='current';
  $('designer-current').setAttribute('aria-pressed',String(next==='current'));
  $('designer-upload').setAttribute('aria-pressed',String(next==='upload'));
  $('designer-consent').checked=false;
  $('designer-source').textContent=next==='current'?'جارٍ تجهيز صورة من التصميم الحالي…':'اختر صورة أو ملفًا من جهازك، بحجم لا يتجاوز ٥ ميغابايت.';
  $('designer-send').disabled=pending||next==='current';
  if(next==='current')void (async()=>{
   try{
    const out=await window.CardStudio?.snapshot();
    if(marker!==snapshotSeq)return;
    if(!out?.blob)throw Error();
    snapshot=out.blob;snapshotUrl=URL.createObjectURL(snapshot);
    preview.src=snapshotUrl;preview.hidden=false;
    $('designer-title').value=out.title.slice(0,60);
    $('designer-source').textContent='هذه الصورة ستُرسل كما تظهر هنا. راجعها قبل الموافقة.';
    $('designer-send').disabled=pending;
   }catch{if(marker===snapshotSeq)$('designer-source').textContent='تعذّر تجهيز الصورة. جرّب «من تصميمك الحالي» مرة ثانية.'}
  })();
 }
 function appendMore(tab,marker,offset){
  if(!Number.isInteger(offset)||offset<1)return;
  const more=button('عرض المزيد',async()=>{
    more.disabled=true;
    try{
      const page=await request('list',{scope:tab,offset});if(marker!==seq)return;
      more.replaceWith(...page.items.map(item=>makeCard(item,tab)));
      loadThumbs(marker);appendMore(tab,marker,page.nextOffset);
    }catch(err){status(err.message);more.disabled=false}
  });
  $('designer-list').append(more);
 }
 function fileB64(file){return new Promise((resolve,reject)=>{
  const reader=new FileReader();
  reader.onerror=()=>reject(Error('تعذّرت قراءة الملف.'));
  reader.onload=()=>{const data=String(reader.result),at=data.indexOf(',');if(at<0)reject(Error('تعذّرت قراءة الملف.'));else resolve(data.slice(at+1))};
  reader.readAsDataURL(file);
 })}
 function mimeOf(file){
   if(MIME.has(file.type))return file.type;
   const ext=file.name.split('.').pop().toLowerCase();
   return {jpg:'image/jpeg',jpeg:'image/jpeg',png:'image/png',webp:'image/webp',pdf:'application/pdf'}[ext]||'';
 }
 $('designer-submit').onsubmit=async e=>{
  e.preventDefault();if(pending)return;
  const file=source==='current'?snapshot:$('designer-file').files[0],mime=file?(source==='current'?file.type:mimeOf(file)):'';
  if(!file||!MIME.has(mime)||file.size<=0||file.size>MAX_BYTES){status('اختر JPG أو PNG أو WebP أو PDF، بحجم لا يتجاوز ٥ ميغابايت.');return}
  if(!$('designer-consent').checked){status('يلزم تأكيد حق العرض والموافقة على النشر بعد المراجعة.');return}
  pending=true;$('designer-send').disabled=true;status('جارٍ إرسال التصميم للمراجعة…');
  try{
   const imageBase64=await fileB64(file);
   await request('submit',{title:$('designer-title').value,category:$('designer-category').value,displayLabel:$('designer-label').value,
     consent:true,mime,imageBase64});
   $('designer-submit').reset();setSource('upload');await choose('mine');status('أُرسل التصميم للمراجعة. ما يظهر للأعضاء إلا بعد اعتماده.');
  }catch(err){status(err.message)}finally{pending=false;$('designer-send').disabled=false}
 };
 for(const [value,label] of Object.entries(categories)){const o=el('option',label);o.value=value;$('designer-category').append(o)}
 document.querySelectorAll('[data-designer-view]').forEach(b=>b.onclick=()=>choose(b.dataset.designerView));
 $('designer-current').onclick=()=>{if(!pending)setSource('current')};
 $('designer-upload').onclick=()=>{if(!pending)setSource('upload')};
 $('designer-file').onchange=()=>$('designer-consent').checked=false;
 if(tg?.initData){
  $('submit-current-design').hidden=false;
  $('submit-current-design').onclick=()=>{
   window.CardStudio?.openGallery();void choose('submit');setSource('current');
   $('view-gallery').scrollIntoView({block:'start'});
  };
 }
 setSource('upload');
 $('designer-close').onclick=()=>$('designer-dialog').close();
 $('designer-dialog').addEventListener('close',()=>{detailSeq++;$('designer-detail-image').removeAttribute('src');$('designer-detail-image').hidden=true});
 window.CardGallery={open:()=>choose(mode)};
 if(tg?.initData&&new URLSearchParams(location.search).get('view')==='review'){
   mode='review';window.CardStudio?.openGallery();
 }
})();
