/* Actual notebook client against real authenticated test API; simulated DOM. */
"use strict";
const fs=require("node:fs"),assert=require("node:assert/strict"),{base,auth}=JSON.parse(process.argv[2]);
class El{
  constructor(){this.children=[];this.events={};this.value="";this.textContent="";this.hidden=false;this.disabled=false;this.dataset={};this.classList={toggle(){}};this.parentElement={classList:{toggle(){}}};}
  addEventListener(k,f){(this.events[k]??=[]).push(f);}
  dispatch(k){for(const f of this.events[k]||[])f({target:this});}
  append(e){this.children.push(e);}
  replaceChildren(){this.children=[];}
  focus(){}
  showModal(){this.open=true;}
  close(){this.open=false;this.dispatch("close");}
  removeAttribute(){}
}
const ids={};for(const m of fs.readFileSync("notes_ui.html","utf8").matchAll(/\bid="([^"]+)"/g))ids[m[1]]=new El();
const $=id=>ids[id];$("loading").hidden=false;
global.document={getElementById:$,createElement:()=>new El(),querySelectorAll:()=>Object.values(ids),addEventListener(){}};
global.window={Telegram:{WebApp:{initData:auth,ready(){},expand(){},enableClosingConfirmation(){},disableClosingConfirmation(){},isVersionAtLeast(){return true},showConfirm(_,cb){cb(true);}}},confirm:()=>true};
global.location={reload(){}};
const realFetch=global.fetch;global.fetch=(path,opts)=>realFetch(base+path,opts);
const wait=async f=>{const t=Date.now();while(!f()){if(Date.now()-t>12000)throw Error("Timed out: "+$("status").textContent);await new Promise(r=>setTimeout(r,25));}};
const input=(id,s,evt="input")=>{$(id).value=s;$(id).dispatch(evt);};
const api=async(action,payload={})=>{const r=await global.fetch("/api/notes/"+action,{method:"POST",headers:{"Content-Type":"application/json","X-Telegram-Init-Data":auth},body:JSON.stringify(payload)});assert(r.ok,await r.clone().text());return r.json();};
(async()=>{
  require("./notes_ui.js");
  await wait(()=>$("loading").hidden);
  $("create").dispatch("click");await wait(()=>$("capacity").textContent==="1 / 100"&&!$("create").disabled);
  const first=$("pages").value;
  input("title","دفتر الاختبار");input("body","🌟".repeat(1001));assert.equal(Array.from($("body").value).length,1000);assert.equal($("count").textContent,"1000 / 1000");
  input("body","ملاحظات محفوظة\nHello");input("color","green","change");input("size","large","change");
  await wait(()=>$("status").textContent==="✓ تم الحفظ");
  let result=await api("load");assert.equal(result.page.body,"ملاحظات محفوظة\nHello");assert.equal(result.page.color,"green");
  $("copy").dispatch("click");await wait(()=>$("capacity").textContent==="2 / 100"&&!$("copy").disabled);
  const second=$("pages").value;assert.notEqual(first,second);input("body","نسخة مختلفة");await wait(()=>$("status").textContent==="✓ تم الحفظ");
  $("prev").dispatch("click");await wait(()=>$("pages").value===first);assert.equal($("body").value,"ملاحظات محفوظة\nHello");
  $("next").dispatch("click");await wait(()=>$("pages").value===second);assert.equal($("body").value,"نسخة مختلفة");
  input("search","Hello");await wait(()=>$("pages").children.some(e=>e.value===first)&&!$("pages").children.some(e=>e.value===second));
  input("search","");$("delete").dispatch("click");await wait(()=>$("capacity").textContent==="1 / 100");
  assert.equal($("pages").value,first);
  console.log("PASS actual notebook JS, 1000 Unicode limit, autosave, duplicate, previous/next, body search and deletion with real authenticated API");
})().catch(e=>{console.error(e);process.exitCode=1;});
