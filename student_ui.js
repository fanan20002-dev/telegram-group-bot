"use strict";
(() => {
const $=id=>document.getElementById(id);
const tg=window.Telegram?.WebApp;
const initData=tg?.initData||"";
const params=new URLSearchParams(location.search);
const clone=o=>JSON.parse(JSON.stringify(o));
const state={tab:params.get("tab")==="gpa"?"gpa":"study",pages:[],page:null,gpa:null,busy:false,loaded:false};
const channels={
  study:{version:0,saved:0,timer:null,inflight:null,error:null},
  gpa:{version:0,saved:0,timer:null,inflight:null,error:null}
};
let previewUrl=null;
class ApiError extends Error{constructor(status,message){super(message);this.status=status;}}
async function api(action,body={},image=false){
  let r;
  try{r=await fetch("/api/student/"+action,{method:"POST",credentials:"omit",cache:"no-store",
    headers:{"Content-Type":"application/json","X-Telegram-Init-Data":initData},
    body:JSON.stringify(body),keepalive:action==="save"||action==="save-gpa"});}
  catch(_){throw new ApiError(0,"تعذر الاتصال. لم تُحفظ التعديلات الأخيرة.");}
  if(!r.ok){let payload={};try{payload=await r.json();}catch(_){}throw new ApiError(r.status,payload.error||"تعذر تنفيذ الطلب.");}
  if(image){if(!r.headers.get("content-type")?.includes("image/png"))throw new ApiError(500,"تعذر إعداد الصورة.");return await r.blob();}
  return await r.json();
}
function dirty(kind){const c=channels[kind];return c.version!==c.saved;}
function refreshClosing(){
  try{if(dirty("study")||dirty("gpa"))tg?.enableClosingConfirmation?.();else tg?.disableClosingConfirmation?.();}catch(_){}
}
function status(text,err=false,retry=false,reload=false){
  $("status").textContent=text;$("saveBar").classList.toggle("error",err);
  $("retry").hidden=!retry;$("reload").hidden=!reload;
}
function showStatus(){
  const c=channels[state.tab];
  if(c.error)status(c.error.message,true,c.error.status!==409&&c.error.status!==401,c.error.status===409||c.error.status===401);
  else if(c.inflight||dirty(state.tab))status("جاري حفظ التعديلات تلقائيًا…");
  else status("✓ تم الحفظ");
  refreshClosing();
}
function resetChannel(kind){
  const c=channels[kind];clearTimeout(c.timer);c.version=0;c.saved=0;c.inflight=null;c.error=null;
}
function changed(kind){
  const c=channels[kind];c.version++;
  if(c.error?.status!==409&&c.error?.status!==401)c.error=null;
  clearTimeout(c.timer);c.timer=setTimeout(()=>{flush(kind).catch(()=>{});},450);
  if(state.tab===kind)showStatus();
  refreshClosing();
}
function normalizeNum(s){
  return s.replace(/[٠-٩۰-۹]/g,c=>String("٠١٢٣٤٥٦٧٨٩".includes(c)?"٠١٢٣٤٥٦٧٨٩".indexOf(c):"۰۱۲۳۴۵۶۷۸۹".indexOf(c))).replace(/[٫،,]/g,".");
}
function termValid(t){
  const grade=t.gpa===""||(/^(?:[0-5](?:\.\d{0,6})?|\.\d{1,6})$/.test(t.gpa)&&Number(t.gpa)<=5);
  const hours=t.hours===""||(/^\d{1,3}$/.test(t.hours)&&Number(t.hours)>=1&&Number(t.hours)<=200);
  return {grade,hours};
}
function allTermsValid(){return state.gpa?.terms.every(t=>{const v=termValid(t);return v.grade&&v.hours;});}
function gpaMicro(value){
  const [a,b=""]=value.split(".");return BigInt(a||"0")*1000000n+BigInt((b+"000000").slice(0,6));
}
function rounded(points,hours){
  if(!hours)return null;
  const h=BigInt(hours),den=h*1000000n;
  const cents=(points*100n+den/2n)/den;
  return (cents/100n).toString()+"."+(cents%100n).toString().padStart(2,"0");
}
function calculate(terms){
  let points=0n,total=0;const cumulative=[];
  for(const t of terms){
    const v=termValid(t);
    if(v.grade&&v.hours&&t.gpa!==""&&t.hours!==""){
      const h=Number(t.hours);total+=h;points+=gpaMicro(t.gpa)*BigInt(h);
      cumulative.push(rounded(points,total));
    }else cumulative.push(null);
  }
  return {cumulative,total_hours:total,final:rounded(points,total)};
}
function showGpaResult(result){
  $("finalGpa").textContent=result.final??"—";$("totalHours").textContent=String(result.total_hours);
  result.cumulative.forEach((v,i)=>{$("cumulative"+i).textContent=v??"—";});
}
async function saveLoop(kind){
  const c=channels[kind];
  while(dirty(kind)){
    if(c.error?.status===409||c.error?.status===401)throw c.error;
    const version=c.version;
    try{
      if(kind==="study"){
        if(!state.page)break;
        const snapshot=clone(state.page);
        const r=await api("save",{id:snapshot.id,title:snapshot.title,data:snapshot.data,revision:snapshot.revision});
        state.page.revision=r.page.revision;
        state.pages=r.pages;
        updateList();
      }else{
        if(!allTermsValid())throw new ApiError(400,"تحقق من المعدل (0–5) والساعات الصحيحة (1–200).");
        const snapshot=clone(state.gpa);
        const r=await api("save-gpa",{terms:snapshot.terms,revision:snapshot.revision});
        state.gpa.revision=r.gpa.revision;
        if(c.version===version)showGpaResult(r.gpa.result);
      }
      c.saved=version;c.error=null;
    }catch(err){c.error=err instanceof ApiError?err:new ApiError(0,"تعذر الحفظ. حاول مجددًا.");throw c.error;}
  }
}
async function flush(kind){
  const c=channels[kind];clearTimeout(c.timer);
  if(c.inflight)return c.inflight;
  if(!dirty(kind))return;
  c.inflight=saveLoop(kind);
  if(state.tab===kind)showStatus();
  try{await c.inflight;}
  finally{c.inflight=null;if(state.tab===kind)showStatus();refreshClosing();}
}
async function flushAll(){await flush("study");await flush("gpa");}
function updateList(){
  const list=$("pageList");list.replaceChildren();
  if(!state.pages.length){const option=document.createElement("option");option.textContent="لا توجد جداول";option.value="";list.append(option);}
  for(const page of state.pages){const option=document.createElement("option");option.value=page.id;option.textContent=page.title;list.append(option);}
  if(state.page)list.value=state.page.id;
}
function enableControls(){
  document.querySelectorAll("main input,main select,main button").forEach(el=>{el.disabled=state.busy||!state.loaded;});
  $("copyPage").disabled=state.busy||!state.loaded||!state.page;
  $("deletePage").disabled=state.busy||!state.loaded||!state.page;
  $("pageList").disabled=state.busy||!state.loaded||!state.pages.length;
}
function selectTab(kind){
  state.tab=kind;
  $("studySection").hidden=kind!=="study";
  $("gpaSection").hidden=kind!=="gpa";
  $("studyTab").classList.toggle("active",kind==="study");
  $("gpaTab").classList.toggle("active",kind==="gpa");
  $("studyTab").setAttribute("aria-selected",String(kind==="study"));
  $("gpaTab").setAttribute("aria-selected",String(kind==="gpa"));
  $("mainTitle").textContent=kind==="study"?"جدول متابعة الأعمال الفصلية":"حاسبة المعدل الجامعي";
  showStatus();
}
function inputFor(value,placeholder,handler,label){
  const el=document.createElement("input");el.type="text";el.maxLength=70;el.placeholder=placeholder;el.value=value;el.setAttribute("aria-label",label);
  el.addEventListener("input",()=>handler(el.value));return el;
}
function updateDone(){
  let n=0;
  if(state.page)for(const row of state.page.data.subjects)for(const key of ["follow","live","homework"]){
    let v=row[key];while(v){v&=v-1;n++;}
  }
  $("doneCount").textContent=String(n);
}
function circleGroup(row,i,key,count){
  const wrap=document.createElement("div");wrap.className="circle-grid"+(count===3?" small":"");
  const names={follow:"المتابعة",live:"المحاضرة المباشرة",homework:"الواجب"};
  for(let k=0;k<count;k++){
    const el=document.createElement("button");el.type="button";
    const base="circle"+((key==="homework"||(key==="follow"&&k>=14))?" goldring":"");
    el.setAttribute("aria-label",names[key]+" "+(k+1)+" للمادة "+(i+1));
    function draw(){const checked=Boolean(row[key]&(1<<k));el.className=base+(checked?" complete":"");el.textContent=checked?"✓":String(k+1);el.setAttribute("aria-pressed",String(checked));}
    draw();el.addEventListener("click",()=>{row[key]^=(1<<k);draw();updateDone();changed("study");});
    wrap.append(el);
  }
  return wrap;
}
function renderStudy(){
  updateList();$("studyEditor").hidden=!state.page;
  if(!state.page){enableControls();return;}
  const page=state.page,data=page.data;
  $("pageTitle").value=page.title;$("studentName").value=data.name;$("studentMajor").value=data.major;$("studentLevel").value=data.level;
  const body=$("studyBody");body.replaceChildren();
  data.subjects.forEach((row,i)=>{
    const tr=document.createElement("tr");
    const name=document.createElement("td");
    name.append(inputFor(row.name,"المادة "+(i+1),v=>{row.name=v;changed("study");},"اسم المادة "+(i+1)));
    tr.append(name);
    const details=document.createElement("td"),fields=document.createElement("div");fields.className="cell-fields";
    fields.append(inputFor(row.lecture,"المحاضرة",v=>{row.lecture=v;changed("study");},"محاضرة المادة "+(i+1)),
      inputFor(row.discussion,"المناقشة",v=>{row.discussion=v;changed("study");},"مناقشة المادة "+(i+1)));
    details.append(fields);tr.append(details);
    for(const [key,count] of [["follow",28],["live",3],["homework",3]]){
      const td=document.createElement("td");td.append(circleGroup(row,i,key,count));tr.append(td);
    }
    body.append(tr);
  });
  updateDone();enableControls();
}
async function readPage(id){
  const r=await api("page",{id});state.page=r.page;resetChannel("study");renderStudy();
}
function renderGpa(){
  const body=$("gpaBody");body.replaceChildren();
  const names=["الأول","الثاني","الثالث","الرابع"];
  state.gpa.terms.forEach((term,i)=>{
    const tr=document.createElement("tr");const name=document.createElement("td");name.textContent=names[i];tr.append(name);
    for(const key of ["gpa","hours"]){
      const td=document.createElement("td"),el=document.createElement("input");el.type="text";el.inputMode=key==="gpa"?"decimal":"numeric";el.maxLength=key==="gpa"?8:3;el.placeholder=key==="gpa"?"0.00":"—";
      el.value=term[key];el.setAttribute("aria-label",(key==="gpa"?"معدل الفصل ":"ساعات الفصل ")+names[i]);
      const valid=()=>{const ok=termValid(term)[key==="gpa"?"grade":"hours"];el.classList.toggle("invalid",!ok);el.setAttribute("aria-invalid",String(!ok));};
      valid();el.addEventListener("input",()=>{term[key]=normalizeNum(el.value);if(el.value!==term[key])el.value=term[key];valid();showGpaResult(calculate(state.gpa.terms));changed("gpa");});
      td.append(el);tr.append(td);
    }
    const cumulative=document.createElement("td");cumulative.className="cumulative";cumulative.id="cumulative"+i;cumulative.textContent="—";tr.append(cumulative);body.append(tr);
  });
  showGpaResult(calculate(state.gpa.terms));
}
async function withBusy(fn){
  if(state.busy||!state.loaded)return;
  state.busy=true;enableControls();
  try{await flushAll();await fn();}
  catch(err){status(err.message||"تعذر تنفيذ الطلب.",true,dirty(state.tab),err.status===401||err.status===409);}
  finally{state.busy=false;enableControls();updateList();refreshClosing();}
}
function confirmAction(message){
  if(tg?.showConfirm && tg.isVersionAtLeast?.("6.2")){
    return new Promise(resolve=>{try{tg.showConfirm(message,resolve);}catch(_){resolve(window.confirm(message));}});
  }
  return Promise.resolve(window.confirm(message));
}
async function createPage(){
  const r=await api("create",{});state.pages=r.pages;state.page=r.page;resetChannel("study");renderStudy();
}
$("studyTab").addEventListener("click",()=>withBusy(async()=>{if(!state.page&&!state.pages.length)await createPage();else if(!state.page)await readPage(state.pages[0].id);selectTab("study");}));
$("gpaTab").addEventListener("click",()=>withBusy(async()=>selectTab("gpa")));
$("pageList").addEventListener("change",e=>{const id=e.target.value;if(id&&id!==state.page?.id)withBusy(async()=>{await readPage(id);showStatus();});});
$("newPage").addEventListener("click",()=>withBusy(async()=>{await createPage();showStatus();}));
$("copyPage").addEventListener("click",()=>withBusy(async()=>{
  if(!state.page)return;const r=await api("copy",{id:state.page.id,revision:state.page.revision});
  state.pages=r.pages;state.page=r.page;resetChannel("study");renderStudy();status("✓ تم إنشاء نسخة مستقلة وحفظها.");
}));
$("deletePage").addEventListener("click",()=>withBusy(async()=>{
  if(!state.page||!await confirmAction("هل تريد حذف هذا الجدول نهائيًا؟"))return;
  const r=await api("delete",{id:state.page.id,revision:state.page.revision});
  state.pages=r.pages;state.page=null;resetChannel("study");
  if(state.pages.length)await readPage(state.pages[0].id);else renderStudy();
  status("تم حذف الجدول.");
}));
for(const [id,key] of [["studentName","name"],["studentMajor","major"],["studentLevel","level"]]){
  $(id).addEventListener("input",()=>{if(state.page){state.page.data[key]=$(id).value;changed("study");}});
}
$("pageTitle").addEventListener("input",()=>{if(state.page){state.page.title=$("pageTitle").value;changed("study");}});
function documentBody(kind){return kind==="study"?{kind,id:state.page?.id}:{kind};}
async function preview(kind){
  if(kind==="study"&&!state.page)return;
  const blob=await api("preview",documentBody(kind),true);
  if(previewUrl)URL.revokeObjectURL(previewUrl);previewUrl=URL.createObjectURL(blob);
  $("snapshot").src=previewUrl;
  if(typeof $("imageDialog").showModal==="function")$("imageDialog").showModal();else $("imageDialog").setAttribute("open","");
}
async function exportDoc(kind){
  if(kind==="study"&&!state.page)return;
  status("جاري إرسال الصورة إلى محادثتك الخاصة…");
  await api("export",documentBody(kind));status("✓ أُرسلت الصورة إلى محادثتك الخاصة مع البوت.");
}
for(const kind of ["study","gpa"]){
  $(kind+"Preview").addEventListener("click",()=>withBusy(()=>preview(kind)));
  $(kind+"Export").addEventListener("click",()=>withBusy(()=>exportDoc(kind)));
}
$("closeImage").addEventListener("click",()=>{if(typeof $("imageDialog").close==="function")$("imageDialog").close();else $("imageDialog").removeAttribute("open");});
$("imageDialog").addEventListener("close",()=>{if(previewUrl){URL.revokeObjectURL(previewUrl);previewUrl=null;$("snapshot").removeAttribute("src");}});
$("retry").addEventListener("click",()=>{const c=channels[state.tab];if(c.error?.status!==409&&c.error?.status!==401){c.error=null;flush(state.tab).catch(()=>{});}});
$("reload").addEventListener("click",async()=>{if(await confirmAction("إعادة فتح الصفحة ستتجاهل التعديلات غير المحفوظة. هل تريد المتابعة؟"))location.reload();});
document.addEventListener("visibilitychange",()=>{if(document.visibilityState==="hidden"&&state.loaded)flushAll().catch(()=>{});});
async function boot(){
  enableControls();
  try{tg?.ready?.();tg?.expand?.();tg?.setHeaderColor?.("#142f4c");tg?.setBackgroundColor?.("#142f4c");}catch(_){}
  if(!initData){$("loadState").textContent="افتح هذه الصفحة من زر الخدمات الطلابية داخل المحادثة الخاصة مع البوت على تيليجرام.";return;}
  try{
    const r=await api("load",{});state.pages=r.pages;state.gpa=r.gpa;
    renderGpa();resetChannel("gpa");
    if(state.tab==="study"){
      const preferred=params.get("page");const target=state.pages.find(p=>p.id===preferred)||state.pages[0];
      if(target)await readPage(target.id);
      else if(preferred){$("loadState").textContent="الجدول غير متاح.";return;}
      else await createPage();
    }else renderStudy();
    state.loaded=true;$("loadState").hidden=true;$("saveBar").hidden=false;selectTab(state.tab);enableControls();
  }catch(err){$("loadState").textContent=err.message||"تعذر فتح الصفحة. افتحها من البوت مرة أخرى.";}
}
boot();
})();
