'use strict';
(()=>{
 const $=id=>document.getElementById(id), tg=window.Telegram?.WebApp;
 if(tg?.initData){tg.ready?.();tg.expand?.()}
 const categories={nature:'طبيعة ومناظر',wedding:'زواج',baby:'مواليد',events:'دعوات ومناسبات',greetings:'تهاني وإهداءات',other:'أخرى'};
 const statuses={pending:'قيد المراجعة',approved:'منشور',rejected:'لم يُعتمد',withdrawn:'مسحوب'};
 const MIME=new Set(['image/jpeg','image/png','image/webp','application/pdf']);
 const MAX_BYTES=5*1024*1024;
 let mode='gallery',seq=0,pending=false;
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
  if(item.allowReuse===true&&item.status==='approved')caption.append(el('span','متاح للاستخدام','designer-allow'));
  card.append(caption);
  if(['pending','approved'].includes(item.status))card.append(button('عرض',()=>openItem(item.id,tab)));
  return card;
 }
 async function openItem(id,from){
  const marker=++seq,dialog=$('designer-dialog');
  try{
   const {item,imageBase64}=await request('open',{id});
   if(marker!==seq)return;
   const pic=$('designer-detail-image');pic.src=safeAsset(imageBase64);pic.alt=item.title;pic.hidden=false;
   $('designer-detail-title').textContent=item.title;
   $('designer-detail-meta').textContent=[categories[item.category],item.displayLabel,statuses[item.status]].filter(Boolean).join(' · ');
   const actions=$('designer-detail-actions');actions.replaceChildren();
   if(from==='gallery'&&item.allowReuse===true){
    actions.append(button('استخدمه كخلفية',async e=>{
      const clicked=e.currentTarget;clicked.disabled=true;
      try{
       const out=await request('open',{id,purpose:'reuse'});
       if(!await window.CardStudio?.usePublishedDesign(safeAsset(out.imageBase64)))throw Error('تعذّر تحميل التصميم في المحرر.');
       dialog.close();
      }catch(err){$('designer-detail-meta').textContent=err.message}finally{clicked.disabled=false}
    },'primary'));
   }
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
  }catch(e){if(marker===seq)status(e.message)}
 }
 async function choose(next='gallery'){
  if(!tg?.initData){
   $('designer-auth').hidden=false;$('designer-tools').hidden=true;status('');return;
  }
  $('designer-auth').hidden=true;$('designer-tools').hidden=false;
  mode=next;const n=++seq;
  document.querySelectorAll('[data-designer-view]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.designerView===next)));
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
   appendMore(next,n,data.nextOffset);

  }catch(e){if(n===seq){listEmpty(e.message);status('')}}
 }
 function appendMore(tab,marker,offset){
  if(!Number.isInteger(offset)||offset<1)return;
  const more=button('عرض المزيد',async()=>{
    more.disabled=true;
    try{
      const page=await request('list',{scope:tab,offset});if(marker!==seq)return;
      more.replaceWith(...page.items.map(item=>makeCard(item,tab)));
      appendMore(tab,marker,page.nextOffset);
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
  const file=$('designer-file').files[0],mime=file?mimeOf(file):'';
  if(!file||!MIME.has(mime)||file.size<=0||file.size>MAX_BYTES){status('اختر JPG أو PNG أو WebP أو PDF، بحجم لا يتجاوز ٥ ميغابايت.');return}
  if(!$('designer-consent').checked){status('يلزم تأكيد حق العرض والموافقة على النشر بعد المراجعة.');return}
  pending=true;$('designer-send').disabled=true;status('جارٍ إرسال التصميم للمراجعة…');
  try{
   const imageBase64=await fileB64(file);
   await request('submit',{title:$('designer-title').value,category:$('designer-category').value,displayLabel:$('designer-label').value,
     allowReuse:$('designer-reuse').checked,consent:true,mime,imageBase64});
   $('designer-submit').reset();await choose('mine');status('أُرسل التصميم للمراجعة. ما يظهر للأعضاء إلا بعد اعتماده.');
  }catch(err){status(err.message)}finally{pending=false;$('designer-send').disabled=false}
 };
 for(const [value,label] of Object.entries(categories)){const o=el('option',label);o.value=value;$('designer-category').append(o)}
 document.querySelectorAll('[data-designer-view]').forEach(b=>b.onclick=()=>choose(b.dataset.designerView));
 $('designer-close').onclick=()=>$('designer-dialog').close();
 $('designer-dialog').addEventListener('close',()=>{$('designer-detail-image').removeAttribute('src');$('designer-detail-image').hidden=true});
 window.CardGallery={open:()=>choose(mode)};
})();
