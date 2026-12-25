/* Local DOM/event smoke test with actual Mini App JavaScript and real test HTTP API.
   Not a visual browser or real Telegram client. */
"use strict";
const fs=require("node:fs"),assert=require("node:assert/strict");
const {base,auth}=JSON.parse(process.argv[2]);
const nodes=[];
class El{
  constructor(tag){this.tagName=tag.toUpperCase();this.children=[];this.attributes={};this.events={};this.value="";this.textContent="";this.className="";this.hidden=false;this.disabled=false;this.id="";nodes.push(this);}
  set classList(v){}
  get classList(){return {toggle:(cls,force)=>{const s=new Set(this.className.split(/\s+/).filter(Boolean));const on=force===undefined?!s.has(cls):force;on?s.add(cls):s.delete(cls);this.className=[...s].join(" ");return on;}}}
  append(...els){this.children.push(...els);els.forEach(e=>e.parent=this);}
  replaceChildren(...els){this.children.forEach(e=>e.parent=null);this.children=[];this.append(...els);}
  setAttribute(k,v){this.attributes[k]=String(v);}
  getAttribute(k){return this.attributes[k]??null;}
  removeAttribute(k){delete this.attributes[k];}
  addEventListener(k,fn){(this.events[k]??=[]).push(fn);}
  dispatch(k){for(const fn of this.events[k]||[])fn({target:this});}
  showModal(){this.open=true;}
  close(){this.open=false;this.dispatch("close");}
}
const html=fs.readFileSync("student_ui.html","utf8");
const staticRoot=new El("main");
for(const m of html.matchAll(/<([a-zA-Z0-9]+)[^>]*\bid="([^"]+)"[^>]*>/g)){
  const el=new El(m[1]);el.id=m[2];el.hidden=/\bhidden\b/.test(m[0]);staticRoot.append(el);
}
function current(root=staticRoot){return [root,...root.children.flatMap(e=>current(e))];}
const doc={getElementById:id=>current().find(e=>e.id===id)||null,createElement:tag=>new El(tag),
  querySelectorAll:()=>current().filter(e=>["INPUT","BUTTON","SELECT"].includes(e.tagName)),
  addEventListener(){},visibilityState:"visible"};
globalThis.document=doc;
globalThis.location={search:"?tab=study",reload(){throw Error("unexpected reload");}};
globalThis.window={Telegram:{WebApp:{initData:auth,ready(){},expand(){},setHeaderColor(){},setBackgroundColor(){},enableClosingConfirmation(){},disableClosingConfirmation(){},isVersionAtLeast(){return true},showConfirm(_,cb){cb(true);}}},confirm:()=>true};
const realFetch=globalThis.fetch;
globalThis.fetch=(url,opts)=>realFetch(base+url,opts);
const $=id=>doc.getElementById(id);
const byLabel=label=>current().find(e=>e.getAttribute("aria-label")===label);
const fill=(el,v)=>{assert(el);el.value=v;el.dispatch("input");};
const wait=async(fn,limit=12000)=>{const start=Date.now();while(!fn()){if(Date.now()-start>limit)throw Error("timeout: "+$("status").textContent+" | "+$("loadState").textContent);await new Promise(r=>setTimeout(r,25));}};
const api=async(action,body={})=>{const r=await globalThis.fetch("/api/student/"+action,{method:"POST",headers:{"Content-Type":"application/json","X-Telegram-Init-Data":auth},body:JSON.stringify(body)});assert(r.ok,await r.clone().text());return r.json();};
(async()=>{
  require("./student_ui.js");
  await wait(()=>$("loadState").hidden&&$("studentName").value==="محمد");
  assert.equal(current($("studyBody")).filter(e=>e.className.split(" ").includes("circle")).length,204);
  fill($("studentName"),"طالب تجريبي");fill(byLabel("اسم المادة 2"),"مهارات الحاسب");byLabel("المتابعة 1 للمادة 2").dispatch("click");
  await wait(()=>$("status").textContent==="✓ تم الحفظ");
  let pid=$("pageList").value;let page=(await api("page",{id:pid})).page;
  assert.equal(page.data.name,"طالب تجريبي");assert.equal(page.data.subjects[1].name,"مهارات الحاسب");assert.equal(page.data.subjects[1].follow,1);
  $("copyPage").dispatch("click");await wait(()=>$("pageTitle").value==="جدول محفوظ - نسخة");
  let duplicate=$("pageList").value;assert.notEqual(duplicate,pid);assert.equal((await api("page",{id:duplicate})).page.data.name,"طالب تجريبي");
  $("deletePage").dispatch("click");await wait(()=>$("pageList").value===pid);
  $("gpaTab").dispatch("click");await wait(()=>!$("gpaSection").hidden);
  assert.equal(current($("termPanels")).filter(e=>e.tagName==="TR").length,28);
  function course(term,i,name,h,score){
    const suffix=" "+i+" للفصل "+term;
    fill(byLabel("اسم المادة"+suffix),name);fill(byLabel("ساعات المادة"+suffix),h);fill(byLabel("درجة المادة"+suffix),score);
  }
  course("الأول",1,"محاسبة","3","95");course("الأول",2,"إدارة","2","80");course("الأول",3,"حاسب","1","59");
  assert.equal($("finalGpa").textContent,"4.00");
  $("termTab1").dispatch("click");
  course("الثاني",1,"رياضيات","3","90");course("الثاني",2,"إحصاء","1","85");
  assert.equal($("finalGpa").textContent,"4.28");assert.equal($("totalHours").textContent,"10");
  await wait(()=>$("status").textContent==="✓ تم الحفظ");
  let gpa=(await api("load")).gpa;assert.equal(gpa.result.final,"4.28");assert.equal(gpa.terms[0].courses[0].name,"محاسبة");
  $("termTab0").dispatch("click");
  fill(byLabel("درجة المادة 1 للفصل الأول"),"101");await wait(()=>$("status").textContent.includes("تحقق من المعدل"));
  assert.equal((await api("load")).gpa.result.final,"4.28");
  fill(byLabel("درجة المادة 1 للفصل الأول"),"95");await wait(()=>$("status").textContent==="✓ تم الحفظ");
  $("gpaPreview").dispatch("click");await wait(()=>$("imageDialog").open);$("closeImage").dispatch("click");
  $("gpaExport").dispatch("click");await wait(()=>$("status").textContent.includes("أُرسلت الصورة"));
  console.log("PASS Mini App client events, 204 circles, real HTTP autosave, independent duplicate, linked GPA, validation, preview and export request");
})().catch(e=>{console.error(e);process.exitCode=1;});
