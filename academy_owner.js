'use strict';
(()=>{
const $=id=>document.getElementById(id),tg=window.Telegram?.WebApp;
try{tg?.ready();tg?.expand();tg?.setHeaderColor?.('#0c2538');tg?.setBackgroundColor?.('#ecf2f4')}catch{}
let catalog=null,level='1',specialty='',courses=[],course=null,chapters=[],chapter=null,questionDraft=[],busy=false,dirty=false,editingSpecialty=null,previewData=null,quiz=null,tick=null,authenticated=false;
const n=x=>Number(x).toLocaleString('ar-SA'),levels={'1':'المستوى الأول','2':'المستوى الثاني','3':'المستوى الثالث',practice:'التدريب التطبيقي',graduation:'التخرج'};
const el=(tag,txt,cls)=>{const e=document.createElement(tag);if(txt!=null)e.textContent=txt;if(cls)e.className=cls;return e};
const button=(label,fn,cls='secondary')=>{const b=el('button',label,cls);b.type='button';b.onclick=fn;return b};
function status(s,error=false){$('status').textContent=s;$('status').classList.toggle('error',error)}
function closeGate(message){authenticated=false;$('authorized').hidden=true;$('gate').hidden=false;$('gateMessage').textContent=message;$('retry').hidden=false}
async function api(action,data={}){
 const raw=tg?.initData||'';
 if(!raw)throw Error('افتح الأكاديمية من زرها في خاص البوت.');
 const res=await fetch('/api/academy-owner',{method:'POST',cache:'no-store',headers:{'Content-Type':'application/json','X-Telegram-Init-Data':raw},body:JSON.stringify({action,...data}),signal:AbortSignal.timeout?.(12000)});
 const x=await res.json().catch(()=>({error:'تعذر الاتصال.'}));
 if(!res.ok){if(res.status===401||res.status===403)closeGate(x.error);throw Error(x.error||'تعذر تنفيذ الطلب.')}
 return x
}
async function run(fn){if(busy)return;busy=true;try{await fn()}catch(e){status(e?.message||'تعذر إكمال العملية.',true)}finally{busy=false}}
function show(name){for(const id of ['coursePanel','chapterPanel','previewPanel'])$(id).hidden=id!==name;stopClock()}
async function confirm(text){if(tg?.showConfirm&&tg.isVersionAtLeast?.('6.2'))return new Promise(resolve=>{try{tg.showConfirm(text,resolve)}catch{resolve(window.confirm(text))}});return window.confirm(text)}
async function okLeave(){return !dirty||await confirm('توجد تعديلات غير محفوظة. المتابعة دون حفظ؟')}
function markDirty(){dirty=true}
for(const id of ['courseTitle','courseDescription','position','seconds','chapterTitle','explanation','exercise','notes','source','bulkText'])$(id).addEventListener('input',markDirty);
window.addEventListener('beforeunload',event=>{if(dirty){event.preventDefault();event.returnValue=''}});
function jump(id){$(id).scrollIntoView({block:'start',behavior:'smooth'})}
async function loadCatalog(){catalog=await api('catalog');$('specialtyCount').textContent=n(catalog.specialties.length);$('courseCount').textContent=n(catalog.totals.courses);$('chapterCount').textContent=n(catalog.totals.chapters);if(!catalog.specialties.some(s=>s.id===specialty))specialty=catalog.specialties[0]?.id||'';paintSpecialties()}
function paintSpecialties(){
 $('specialty').replaceChildren(...catalog.specialties.map(s=>{const op=el('option',s.name);op.value=s.id;return op}));$('specialty').value=specialty;
 $('renameSpecialty').disabled=!specialty;$('deleteSpecialty').disabled=!specialty;
 const directory=$('specialtiesDirectory');directory.replaceChildren();
 if(level==='specialties')for(const s of catalog.specialties){let card=el('article',null,'card');card.append(button(s.name+' • '+n(s.courses)+' مادة',()=>run(async()=>{specialty=s.id;level='1';paintLevels();paintSpecialties();await loadCourses()})));directory.append(card)}
}
function paintLevels(){for(const b of document.querySelectorAll('[data-level]'))b.classList.toggle('active',b.dataset.level===level);$('scopeTitle').textContent=level==='specialties'?'دليل التخصصات':levels[level];$('specialtiesDirectory').hidden=level!=='specialties';$('coursesArea').hidden=level==='specialties'}
async function loadCourses(){course=null;chapter=null;dirty=false;show(null);if(level==='specialties'||!specialty){courses=[];paintCourses();return}courses=(await api('courses',{specialty,level})).courses;paintCourses()}
function paintCourses(){
 const box=$('courses');box.replaceChildren();$('newCourse').disabled=!specialty;
 if(!courses.length){box.append(el('p','لا توجد مواد مضافة لهذا المسار بعد.','muted'));return}
 for(const c of courses){const card=el('article',null,'card');card.append(button(c.title+' • '+n(c.chapters)+' فصل',()=>run(()=>openCourse(c))),el('p',c.description||'لا توجد نبذة بعد.'));box.append(card)}
}
for(const b of document.querySelectorAll('[data-level]'))b.onclick=()=>run(async()=>{if(!await okLeave())return;level=b.dataset.level;paintLevels();paintSpecialties();await loadCourses()});
$('specialty').onchange=()=>run(async()=>{if(!await okLeave()){$('specialty').value=specialty;return}specialty=$('specialty').value;await loadCourses()});
function editSpecialty(mode){editingSpecialty=mode;$('specialtyEditor').hidden=false;$('specialtyName').value=mode==='rename'?catalog.specialties.find(s=>s.id===specialty)?.name||'':'';$('specialtyName').focus()}
$('newSpecialty').onclick=()=>editSpecialty('new');$('renameSpecialty').onclick=()=>editSpecialty('rename');$('cancelSpecialty').onclick=()=>{editingSpecialty=null;$('specialtyEditor').hidden=true};
$('saveSpecialty').onclick=()=>run(async()=>{if(!await okLeave())return;let action=editingSpecialty==='rename'?'rename_specialty':'create_specialty';const x=await api(action,{id:specialty,name:$('specialtyName').value});specialty=x.id;editingSpecialty=null;$('specialtyEditor').hidden=true;await loadCatalog();await loadCourses();status('تم حفظ التخصص.')});
$('deleteSpecialty').onclick=()=>run(async()=>{if(!await confirm('حذف التخصص الفارغ؟'))return;await api('delete_specialty',{id:specialty});await loadCatalog();await loadCourses();status('تم حذف التخصص.')});
async function openCourse(c){if(!await okLeave())return;course=c;chapter=null;dirty=false;show('coursePanel');$('courseHeading').textContent=c?.title||'مادة جديدة';$('courseTitle').value=c?.title||'';$('courseDescription').value=c?.description||'';$('deleteCourse').hidden=!c;$('chapterArea').hidden=!c;if(c)await loadChapters();jump('coursePanel')}
$('newCourse').onclick=()=>run(()=>openCourse(null));
$('closeCourse').onclick=()=>run(async()=>{if(await okLeave()){dirty=false;await loadCourses();jump('catalogPanel')}});
$('saveCourse').onclick=()=>run(async()=>{const x=await api(course?'update_course':'create_course',{id:course?.id,rev:course?.rev,specialty,level,title:$('courseTitle').value,description:$('courseDescription').value});dirty=false;await loadCatalog();courses=(await api('courses',{specialty,level})).courses;paintCourses();await openCourse(courses.find(c=>c.id===x.id));status('تم حفظ المادة كمسودة.')});
$('deleteCourse').onclick=()=>run(async()=>{if(!course||!await confirm('حذف المادة الفارغة؟'))return;await api('delete_course',{id:course.id,rev:course.rev});dirty=false;await loadCatalog();await loadCourses();status('تم حذف المادة.')});
async function loadChapters(){if(!course)return;chapters=(await api('chapters',{course:course.id})).chapters;let box=$('chapters');box.replaceChildren();if(!chapters.length)box.append(el('p','أضف الفصل الأول وابدأ بناء المحتوى.','muted'));for(const ch of chapters){let card=el('article',null,'card');card.append(button('الفصل '+n(ch.position)+' • '+ch.title,()=>run(async()=>{if(!await okLeave())return;const c=(await api('chapter',{id:ch.id})).chapter;openChapter(c)})));box.append(card)}}
function openChapter(c){chapter=c;dirty=false;questionDraft=c?c.questions.map(q=>({...q,options:[...q.options]})):[];show('chapterPanel');$('position').value=c?.position||Math.max(0,...chapters.map(x=>x.position))+1;$('seconds').value=c?.seconds||30;$('chapterTitle').value=c?.title||'';for(const k of ['explanation','exercise','notes','source'])$(k).value=c?.[k]||'';$('bulkText').value='';$('deleteChapter').hidden=!c;paintQuestions();jump('chapterPanel')}
$('newChapter').onclick=()=>run(async()=>{if(await okLeave())openChapter(null)});
$('closeChapter').onclick=()=>run(async()=>{if(await okLeave()){dirty=false;show('coursePanel');await loadChapters();jump('coursePanel')}});
function blankQ(){return {question:'',options:['','','',''],correct:0,explanation:''}}
$('addQuestion').onclick=()=>{if(questionDraft.length>=100)return status('الحد الأقصى ١٠٠ سؤال لكل فصل.',true);questionDraft.push(blankQ());dirty=true;paintQuestions()};
function paintQuestions(){
 const box=$('questions');box.replaceChildren();$('questionCount').textContent=n(questionDraft.length)+' / ١٠٠';
 questionDraft.forEach((q,i)=>{const wrapper=el('article',null,'question');wrapper.append(el('h4','السؤال '+n(i+1)));let input=el('textarea');input.rows=2;input.maxLength=500;input.placeholder='نص السؤال';input.value=q.question;input.oninput=()=>{q.question=input.value;dirty=true};wrapper.append(input);
 q.options.forEach((op,j)=>{const r=el('div',null,'optionRow'),radio=el('input');radio.type='radio';radio.name='correct-'+i;radio.checked=q.correct===j;radio.setAttribute('aria-label','الإجابة الصحيحة '+n(j+1));radio.onchange=()=>{q.correct=j;dirty=true};let t=el('input');t.type='text';t.maxLength=250;t.placeholder='خيار '+n(j+1);t.value=op;t.oninput=()=>{q.options[j]=t.value;dirty=true};r.append(radio,t);if(q.options.length>2)r.append(button('×',()=>{q.options.splice(j,1);if(q.correct===j)q.correct=0;else if(q.correct>j)q.correct--;dirty=true;paintQuestions()},'danger'));wrapper.append(r)});
 if(q.options.length<5)wrapper.append(button('＋ خيار',()=>{q.options.push('');dirty=true;paintQuestions()}));
 let explanation=el('textarea');explanation.rows=2;explanation.maxLength=1200;explanation.placeholder='شرح الإجابة الصحيحة';explanation.value=q.explanation;explanation.oninput=()=>{q.explanation=explanation.value;dirty=true};wrapper.append(el('label','الشرح'),explanation,button('حذف السؤال',()=>{questionDraft.splice(i,1);dirty=true;paintQuestions()},'danger'));box.append(wrapper)
 })
}
$('bulkImport').onclick=()=>{try{
 const rows=$('bulkText').value.trim().split(/\r?\n/).filter(r=>r.trim()),added=[];
 for(const [i,line] of rows.entries()){let p=line.split('|').map(x=>x.trim()),key=Number((p[5]||'').replace(/[٠-٩]/g,d=>String(d.charCodeAt(0)-1632)));if(p.length!==7||!p.slice(0,5).every(Boolean)||!Number.isInteger(key)||key<1||key>4)throw Error('صيغة غير صحيحة في السطر '+n(i+1));added.push({question:p[0],options:p.slice(1,5),correct:key-1,explanation:p[6]})}
 if(!added.length||questionDraft.length+added.length>100)throw Error('لا توجد أسئلة أو العدد يتجاوز ١٠٠.');questionDraft.push(...added);dirty=true;$('bulkText').value='';paintQuestions();status('أضيفت '+n(added.length)+' أسئلة للمسودة، راجعها ثم احفظها.')
 }catch(e){status(e.message,true)}};
function collect(){return {id:chapter?.id,rev:chapter?.rev,course:course.id,position:Number($('position').value),seconds:Number($('seconds').value),title:$('chapterTitle').value,explanation:$('explanation').value,exercise:$('exercise').value,notes:$('notes').value,source:$('source').value,questions:questionDraft.map(q=>({...q,options:[...q.options]}))}}
function validPreview(c){if(!c.title.trim())throw Error('أضف عنوان الفصل أولًا.');if(!Number.isInteger(c.seconds)||c.seconds<10||c.seconds>180)throw Error('اختر زمنًا من ١٠ إلى ١٨٠ ثانية.');for(const q of c.questions){if(!q.question.trim()||q.options.some(a=>!a.trim())||q.correct<0||q.correct>=q.options.length||new Set(q.options.map(a=>a.trim())).size!==q.options.length)throw Error('أكمل السؤال وخياراته وحدّد الإجابة دون تكرار.');}return c}
$('saveChapter').onclick=()=>run(async()=>{const x=await api(chapter?'update_chapter':'create_chapter',collect());chapter=x.chapter;questionDraft=chapter.questions;dirty=false;await loadCatalog();await loadChapters();paintQuestions();$('deleteChapter').hidden=false;status('✓ حفظ الفصل والأسئلة كمسودة خاصة.')});
$('deleteChapter').onclick=()=>run(async()=>{if(!chapter||!await confirm('حذف الفصل ومحتواه وأسئلته نهائيًا؟'))return;await api('delete_chapter',{id:chapter.id,rev:chapter.rev});dirty=false;show('coursePanel');await loadCatalog();await loadChapters();status('تم حذف الفصل.')});
function preview(c){previewData=c;show('previewPanel');$('previewTitle').textContent=c.title;for(const [id,v] of [['previewExplanation',c.explanation],['previewExercise',c.exercise],['previewNotes',c.notes],['previewSource',c.source]])$(id).textContent=v||'لا يوجد محتوى مضاف.';$('previewComplete').checked=false;$('previewProgress').value=0;$('startQuiz').disabled=!c.questions.length;$('quizPanel').hidden=true;jump('previewPanel')}
$('preview').onclick=()=>{try{preview(validPreview(collect()))}catch(e){status(e.message,true)}};
$('closePreview').onclick=()=>{quiz=null;show(course?'chapterPanel':null);if(course)jump('chapterPanel')};
$('previewComplete').onchange=()=>$('previewProgress').value=$('previewComplete').checked?1:0;
function stopClock(){if(tick)clearInterval(tick);tick=null}
function startQuiz(items){stopClock();quiz={items:[...items],index:0,score:0,wrong:[],answered:false};$('quizPanel').hidden=false;renderQuiz()}
$('startQuiz').onclick=()=>startQuiz(previewData.questions);
function renderQuiz(){
 stopClock();const s=quiz;$('quizChoices').replaceChildren();$('quizFeedback').textContent='';$('quizWrong').hidden=true;$('quizNext').hidden=true;
 if(s.index>=s.items.length){$('quizPosition').textContent='النتيجة';$('timer').textContent='';$('quizBar').value=0;$('quizQuestion').textContent=n(s.score)+' / '+n(s.items.length)+' • '+n(Math.round(s.score/s.items.length*100))+'٪';$('quizFeedback').textContent=s.wrong.length?'راجع أسئلتك الخاطئة.':'أحسنت، جميع الإجابات صحيحة.';$('quizWrong').hidden=!s.wrong.length;return}
 s.answered=false;const q=s.items[s.index];$('quizPosition').textContent='سؤال '+n(s.index+1)+' / '+n(s.items.length);$('quizQuestion').textContent=q.question;
 const end=Date.now()+previewData.seconds*1000;$('quizBar').max=previewData.seconds;
 for(const [i,a] of q.options.entries())$('quizChoices').append(button(a,()=>answer(i),'choice'));
 function update(){let left=Math.max(0,Math.ceil((end-Date.now())/1000));$('timer').textContent=n(left)+' ثانية';$('quizBar').value=left;if(left===0)answer(-1)}
 tick=setInterval(update,200);update()
}
function answer(index){const s=quiz;if(!s||s.answered||s.index>=s.items.length)return;const q=s.items[s.index];s.answered=true;stopClock();let correct=index===q.correct;if(correct)s.score++;else s.wrong.push(q);[...$('quizChoices').children].forEach((b,i)=>{b.disabled=true;if(i===q.correct)b.classList.add('good');if(i===index&&!correct)b.classList.add('bad')});$('quizFeedback').textContent=(correct?'إجابة صحيحة ✓':index===-1?'انتهى الوقت. ':'الإجابة غير صحيحة. ')+' الإجابة: '+q.options[q.correct]+(q.explanation?' • '+q.explanation:'');$('quizNext').hidden=false}
$('quizNext').onclick=()=>{if(quiz?.answered){quiz.index++;renderQuiz()}};$('quizWrong').onclick=()=>startQuiz(quiz.wrong);$('quizStop').onclick=()=>{stopClock();quiz=null;$('quizPanel').hidden=true};
$('demo').onclick=()=>run(async()=>{if(!await okLeave())return;dirty=false;course=null;chapter=null;preview({title:'نموذج اختبار تجريبي — ليس مقررًا جامعيًا',explanation:'هذه جولة للاختبار فقط.',exercise:'اختر الإجابات الصحيحة.',notes:'لن تُحفظ في الأكاديمية.',source:'نموذج تدريبي من إعداد التطبيق',seconds:30,questions:[{question:'ما الغرض من تكرار المراجعة؟',options:['ترسيخ المعلومات','إخفاء الأسئلة','حذف المواد'],correct:0,explanation:'المراجعة المتكررة تساعد على التذكر.'},{question:'كم يومًا في الأسبوع؟',options:['خمسة','سبعة','عشرة'],correct:1,explanation:'الأسبوع سبعة أيام.'},{question:'ما الخطوة الصحيحة قبل اعتماد المحتوى؟',options:['نشره دون مراجعة','حذفه','التحقق من مصدره'],correct:2,explanation:'التحقق يحافظ على موثوقية المحتوى.'}]})});
$('closeApp').onclick=async()=>{if(await okLeave()){dirty=false;stopClock();try{tg?.close()}catch{}}};
try{tg?.BackButton?.onClick(async()=>{if(!$('previewPanel').hidden){$('closePreview').click();return}if(!$('chapterPanel').hidden){$('closeChapter').click();return}if(!$('coursePanel').hidden){$('closeCourse').click();return}if(await okLeave()){dirty=false;tg?.close()}});tg?.BackButton?.show()}catch{}
async function init(){try{await loadCatalog();authenticated=true;$('gate').hidden=true;$('authorized').hidden=false;paintLevels();await loadCourses();status('🔒 المحتوى مسودة خاصة بالمالك، غير متاح للأعضاء.')}catch(e){closeGate(e.message)}}
$('retry').onclick=()=>init();init();
})();
