'use strict';
(()=> {
const E=window.StudySmart,$=id=>document.getElementById(id),tg=window.Telegram?.WebApp;
try{tg?.ready();tg?.expand();tg?.setHeaderColor?.('#163b35');tg?.setBackgroundColor?.('#eaf2ed')}catch{}
function localAccount(){
 // Only partitions this device's local storage; it is not server authentication.
 let uid=tg?.initDataUnsafe?.user?.id;
 if(!uid){try{const data=new URLSearchParams(location.hash.slice(1)).get('tgWebAppData');uid=JSON.parse(new URLSearchParams(data||'').get('user')||'null')?.id}catch{}}
 return /^\d{1,16}$/.test(String(uid||''))?String(uid):'browser';
}
const key='durr-study-v1:'+localAccount(),n=v=>Number(v).toLocaleString('ar-SA'),fmt=t=>new Intl.DateTimeFormat('ar-SA-u-ca-gregory',{dateStyle:'medium',timeStyle:'short'}).format(new Date(t));
let state=E.empty(),storageOk=true,session=null,active='home',drafts=[],draftDeck='',editing=null,deckMode=null,noticeTimer;
function notice(message){$('notice').textContent=message;$('notice').hidden=false;clearTimeout(noticeTimer);noticeTimer=setTimeout(()=>$('notice').hidden=true,8500)}
try{let raw=localStorage.getItem(key);if(raw)state=E.cleanState(JSON.parse(raw));else localStorage.setItem(key,JSON.stringify(state))}catch{storageOk=false;notice('تعذّر قراءة أو حفظ البيانات المحلية. لن نستبدل البيانات القديمة؛ استخدم النسخة الاحتياطية أو أعد فتح التطبيق.')}
function save(next,quiet=false){
 if(!storageOk){notice('الحفظ المحلي غير متاح. لم تُحذف أو تُستبدل بياناتك.');return false}
 try{next=E.cleanState(next);localStorage.setItem(key,JSON.stringify(next));state=next;if(!quiet)notice('✓ تم الحفظ على جهازك.');return true}catch(e){notice('تعذّر الحفظ: '+(e?.message||'تحقق من سعة التخزين.'));return false}
}
function el(tag,txt,cls){const o=document.createElement(tag);if(txt!=null)o.textContent=txt;if(cls)o.className=cls;return o}
function btn(txt,fn,cls='secondary'){let b=el('button',txt,cls);b.type='button';b.onclick=fn;return b}
const deck=()=>state.decks.find(d=>d.id===state.selected)||state.decks[0],pool=()=>state.cards.filter(c=>c.deck===deck().id);
function redraw(){
 const stats=E.stats(state.cards),s=E.stats(pool());$('total').textContent=n(stats.total);$('due').textContent=n(stats.due);$('accuracy').textContent=stats.accuracy===null?'—':n(stats.accuracy)+'٪';
 $('deck').replaceChildren(...state.decks.map(d=>{let op=el('option',d.name);op.value=d.id;return op}));$('deck').value=deck().id;
 $('deckInfo').textContent=deck().name+' • '+n(s.total)+' بطاقة • '+n(s.due)+' مستحقة اليوم';
 $('review').disabled=!s.due;$('allReview').disabled=!s.total;$('quiz').disabled=!s.total;$('deckDelete').disabled=state.decks.length<=1;
 if(active==='cards')renderCards();if(active==='progress')renderProgress();
}
function go(view){
 active=view;for(const p of document.querySelectorAll('[data-panel]'))p.hidden=p.dataset.panel!==view;
 for(const b of document.querySelectorAll('[data-view]'))b.setAttribute('aria-selected',String(b.dataset.view===view));
 redraw();window.scrollTo(0,0);
}
async function confirmed(msg){try{return await (window.AppsNavigation?.confirm(msg)??window.confirm(msg))}catch{return false}}
function dirty(){return !!($('question').value.trim()||$('answer').value.trim()||$('summary').value.trim()||drafts.length||editing||deckMode||session&&!session.done)}
window.AppsNavigation?.beforeLeave(()=>!dirty()||confirmed('توجد مسوّدة أو مراجعة مفتوحة. الخروج دون اعتمادها؟'));
for(const b of document.querySelectorAll('[data-view]'))b.onclick=async()=>{if(active==='session'&&session&&!session.done&&!await confirmed('إنهاء هذه الجولة؟ تبقى الإجابات المحفوظة.'))return;session=null;go(b.dataset.view)};
$('deck').onchange=()=>{if(save({...state,selected:$('deck').value},true)){drafts=[];renderDrafts();redraw()}};
function editDeck(mode){if(mode==='add'&&state.decks.length>=E.MAX_DECKS)return notice('وصلت إلى الحد الأقصى للمجموعات.');deckMode=mode;$('deckName').value=mode==='rename'?deck().name:'';$('deckEditor').hidden=false;$('deckName').focus()}
$('deckAdd').onclick=()=>editDeck('add');$('deckRename').onclick=()=>editDeck('rename');$('deckCancel').onclick=()=>{deckMode=null;$('deckEditor').hidden=true};
$('deckSave').onclick=()=>{const name=$('deckName').value.trim();if(!name)return notice('اكتب اسم المجموعة.');if(deckMode==='add'){let d={id:E.id(),name:name.slice(0,80)};if(!save({...state,decks:[...state.decks,d],selected:d.id}))return;drafts=[];renderDrafts()}else if(deckMode==='rename'){if(!save({...state,decks:state.decks.map(d=>d.id===deck().id?{...d,name:name.slice(0,80)}:d)}))return}else return;deckMode=null;$('deckEditor').hidden=true;redraw()};
$('deckDelete').onclick=async()=>{if(state.decks.length<=1||!await confirmed('حذف المجموعة وبطاقاتها نهائيًا من هذا الجهاز؟'))return;const d=deck().id,ds=state.decks.filter(x=>x.id!==d);if(save({...state,decks:ds,cards:state.cards.filter(c=>c.deck!==d),selected:ds[0].id})){drafts=[];renderDrafts();redraw()}};
$('addCard').onclick=()=>{try{if(state.cards.length>=E.MAX_CARDS)throw Error('الحد الأقصى ٥٠٠ بطاقة.');const c=E.newCard(deck().id,$('question').value,$('answer').value);if(save({...state,cards:[...state.cards,c]})){$('question').value='';$('answer').value='';redraw()}}catch(e){notice(e.message)}};
$('generate').onclick=()=>{drafts=E.extract($('summary').value).map(x=>({...x,selected:true}));draftDeck=deck().id;renderDrafts();notice(drafts.length?'تم استخراج '+n(drafts.length)+' مسوّدة من النص. راجعها ثم اعتمدها.':'لم أجد نصًا مناسبًا. استخدم صيغة المصطلح: التعريف أو السؤال؟ | الجواب.')};
function renderDrafts(){const box=$('drafts');box.replaceChildren();$('saveDrafts').hidden=!drafts.length;drafts.forEach((d,i)=>{const row=el('article',null,'draft');let check=el('input');check.type='checkbox';check.checked=d.selected;check.onchange=()=>d.selected=check.checked;let label=el('label');label.append(check,document.createTextNode('بطاقة '+n(i+1)));const q=el('textarea');q.rows=2;q.maxLength=400;q.value=d.q;q.dir='auto';q.oninput=()=>d.q=q.value;const a=el('textarea');a.rows=2;a.maxLength=1200;a.value=d.a;a.dir='auto';a.oninput=()=>d.a=a.value;row.append(label,el('label','السؤال'),q,el('label','الجواب'),a);box.append(row)})}
$('saveDrafts').onclick=()=>{try{if(draftDeck!==deck().id)throw Error('اختر المجموعة الأصلية أولًا.');const selected=drafts.filter(d=>d.selected);if(!selected.length)throw Error('حدّد بطاقة واحدة على الأقل.');if(state.cards.length+selected.length>E.MAX_CARDS)throw Error('الحد الأقصى ٥٠٠ بطاقة.');const existing=new Set(pool().map(c=>c.q+'\0'+c.a));const cs=[];for(const d of selected){const c=E.newCard(deck().id,d.q,d.a);const k=c.q+'\0'+c.a;if(!existing.has(k)){cs.push(c);existing.add(k)}}if(!cs.length)throw Error('هذه البطاقات موجودة مسبقًا.');if(save({...state,cards:[...state.cards,...cs]})){drafts=[];$('summary').value='';renderDrafts();redraw();notice('✓ حفظت '+n(cs.length)+' بطاقة محليًا.')}}catch(e){notice(e.message)}};
function renderCards(){const query=$('search').value.trim().toLocaleLowerCase(),box=$('cards'),cs=pool().filter(c=>(c.q+' '+c.a).toLocaleLowerCase().includes(query));box.replaceChildren();if(!cs.length){box.append(el('p','لا توجد بطاقات مطابقة.','muted'));return}for(const c of cs){const item=el('article',null,'card');item.append(el('h3',c.q),el('p',c.a),el('small','موعد المراجعة: '+(c.due<=Date.now()?'الآن':fmt(c.due))));const row=el('div',null,'row');row.append(btn('تعديل',()=>{editing=c.id;const q=el('textarea');q.value=c.q;q.maxLength=400;const a=el('textarea');a.value=c.a;a.maxLength=1200;item.replaceChildren(el('label','السؤال'),q,el('label','الجواب'),a,btn('حفظ التعديل',()=>{try{let next=E.newCard(c.deck,q.value,a.value);if(save({...state,cards:state.cards.map(x=>x.id===c.id?{...x,q:next.q,a:next.a,stage:0,due:Date.now()}:x)})){editing=null;renderCards();redraw()}}catch(e){notice(e.message)}},'primary'),btn('إلغاء',()=>{editing=null;renderCards()}))}),btn('حذف',async()=>{if(await confirmed('حذف هذه البطاقة؟')&&save({...state,cards:state.cards.filter(x=>x.id!==c.id)})){renderCards();redraw()}},'danger'));item.append(row);box.append(item)}}
$('search').oninput=renderCards;
function renderProgress(){let s=E.stats(state.cards),p=$('progress');p.replaceChildren();for(const [label,value] of [['المجموعات',state.decks.length],['البطاقات',s.total],['المتقنة',s.mastered],['المستحقّة الآن',s.due],['الإجابات الصحيحة',s.correct],['تحتاج مراجعة',s.wrong],['الجولات المكتملة',state.sessions]]){let r=el('div',null,'row');r.append(el('span',label),el('b',n(value)));p.append(r)}}
function start(cards,mode){if(!cards.length)return notice('أضف بطاقات أولًا.');session={mode,ids:E.shuffle(cards.map(c=>c.id)),i:0,correct:0,wrong:[],answered:false,done:false};go('session');renderSession()}
$('review').onclick=()=>start(pool().filter(c=>c.due<=Date.now()),'review');$('allReview').onclick=()=>start(pool(),'review');$('quiz').onclick=()=>start(pool(),'quiz');
function renderSession(){
 const s=session;if(!s)return;
 $('retryWrong').hidden=true;$('advance').hidden=true;$('grades').hidden=true;$('reveal').hidden=true;$('revealAnswer').hidden=true;$('choices').replaceChildren();$('feedback').textContent='';
 $('bar').max=Math.max(1,s.ids.length);$('bar').value=s.i;
 if(s.i>=s.ids.length){s.done=true;$('sessionTitle').textContent='اكتملت الجولة';$('position').textContent=n(s.ids.length)+' / '+n(s.ids.length);$('cardHint').textContent='نتيجتك';$('prompt').textContent=n(s.correct)+' / '+n(s.ids.length)+' • '+n(Math.round(100*s.correct/s.ids.length))+'٪';$('feedback').textContent=s.wrong.length?'أعد مراجعة '+n(s.wrong.length)+' بطاقة.':'أحسنت! جميع إجاباتك متقنة.';$('retryWrong').hidden=!s.wrong.length;save({...state,sessions:state.sessions+1},true);redraw();return}
 const c=state.cards.find(c=>c.id===s.ids[s.i]);if(!c){s.i++;return renderSession()}
 s.answered=false;s.revealed=false;$('sessionTitle').textContent=s.mode==='quiz'?'اختبر نفسك':'بطاقة مراجعة';$('position').textContent=n(s.i+1)+' / '+n(s.ids.length);$('prompt').textContent=c.q;$('revealAnswer').textContent=c.a;
 const options=s.mode==='quiz'?E.choices(c,pool()):[];$('cardHint').textContent=options.length?'اختر الإجابة الصحيحة':'فكّر في الإجابة ثم أظهرها.';
 if(options.length){for(const a of options){let b=btn(a,()=>{if(s.answered)return;const good=a===c.a;if(!score(good?2:0))return;for(const x of $('choices').children){x.disabled=true;if(x.textContent===c.a)x.classList.add('good');else if(x===b)x.classList.add('bad')}$('feedback').textContent=good?'إجابة صحيحة ✓':'الإجابة الصحيحة: '+c.a;$('advance').hidden=false},'choice');$('choices').append(b)}}
 else $('reveal').hidden=false;
}
function score(grade){const s=session,c=state.cards.find(x=>x.id===s.ids[s.i]);if(s.answered||!c)return false;let next=E.answer(c,grade);if(!save({...state,cards:state.cards.map(x=>x.id===c.id?next:x)},true))return false;s.answered=true;if(grade===0)s.wrong.push(c.id);else s.correct++;redraw();return true}
$('reveal').onclick=()=>{$('revealAnswer').hidden=false;$('reveal').hidden=true;$('grades').hidden=false;session.revealed=true};
for(const b of document.querySelectorAll('[data-grade]'))b.onclick=()=>{if(!session?.revealed||!score(Number(b.dataset.grade)))return;$('grades').hidden=true;$('feedback').textContent='تم حفظ مستوى إتقانك.';$('advance').hidden=false};
$('advance').onclick=()=>{if(session?.answered){session.i++;renderSession()}};$('retryWrong').onclick=()=>start(state.cards.filter(c=>session.wrong.includes(c.id)),session.mode);
$('stop').onclick=async()=>{if(session&&!session.done&&!await confirmed('إنهاء الجولة؟ الإجابات السابقة محفوظة.'))return;session=null;go('home')};
function download(filename,body,type){let url=URL.createObjectURL(new Blob([body],{type})),a=el('a');a.href=url;a.download=filename;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),60000)}
$('export').onclick=()=>download('durr-study-backup.json',JSON.stringify(state,null,2),'application/json');
$('import').onchange=async()=>{const f=$('import').files?.[0];$('import').value='';if(!f)return;if(f.size>2000000)return notice('الملف كبير جدًا.');try{const incoming=E.cleanState(JSON.parse(await f.text()));if(!await confirmed('استبدال البطاقات الحالية بالنسخة الاحتياطية؟ احفظ نسخة أولًا.'))return;if(save(incoming)){drafts=[];renderDrafts();go('home')}}catch(e){notice(e.message||'ملف غير صالح.')}};
$('calendar').onclick=()=>{const now=new Date(),t=new Date(now.getFullYear(),now.getMonth(),now.getDate(),19,0);if(t<=now)t.setDate(t.getDate()+1);const iso=d=>d.toISOString().replace(/[-:]/g,'').replace(/\.\d{3}/,'');download('durr-study-reminder.ics',['BEGIN:VCALENDAR','VERSION:2.0','PRODID:-//Durr//StudySmart//AR','BEGIN:VEVENT','UID:'+E.id()+'@durr-study','DTSTAMP:'+iso(now),'DTSTART:'+iso(t),'DTEND:'+iso(new Date(+t+15*60000)),'SUMMARY:مراجعة ذاكر بذكاء','RRULE:FREQ=DAILY','BEGIN:VALARM','TRIGGER:-PT5M','ACTION:DISPLAY','DESCRIPTION:حان وقت المراجعة','END:VALARM','END:VEVENT','END:VCALENDAR',''].join('\r\n'),'text/calendar')};
go('home');$('offline').textContent='يمكن المراجعة دون اتصال بعد تحميل التطبيق، بحسب دعم المتصفح.';
if('serviceWorker' in navigator){navigator.serviceWorker.register('/study/sw.js',{scope:'/study/'}).then(()=>navigator.serviceWorker.ready).then(()=>{$('offline').textContent='✓ ملفات التطبيق جاهزة للعمل دون اتصال؛ تفعيل تيليجرام نفسه قد يحتاج إنترنت.'}).catch(()=>{})}
})();
