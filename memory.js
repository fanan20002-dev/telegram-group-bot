'use strict';
const $=id=>document.getElementById(id), tg=window.Telegram?.WebApp, params=new URLSearchParams(location.search);
tg?.ready();tg?.expand();
window.AppsNavigation?.beforeLeave(()=>{if(!$('detail').open)return true;$('detail').close();return false;});
try{tg?.setHeaderColor('#0d342e');tg?.setBackgroundColor('#f2f6f1')}catch{}
const number=new Intl.NumberFormat('ar-SA'), date=new Intl.DateTimeFormat('ar-SA-u-ca-gregory',{dateStyle:'medium'});
const kinds={text:'رسالة',photo:'صورة',document:'ملف'}, icons={text:'📌',photo:'🖼️',document:'📄'};
let category='', pending=false, group='', page=0, admin=false, categories=[], refresh=0, detailVersion=0, searchTimer;
function el(tag,text,cls){const node=document.createElement(tag);if(text!==undefined)node.textContent=text;if(cls)node.className=cls;return node}
function button(text, fn, cls){const b=el('button',text,cls);b.type='button';b.onclick=fn;return b}
function status(t){$('status').textContent=t}
async function api(action,payload={}){
 const r=await fetch('/api/memory/'+action,{method:'POST',headers:{'Content-Type':'application/json','X-Telegram-Init-Data':tg?.initData||''},body:JSON.stringify(payload)});
 const data=await r.json();if(!r.ok)throw Error(data.error||'تعذّر فتح المكتبة.');return data;
}
function tabs(){
 $('categories').replaceChildren(...['',...categories].map(c=>{const b=button(c||'الكل',()=>{category=c;load()});b.setAttribute('aria-pressed',String(c===category));return b}));
}
function card(item){
 const b=button(undefined,()=>openItem(item.id),'card'), body=el('span');
 body.append(el('strong',item.title),el('small',item.category+' · '+kinds[item.kind]+' · '+date.format(item.created*1000)));
 if(item.tags)body.append(el('span',item.tags,'tags'));
 b.append(el('span',item.pinned?'📍':icons[item.kind],'icon'),body,el('span','‹','arrow'));
 return b;
}
async function load(append=false){
 if(!group)return;
 const seq=++refresh, next=append?page+1:0;
 if(!append){$('list').replaceChildren();$('more').hidden=true;$('count').textContent='';status('جارٍ فتح المكتبة…')}
 $('more').disabled=true;
 try{
  const data=await api('list',{group,category,pending,query:$('search').value,page:next});
  if(seq!==refresh)return;
  admin=data.admin;categories=data.categories;page=next;
  $('subtitle').textContent='مكتبة '+data.name;
  $('tools').hidden=false;
  $('pending').hidden=!admin;
  $('pending').textContent=pending?'العودة للمكتبة':'للمراجعة · '+number.format(data.pending);
  $('count').textContent=number.format(data.total)+(pending?' بانتظار الاعتماد':' عنصر');
  tabs();$('list').append(...data.items.map(card));$('more').hidden=data.total<=(next+1)*20;
  status(data.total?'':pending?'ما فيه اقتراحات للمراجعة.':$('search').value?'ما لقينا نتيجة للبحث.':'ما فيه محتوى هنا للحين. ردّ داخل القروب واكتب «احفظ» لإضافة أول عنصر.');
 }catch(e){
  if(seq===refresh){$('list').replaceChildren();$('tools').hidden=true;status(e.message)}
 }finally{if(seq===refresh)$('more').disabled=false}
}
async function openItem(id){
 const seq=++detailVersion, scopedGroup=group;
 try{
  const {item}=await api('open',{group:scopedGroup,id});
  if(seq!==detailVersion||group!==scopedGroup)return;
  const header=el('div',undefined,'modal-head'), body=$('entry'), note=el('p');
  note.setAttribute('role','status');
  header.append(el('h2',item.title),button('إغلاق',()=>$('detail').close()));
  body.replaceChildren(header,el('p',item.category+(item.tags?' · '+item.tags:''),'tags'));
  if(item.filename)body.append(el('strong',item.filename));
  if(item.body)body.append(el('pre',item.body));
  const actions=el('div',undefined,'actions');
  async function run(action, payload={}, changed=true){
   if(group!==scopedGroup) return;
   const buttons=[...body.querySelectorAll('button')];buttons.forEach(x=>x.disabled=true);
   note.textContent='جارٍ التنفيذ…';
   try{
    await api(action,{group:scopedGroup,id,...payload});
    if(changed){$('detail').close();await load()}
    else note.textContent='وصل الملف في محادثتك الخاصة مع البوت.';
   }catch(e){note.textContent=e.message}finally{buttons.forEach(x=>x.disabled=false)}
  }
  if(item.kind!=='text')actions.append(button('أرسل إلى محادثتي',()=>run('file',{},false),'primary'));
  if(item.original){const a=el('a','الرسالة الأصلية ↗');a.href=item.original;a.target='_blank';a.rel='noopener noreferrer';actions.append(a)}
  body.append(actions);
  if(admin){
   const editor=el('section'), form=el('div',undefined,'actions');
   function field(label,node){const l=el('label',label);l.htmlFor=node.id;editor.append(l,node)}
   const title=el('input');title.id='entryTitle';title.maxLength=90;title.value=item.title;
   const cat=el('select');cat.id='entryCategory';
   for(const val of categories){const o=el('option',val);o.value=val;cat.append(o)}cat.value=item.category;
   const tags=el('input');tags.id='entryTags';tags.maxLength=130;tags.value=item.tags;
   field('العنوان',title);field('القسم',cat);field('الوسوم',tags);
   const live=item.state==='live';
   form.append(button(live?'حفظ التعديلات':'اعتماد في المكتبة',()=>run(live?'edit':'approve',{title:title.value,category:cat.value,tags:tags.value}),'primary'));
   if(live)form.append(button(item.pinned?'إلغاء التثبيت':'تثبيت',()=>run('pin')));
   const del=button(live?'حذف من المكتبة':'رفض الاقتراح',()=>{del.replaceWith(button('تأكيد الحذف',()=>run('delete'),'danger'))},'danger');
   form.append(del);editor.append(form);body.append(editor);
  }
  body.append(note);
  if(!$('detail').open)$('detail').showModal();
 }catch(e){if(seq===detailVersion)status(e.message)}
}
$('pending').onclick=()=>{pending=!pending;category='';$('search').value='';load()};
$('search').oninput=()=>{clearTimeout(searchTimer);searchTimer=setTimeout(()=>load(),220)};
$('more').onclick=()=>load(true);
$('group').onchange=()=>{
 detailVersion++;if($('detail').open)$('detail').close();
 group=$('group').value;category='';pending=false;admin=false;$('search').value='';$('tools').hidden=true;load();
};
(async()=>{
 try{
  if(!tg?.initData)throw Error('افتح ذاكرة القروب من زر البوت في تيليجرام.');
  const initial=params.get('group')||'', target=/^-[1-9]\d{0,17}$/.test(initial)?initial:'';
  const knownPromise=api('groups').catch(()=>({groups:[]}));
  if(target){group=target;await load()}
  const {groups}=await knownPromise;
  if(target&&!groups.some(g=>g.id===target)&&!$('tools').hidden)groups.unshift({id:target,name:$('subtitle').textContent.replace(/^مكتبة /,'')});
  if(!groups.length){
   $('group').replaceChildren(el('option','ما فيه قروبات مفتوحة'));
   if(!target)status('افتح مكتبة قروبك أول مرة من زر /memory داخل القروب، وبعدها تلقاها هنا.');
   return;
  }
  for(const g of groups){const o=el('option',g.name);o.value=g.id;$('group').append(o)}
  const active=groups.find(g=>g.id===target)?.id||groups[0].id;$('group').value=active;
  if(group!==active){group=active;await load()}
  const review=params.get('review');
  if(admin&&group===target&&/^[1-9]\d{0,15}$/.test(review||''))await openItem(Number(review));
 }catch(e){status(e.message)}
})();
