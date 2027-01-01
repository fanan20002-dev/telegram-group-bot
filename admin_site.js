"use strict";
const $=id=>document.getElementById(id);
const tabs=[["overview","🏠 نظرة عامة"],["staff","👥 الإشراف والصلاحيات"],["joins","📥 طلبات الانضمام"],["protection","🛡️ الحماية"],["publish","📣 الإعلانات"],["quizzes","📝 جدولة الأسئلة"],["games","🎮 الألعاب"],["ratings","⭐ التقييمات"],["health","🩺 حالة البوت"]];
const descriptions={overview:"القروبات الداخلية، أعداد الاستخدام ومتابعة طلبات الانضمام.",staff:"السجلات والصلاحيات الموجودة في البوت، وليست كشفًا لحظيًا لكل مشرف في تيليجرام.",joins:"طلبات الانضمام الداخلية المسجلة بحالة انتظار. القروبات الخارجية تخص مالكيها فقط.",protection:"الإنذارات والقيود الداخلية المسجلة في البوت.",publish:"جهّز الإعلان هنا ثم أرسله عبر مركز النشر الموثّق.",quizzes:"جهّز اختبارات تفاعلية واعتمد نشرها في القروب الداخلي الذي تختاره.",games:"أعداد اللاعبين المسجلين دون احتساب زيارات القائمة أو المتفرجين.",ratings:"التقييمات الإجمالية للبوت وأقسام الموسوعة، بدون كشف أصحاب التقييم.",health:"متابعة الجاهزية والذاكرة ونتائج الفحص الدوري.",group:"بيانات القروب الداخلية المسجلة."};
const gameNames={farm:"مزرعتي",xo:"إكس أو",million:"مسابقة المليون",pool:"بلياردو",carrom:"الكيرم",ludo:"لودو",memory:"الذاكرة",color_control:"تحدي الألوان",question_bank:"بنك الأسئلة",seal:"الفقمة",hazzer:"حزّر"};
const catNames=["الدول","المدن السياحية","معالم الدول","الشخصيات","العملات","قصص من التاريخ","الاختراعات","عادات الشعوب","كيف تحدث؟","حكاية مثل","توازن نفسي","رحلة كلمة","كيف يُصنع؟","عالم الكائنات","خرائط تحكي","معلومات تحت المجهر","ألغاز المنطق","يوم في حضارة","غرفتك بذوقك","الروايات"];
let current="overview",offset=0,group=null,groupTitle="",serial=0,draft="";
function node(tag,text,cls){const e=document.createElement(tag);if(text!==undefined)e.textContent=String(text);if(cls)e.className=cls;return e}
function append(parent,...children){parent.append(...children);return parent}
function val(x){return x===null||x===undefined||x===""?"غير متاح":String(x)}
function fmt(x){return x===null||x===undefined?"—":Number(x).toLocaleString("ar-SA")}
function date(x){if(!x)return "غير متاح";const d=new Date(x);return isNaN(d.getTime())?String(x):d.toLocaleString("ar-SA",{calendar:"gregory",timeZone:"Asia/Riyadh"})}
function link(section,label){const a=node("a",label,"primary link");a.href="https://t.me/khaled211_bot?start=websec_"+section;return a}
async function api(route,body){const r=await fetch("/admin/"+route,{method:"POST",headers:{"Content-Type":"application/json"},credentials:"same-origin",cache:"no-store",body:JSON.stringify(body)});const d=await r.json();if(!r.ok){const e=new Error(d.error||"تعذر الاتصال");e.status=r.status;throw e}return d}
function notice(t){$("notice").hidden=!t;$("notice").textContent=t||""}
function login(){serial++;$("app").hidden=true;$("login").hidden=false;$("view").replaceChildren();$("code").value="";draft=""}
function show(){ $("login").hidden=true;$("app").hidden=false;$("code").value=""; }
function box(title){const s=node("section",undefined,"panel");s.append(node("h2",title));$("view").append(s);return s}
function cards(items){const g=node("div",undefined,"grid");for(const [label,value] of items)g.append(append(node("div",undefined,"card"),node("span",label),node("strong",value)));$("view").append(g)}
function table(parent,heads,items,convert){if(!items.length){parent.append(node("p","لا توجد سجلات في هذه القائمة.","muted"));return}
const wrap=node("div",undefined,"table-wrap"),tbl=node("table"),tr=node("tr");for(const h of heads)tr.append(node("th",h));tbl.append(append(node("thead"),tr));const b=node("tbody");for(const row of items){const line=node("tr");for(const [i,c] of convert(row).entries()){const td=node("td");td.dataset.label=heads[i];if(c instanceof Node)td.append(c);else td.textContent=val(c);line.append(td)}b.append(line)}tbl.append(b);wrap.append(tbl);parent.append(wrap)}
function pager(count,step){const p=node("div",undefined,"pagination");const prev=node("button","السابق","secondary"),next=node("button","التالي","secondary");prev.disabled=offset===0;next.disabled=count<step;prev.onclick=()=>{offset=Math.max(0,offset-step);load()};next.onclick=()=>{offset+=step;load()};p.append(prev,node("span",fmt(1+offset/step)),next);$("view").append(p)}
function action(parent,section,label){parent.append(append(node("div",undefined,"action-row"),link(section,label+" ↗")))}
function render(data){
 const v=$("view");v.replaceChildren();
 if(current==="quizzes"){renderQuiz(data);return}
 if(current==="overview"){
 cards([["القروبات الداخلية النشطة",fmt(data.internal)],["القروبات الخارجية النشطة",fmt(data.external)],["مستخدمو البوت",fmt(data.users)],["لاعبون مسجلون",fmt(data.players)],["طلبات الانضمام",fmt(data.pending)],["حالات الإنذار",fmt(data.warnings)],["تقييم البوت",data.rating.average==null?"—":Number(data.rating.average).toFixed(1)+" / 5"],["عدد التقييمات",fmt(data.rating.count)]]);
 const p=box("دليل القروبات الداخلية");p.append(node("p","الأعداد حسب آخر تحديث محفوظ؛ بيانات القروبات الخارجية لا تظهر هنا.","muted"));table(p,["القروب","الأعضاء","حالة البوت","آخر تحديث","عرض"],data.groups,g=>{const b=node("button","التفاصيل","table-action");b.onclick=()=>{group=g.id;groupTitle=g.title;select("group")};return [g.title,g.members==null?"—":fmt(g.members),({administrator:"مشرف",creator:"مالك",member:"عضو",restricted:"مقيّد",unknown:"غير مؤكد"})[g.status]||g.status,date(g.updated||g.checked),b]});action(p,"groups","إدارة القروبات في البوت");
 }else if(current==="group"){
 const p=box(groupTitle);table(p,["الاسم","الحساب","رسائل مسجلة","نجوم"],data.members,r=>[r.display_name,r.username?"@"+r.username:"—",fmt(r.message_count),fmt(r.stars)]);p.append(node("p","نشاط مسجل بحسب قاعدة البوت، وليس قائمة عضوية حية.","muted"));const q=box("الرتب المسجلة");table(q,["الاسم","ID","الرتبة"],data.roles,r=>[r.name,r.id,r.role]);const s=box("إعدادات محفوظة");table(s,["الصلاحية","الحالة"],data.features,r=>[data.labels[r.capability]||r.capability,r.enabled?"مفعّلة":"متوقفة"]);action(s,"groups","إدارة القروب في البوت");pager(data.members.length,50);
 }else if(current==="staff"){
 const d=box("المديرون والمالكون المفوضون");table(d,["الاسم","ID","الصفة"],[...data.deputies.map(r=>({...r,role:"نائب المالك"})),...data.delegated.map(r=>({...r,role:"مالك مفوّض"})),...data.managers.map(r=>({...r,role:"مدير عام"})),...data.protection_managers.map(r=>({...r,role:"مدير حماية"}))],r=>[r.name,r.id,r.role]);const p=box("الرتب الإدارية للقروبات الداخلية");table(p,["الاسم","ID","القروب","الرتبة"],data.roles,r=>[r.name,r.id,r.group_title,r.role]);const q=box("منح الصلاحيات");table(q,["ID","النطاق","الصلاحية"],data.grants,r=>[r.id,r.group_title,data.labels[r.capability]||r.capability]);const z=box("استثناءات الصلاحيات العامة");table(z,["ID","القروب","الصلاحية المستثناة"],data.denials,r=>[r.id,r.group_title,data.labels[r.capability]||r.capability]);action(z,"staff","فتح إدارة الإشراف والصلاحيات");pager(Math.max(data.roles.length,data.grants.length,data.denials.length),200);
 }else if(current==="joins"){
 const p=box("طلبات قيد المراجعة");table(p,["الاسم","الحساب","ID","القروب","تاريخ الطلب"],data.items,r=>[r.name,r.username?"@"+r.username:"—",r.id,r.group_title,date(r.requested)]);action(p,"join","فتح القبول والرفض في تيليجرام");pager(data.items.length,100);
 }else if(current==="protection"){
 const p=box("الإنذارات");table(p,["الاسم","القروب","العدد","السبب","التاريخ"],data.violations,r=>[r.name,r.group_title,fmt(r.count),r.reason,date(r.at)]);const q=box("القيود النشطة المسجلة");table(q,["الاسم","القروب","السبب","حتى"],data.mutes,r=>[r.name,r.group_title,r.reason,date(r.until)]);action(q,"security","فتح مركز الحماية");action(q,"settings","إعدادات القروبات");pager(Math.max(data.violations.length,data.mutes.length),100);
 }else if(current==="games"){
 cards([["لاعبون فريدون (كل الأوضاع)",fmt(data.total)]]);const p=box("عدد اللاعبين في أوضاع القروبات المسجلة");table(p,["اللعبة","لاعبون فريدون"],data.games.map(r=>({...r,label:gameNames[r.game]||r.game})),r=>[r.label,fmt(r.count)]);action(p,"games","فتح إدارة الألعاب");
 }else if(current==="ratings"){
 const p=box("تقييم البوت");table(p,["النجوم","عدد الأصوات"],data.scores,r=>["★".repeat(r.score),fmt(r.count)]);const q=box("تقييم أقسام موسوعة درع");const by=new Map(data.sections.map(r=>[r.category,r]));table(q,["القسم","المتوسط","عدد الأصوات"],catNames.map((name,i)=>({name,...by.get(i)})),r=>[r.name,r.average==null?"لم يقيّم":r.average.toFixed(1)+" / 5",fmt(r.count||0)]);
 }else if(current==="health"){
 cards([["جاهزية البوت",data.ready?"جاهز":"غير جاهز"],["وقت القياس",date(data.at)]]);const p=box("استخدام ذاكرة السيرفر الآن");if(data.memory){const [used,max]=data.memory,pct=Math.min(100,100*used/max);p.append(node("p",fmt(Math.round(100*used/max))+"٪ • "+fmt(Math.round(used/1048576))+" / "+fmt(Math.round(max/1048576))+" ميغابايت"));const bar=node("progress");bar.value=pct;bar.max=100;p.append(bar)}else p.append(node("p","القياس غير متاح"));const q=box("آخر عمليات الفحص الدوري");table(q,["الوقت","النتيجة"],data.audits,r=>[date(r.completed_at),({ok:"سليم",warning:"ملاحظات",error:"خلل"})[r.status]||r.status]);action(q,"health","فتح صحة البوت");
 }else if(current==="publish"){
 const p=box("مسودة إعلان");p.append(node("p","لا يتم النشر بمجرد كتابة المسودة. انسخ النص ثم افتح مركز النشر لاختيار القروبات وتأكيد الإرسال والتثبيت."));const t=node("textarea");t.rows=8;t.maxLength=3900;t.placeholder="اكتب إعلانك هنا…";t.value=draft;t.oninput=()=>{draft=t.value};const b=node("button","نسخ المسودة","secondary");b.onclick=async()=>{try{await navigator.clipboard.writeText(t.value);notice("تم نسخ المسودة")}catch{t.focus();t.select();notice("حدد النص وانسخه يدويًا")}};p.append(t,append(node("div",undefined,"action-row"),b,link("publish","فتح مركز النشر في البوت ↗")));
 }
}

