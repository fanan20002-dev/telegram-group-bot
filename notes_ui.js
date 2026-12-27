"use strict";
(()=>{
const $=id=>document.getElementById(id),tg=window.Telegram?.WebApp,auth=tg?.initData||"";
let pages=[],page=null,version=0,saved=0,timer=null,inflight=null,busy=false,loaded=false,error=null,searchTimer=null,searchSeq=0,matches=null,previewUrl=null;
class ApiError extends Error{constructor(status,message){super(message);this.status=status;}}
async function api(action,body={},image=false){
  let r;
  try{r=await fetch("/api/notes/"+action,{method:"POST",credentials:"omit",cache:"no-store",headers:{"Content-Type":"application/json","X-Telegram-Init-Data":auth},body:JSON.stringify(body),keepalive:action==="save"});}
  catch(_){throw new ApiError(0,"لم يتم الاتصال. تعديلاتك الأخيرة بانتظار الحفظ.");}
  if(!r.ok){let d={};try{d=await r.json();}catch(_){}throw new ApiError(r.status,d.error||"تعذر تنفيذ الطلب.");}
  return image?await r.blob():await r.json();
}
function status(text,err=false){$("status").textContent=text;$("status").parentElement.classList.toggle("error",err);$("retry").hidden=!error||[401,409].includes(error.status);$("reload").hidden=!error||![401,409].includes(error.status);}
function showStatus(){if(error)status(error.message,true);else if(version!==saved||inflight)status("جاري الحفظ تلقائيًا…");else status("✓ تم الحفظ");try{if(version!==saved)tg?.enableClosingConfirmation?.();else tg?.disableClosingConfirmation?.();}catch(_){}}
function disable(){
  document.querySelectorAll("main button,main input,main select,main textarea").forEach(e=>{e.disabled=busy||!loaded;});
  const i=pages.findIndex(p=>p.id===page?.id);
  $("create").disabled=busy||!loaded||pages.length>=100;$("copy").disabled=busy||!page||pages.length>=100;
  $("prev").disabled=busy||i<=0;$("next").disabled=busy||i<0||i>=pages.length-1;
}
function dateString(t){try{return new Intl.DateTimeFormat("ar-SA-u-ca-gregory",{dateStyle:"short",timeStyle:"short",hourCycle:"h23",timeZone:"Asia/Riyadh"}).format(new Date(t*1000));}catch(_){return "";}}
function list(){
  const select=$("pages");select.replaceChildren();
  const visible=matches===null?pages:pages.filter(p=>matches.has(p.id));
  if(!visible.length){const o=document.createElement("option");o.textContent=pages.length?"لا توجد نتائج":"لا توجد صفحات";o.value="";select.append(o);}
  else if(!visible.some(p=>p.id===page?.id)){const o=document.createElement("option");o.textContent="اختر نتيجة البحث";o.value="";select.append(o);}
  for(const p of visible){const o=document.createElement("option");o.value=p.id;o.textContent=(pages.findIndex(x=>x.id===p.id)+1)+". "+p.title;select.append(o);}
  select.value=visible.some(p=>p.id===page?.id)?page.id:"";
  $("capacity").textContent=pages.length+" / 100";
  $("pageNo").textContent=(pages.findIndex(p=>p.id===page?.id)+1)+" / "+pages.length;
}
function counter(){const length=Array.from(page?.body||"").length;$("count").textContent=length+" / 1000";$("limit").hidden=length<1000;}
function format(){$("body").dataset.color=page.color;$("body").dataset.size=page.size;}
function dates(){$("date").textContent=page?"آخر تعديل: "+dateString(page.modified):"";$("date").title=page?"أُنشئت: "+dateString(page.created):"";}
function render(){
  $("editor").hidden=!page;$("navigation").hidden=!page;$("empty").hidden=!!page;
  if(page){$("title").value=page.title;$("body").value=page.body;$("color").value=page.color;$("size").value=page.size;format();counter();dates();}
  list();disable();
}
function replace(data){page=data.page;pages=data.pages;version=saved=0;error=null;render();showStatus();}
function changed(){version++;if(![401,409].includes(error?.status))error=null;clearTimeout(timer);timer=setTimeout(()=>flush().catch(()=>{}),450);showStatus();}
async function saveLoop(){
  while(version!==saved&&page){
    if([401,409].includes(error?.status))throw error;
    const v=version,snapshot={...page};
    try{
      const r=await api("save",snapshot);page.revision=r.page.revision;page.modified=r.page.modified;pages=r.pages;saved=v;error=null;
      if(version===v){page.title=r.page.title;page.body=r.page.body;/* Avoid resetting active cursor. */dates();list();}
    }catch(e){error=e;throw e;}
  }
}
async function flush(){
  clearTimeout(timer);if(inflight)return inflight;if(version===saved)return;
  inflight=saveLoop();showStatus();try{await inflight;}finally{inflight=null;showStatus();}
}
function resetSearch(){clearTimeout(searchTimer);searchSeq++;matches=null;$("search").value="";}
async function operation(fn){
  if(!loaded||busy)return;busy=true;disable();
  try{await flush();await fn();}
  catch(e){error=e;status(e.message||"تعذر تنفيذ الطلب.",true);}
  finally{busy=false;disable();}
}
async function open(pid){if(pid&&pid!==page?.id)await operation(async()=>{replace(await api("open",{id:pid}));});}
function confirmDelete(){if(tg?.showConfirm&&tg.isVersionAtLeast?.("6.2"))return new Promise(r=>tg.showConfirm("هل تريد حذف هذه الصفحة نهائيًا؟",r));return Promise.resolve(window.confirm("هل تريد حذف هذه الصفحة نهائيًا؟"));}
$("create").addEventListener("click",()=>operation(async()=>{resetSearch();replace(await api("create"));$("title").focus();}));
$("copy").addEventListener("click",()=>operation(async()=>{resetSearch();replace(await api("copy",{id:page.id,revision:page.revision}));}));
$("delete").addEventListener("click",()=>operation(async()=>{if(await confirmDelete()){resetSearch();replace(await api("delete",{id:page.id,revision:page.revision}));}}));
$("prev").addEventListener("click",()=>open(pages[pages.findIndex(p=>p.id===page?.id)-1]?.id));
$("next").addEventListener("click",()=>open(pages[pages.findIndex(p=>p.id===page?.id)+1]?.id));
$("pages").addEventListener("change",()=>open($("pages").value));
$("title").addEventListener("input",()=>{if(page){page.title=$("title").value;changed();}});
$("body").addEventListener("input",()=>{if(!page)return;const s=Array.from($("body").value);if(s.length>1000)$("body").value=s.slice(0,1000).join("");page.body=$("body").value;counter();changed();});
for(const k of ["color","size"]){$(k).addEventListener("change",()=>{if(page){page[k]=$(k).value;format();changed();}});}
$("search").addEventListener("input",()=>{
  const seq=++searchSeq;clearTimeout(searchTimer);
  if(!$("search").value.trim()){matches=null;list();return;}
  searchTimer=setTimeout(async()=>{try{await flush();const r=await api("search",{query:$("search").value});if(seq===searchSeq){matches=new Set(r.matches);list();}}catch(e){if(seq===searchSeq)status(e.message,true);}},300);
});
$("preview").addEventListener("click",()=>operation(async()=>{const b=await api("preview",{id:page.id,revision:page.revision,format:"png"},true);if(previewUrl)URL.revokeObjectURL(previewUrl);previewUrl=URL.createObjectURL(b);$("image").src=previewUrl;$("dialog").showModal();showStatus();}));
for(const fmt of ["png","pdf"]){$(fmt).addEventListener("click",()=>operation(async()=>{status("جاري إعداد الملف وإرساله إلى الخاص…");await api("export",{id:page.id,revision:page.revision,format:fmt});status("✓ أُرسل الملف إلى محادثتك الخاصة مع البوت.");}));}
$("close").addEventListener("click",()=>$("dialog").close());
$("dialog").addEventListener("close",()=>{if(previewUrl){URL.revokeObjectURL(previewUrl);previewUrl=null;$("image").removeAttribute("src");}});
$("retry").addEventListener("click",()=>{error=null;flush().catch(()=>{});});
$("reload").addEventListener("click",()=>{if(window.confirm("إعادة التحميل تتجاهل التعديلات غير المحفوظة. هل تريد المتابعة؟"))location.reload();});
document.addEventListener("visibilitychange",()=>{if(document.visibilityState==="hidden"&&loaded)flush().catch(()=>{});});
window.AppsNavigation?.beforeLeave(async()=>{
  if($("dialog").open){$("dialog").close();return false;}
  if(busy)return false;
  try{await flush();return version===saved;}
  catch(e){status(e.message||"تعذر حفظ الملاحظة. حاول الحفظ قبل الرجوع.",true);return false;}
});
async function boot(){
  try{tg?.ready?.();tg?.expand?.();tg?.setHeaderColor?.("#0b3434");tg?.setBackgroundColor?.("#0b3434");tg?.setBottomBarColor?.("#0b3434");}catch(_){}
  if(!auth){$("loading").textContent="افتح دفتر ملاحظاتي من محادثتك الخاصة مع البوت على تيليجرام.";return;}
  try{const r=await api("load");loaded=true;$("loading").hidden=true;$("content").hidden=false;replace(r);}
  catch(e){$("loading").textContent=e.message||"تعذر فتح الدفتر.";}
}boot();
})();