const quizStates={waiting:"بانتظار نهاية الأولى",active:"قيد الجدولة",attention:"متوقفة للمراجعة",complete:"مكتملة",cancelled:"ملغاة",queued:"مجدول",sending:"جارٍ الإرسال",sent:"تم الإرسال",failed:"تعذر",uncertain:"غير مؤكد"};
function quizText(questions){return questions.map(q=>[q.question,...q.options.map((o,i)=>(i===q.correct?"* ":"- ")+o)].join("\n")).join("\n\n")}
function parseQuiz(raw){
 const blocks=raw.trim().split(/\r?\n\s*\r?\n/).filter(Boolean);
 if(!blocks.length||blocks.length>100)throw Error("اكتب من ١ إلى ١٠٠ سؤال.");
 return blocks.map((block,i)=>{const lines=block.split(/\r?\n/).map(l=>l.trim()).filter(Boolean),question=lines.shift(),options=[],correct=[];
 for(const line of lines){if(!/^[-*]\s+\S/.test(line))throw Error("السؤال "+(i+1)+": ضع - قبل الخيارات، و * قبل الصحيح.");if(line[0]==="*")correct.push(options.length);options.push(line.slice(1).trim())}
 if(!question||question.length>270||options.length<2||options.length>10||correct.length!==1||options.some(o=>!o||o.length>100)||new Set(options).size!==options.length)throw Error("راجع السؤال "+(i+1)+" والخيارات والإجابة الصحيحة.");
 return {question,options,correct:correct[0]}});
}
function field(label,input){const wrap=node("label",label,"quiz-field");wrap.append(input);return wrap}
function renderQuiz(data){
 const p=box("إنشاء اختبار تفاعلي");
 p.append(node("p","يُرسل تيليجرام كويزًا بالعداد الزمني. الأصوات غير مجهولة ويُعلن أوائل عشرة مشاركين حسب الصواب ثم السرعة."));
 const groupSelect=node("select");groupSelect.id="quiz-group";groupSelect.append(new Option("اختر القروب المطلوب",""));for(const g of data.groups)groupSelect.append(new Option(g.title,g.id));
 const title=node("input");title.id="quiz-title";title.maxLength=100;title.value="الثقافة العامة";
 const seconds=node("input");seconds.type="number";seconds.min=15;seconds.max=600;seconds.value=30;seconds.id="quiz-seconds";
 const days=node("input");days.type="number";days.min=1;days.max=7;days.value=1;
 const when=node("select");when.append(new Option("البدء الآن بعد الاعتماد","now"),new Option("تحديد موعد","later"));
 const timing=node("input");timing.type="datetime-local";timing.hidden=true;when.onchange=()=>{timing.hidden=when.value!=="later"};
 const announce=node("input");announce.type="checkbox";announce.checked=true;
 const source=node("textarea");source.rows=12;source.id="quiz-text";source.value=quizText(data.preset);
 const preset=node("button","تحميل ٣٠ سؤالًا عامًا","secondary");preset.onclick=()=>{source.value=quizText(data.preset);title.value="الثقافة العامة";seconds.value=30;days.value=1};
 const file=node("input");file.type="file";file.accept=".txt,.json,text/plain,application/json";file.onchange=async()=>{const f=file.files[0];if(!f)return;if(f.size>250000){notice("حجم الملف أكبر من المسموح.");return}try{const t=await f.text();source.value=f.name.toLowerCase().endsWith(".json")?quizText(JSON.parse(t)):t;parseQuiz(source.value);notice("تم تحميل الملف؛ راجع المعاينة.")}catch(e){notice("تعذر قراءة الملف: "+e.message)}};
 const fields=node("div",undefined,"quiz-fields");fields.append(field("القروب الداخلي",groupSelect),field("عنوان المسابقة",title),field("مدة كل سؤال بالثواني",seconds),field("التكرار (عدد الأيام، ١ مرة واحدة)",days),field("موعد البداية بتوقيت السعودية",when),timing,field("إعلان تمهيدي قبل أول سؤال",announce));
 p.append(fields,append(node("div",undefined,"action-row"),preset),field("أو اختر ملف TXT / JSON",file),node("p","كل سؤال في مجموعة مستقلة، سطر للسؤال ثم - قبل الخيارات و * قبل الإجابة الصحيحة. اترك سطرًا فارغًا بين الأسئلة.","muted"),source);
 const preview=node("button","معاينة واعتماد","primary"),previewArea=node("div");p.append(append(node("div",undefined,"action-row"),preview),previewArea);
 preview.onclick=()=>{try{
  const q=parseQuiz(source.value),g=data.groups.find(row=>row.id===groupSelect.value);if(!g)throw Error("اختر القروب أولًا.");
  const interval=Number(seconds.value),repeat=Number(days.value);if(!Number.isInteger(interval)||interval<15||interval>600||!Number.isInteger(repeat)||repeat<1||repeat>7||!title.value.trim())throw Error("راجع العنوان والمدة والتكرار.");
  const start=when.value==="now"?null:Math.floor(new Date(timing.value+":00+03:00").getTime()/1000);
  if(when.value==="later"&&(!Number.isFinite(start)||start<Date.now()/1000))throw Error("اختر موعدًا مستقبليًا.");
  const payload={request_id:crypto.randomUUID(),chat:g.id,title:title.value.trim(),interval,days:repeat,start_at:start,announcement:announce.checked,questions:q};
  previewArea.replaceChildren(node("h2","معاينة قبل النشر"),node("p",g.title+" • "+q.length+" سؤال • "+interval+" ثانية • "+repeat+" يوم • "+(start==null?"البدء بعد الاعتماد":date(start*1000))));
  previewArea.append(node("p",""+(announce.checked?"سيُرسل الإعلان قبل أول سؤال":"لن يُرسل إعلان تمهيدي")+"، وتُعلن أسماء أول عشرة مشاركين في نهاية الاختبار."));
  table(previewArea,["السؤال","الإجابة الصحيحة"],q,(r)=>[r.question,r.options[r.correct]]);
  const confirm=node("button","اعتماد الجدولة لهذا القروب فقط","primary");previewArea.append(confirm);
  confirm.onclick=async()=>{confirm.disabled=true;try{await api("quiz/create",payload);notice("تم اعتماد الجدولة.");await load()}catch(e){if(e.status===401){login();return}notice(e.message);confirm.disabled=false}};
 }catch(e){notice(e.message)}};
 const j=box("الاختبارات المجدولة ونتائجها");
 table(j,["المسابقة","القروب","الحالة","العناصر المرسلة","الموعد التالي","الإدارة"],data.jobs,r=>{
  const b=node("button","التفاصيل","table-action");b.onclick=()=>quizDetail(r.id);
  const actions=node("div",undefined,"action-row");actions.append(b);
  if(["active","attention","waiting"].includes(r.status)){const stop=node("button","إيقاف","secondary");stop.onclick=async()=>{if(!window.confirm("إيقاف هذه المسابقة وأي مسابقة تالية مرتبطة بها؟"))return;try{await api("quiz/cancel",{id:r.id});await load()}catch(e){notice(e.message)}};actions.append(stop)}
  return [r.title,r.group_title,quizStates[r.status]||r.status,fmt(r.counts.sent||0),r.next_at?date(r.next_at*1000):"—",actions]
 });
}
async function quizDetail(id){try{const d=await api("quiz/detail",{id});const v=$("view");v.replaceChildren();const p=box(d.title+" • "+(quizStates[d.status]||d.status));
const back=node("button","العودة للجدولة","secondary");back.onclick=()=>load();p.append(back);
for(const day of d.leaders){const card=box("الأوائل — اليوم "+fmt(day.day));table(card,["الاسم","الصحيح"],day.top,r=>[r.name,fmt(r.score)])}
const q=box("حالة كل عنصر");table(q,["اليوم","السؤال","الحالة","الأصوات","صحيح","ملاحظة"],d.items,r=>[fmt(r.occurrence+1),r.question,quizStates[r.status]||r.status,fmt(r.total_votes),fmt(r.correct_votes),r.error||"—"]);
}catch(e){if(e.status===401)login();else notice(e.message)}}
async function load(){const ticket=++serial;notice("");$("title").textContent=current==="group"?groupTitle:(tabs.find(t=>t[0]===current)||[])[1]||"نظرة عامة";$("subtitle").textContent=descriptions[current];$("view").replaceChildren(node("p","جارٍ تحديث البيانات…","muted"));if(current==="publish"){render({});return}try{const d=current==="quizzes"?await api("quiz/catalog",{}):await api("data",{section:current,offset,chat:group});if(ticket!==serial)return;show();render(d)}catch(e){if(ticket!==serial)return;if(e.status===401){login();return}notice(e.message);$("view").replaceChildren()}}
function select(key){current=key;offset=0;for(const b of $("nav").children)b.setAttribute("aria-current",b.dataset.tab===key?"page":"false");load()}
for(const [key,label] of tabs){const button=node("button",label);button.dataset.tab=key;button.onclick=()=>select(key);$("nav").append(button)}
$("loginform").addEventListener("submit",async e=>{e.preventDefault();const b=e.currentTarget.querySelector("button");b.disabled=true;$("loginmsg").textContent="جارٍ التحقق…";try{await api("login",{code:$("code").value.trim()});$("loginmsg").textContent="";show();select("overview")}catch(err){$("loginmsg").textContent=err.message}finally{b.disabled=false}});
$("logout").onclick=async()=>{try{await api("logout",{})}catch(e){if(e.status!==401){notice("تعذر تسجيل الخروج. حاول مرة أخرى.");return}}login()};
$("refresh").onclick=()=>load();
select("overview");
