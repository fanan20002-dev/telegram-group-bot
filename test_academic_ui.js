'use strict';
const assert=require('node:assert/strict');
const {readFileSync}=require('node:fs');
const vm=require('node:vm');
class Element {
 constructor(tag){this.tag=tag;this.children=[];this.dataset={};this.attrs={};this.handlers={};this.value='';}
 append(...entries){this.children.push(...entries);}
 replaceChildren(...entries){this.children=entries;}
 addEventListener(name,fn){this.handlers[name]=fn;}
 setAttribute(name,value){this.attrs[name]=value;}
 querySelectorAll(tag){return this.children.flatMap(n=>[...(n.tag===tag?[n]:[]),...(n.querySelectorAll?.(tag)??[])]);}
 get childElementCount(){return this.children.length;}
 get text(){return (this.textContent??'')+this.children.map(n=>n.text).join('');}
 focus(){}
}
class Option extends Element { constructor(text,value){super('option');this.textContent=text;this.value=value;}}
const code=readFileSync(require('node:path').join(__dirname,'academic_ui.js'),'utf8');
const source={id:'distance',label:'التعليم عن بعد',url:'https://www.kfu.edu.sa/calendar',checkedAt:1798310000};
let now=1798314000;
class FakeDate extends Date {static now(){return now*1000;}}
function event(id,title,start,end,url='https://www.kfu.edu.sa/calendar'){
 return {id,source:'distance',title,start,end,startDate:'2026-12-28',endDate:'2026-12-29',url,startTimed:false,endTimed:false};
}
async function test(signed) {
 const elements=Object.fromEntries(['back','events','status','program','filter','retry','sources','footer','freshness','calendar-news'].map(id=>[id,new Element('div')]));
 const document={getElementById:id=>elements[id],createElement:tag=>new Element(tag),createTextNode:text=>({text}),addEventListener(){}};
 const ticks=[];
 const sent=[];
 const subscriptions={};
 const otherSource={...source,id:'general',label:'التقويم الأكاديمي العام'};
 const events=[{...event('point','بداية الدراسة',now-7200,now+30),point:true}, {...event('other','موعد الانتظام',now+3600,now+86400),source:'general'},event('later','تسجيل المقررات',now+3600,now+86400),event('active','نتائج القبول',now-120,now+30),event('past','اختبار قديم',now-3600,now-1,'javascript:alert(1)')];
 const window={location:{hash:''},Telegram:{WebApp:{initData:signed?'fixture':''}}};
 const fetch=async(path,{body})=>{
  assert.equal(path,'/api/academic');
  const p=JSON.parse(body);sent.push(p);
  if(p.action==='set')subscriptions[p.eventId]=p.leads;
  return {ok:true,json:async()=>({ok:true,now,sources:[otherSource,source],news:[{id:'distance',edition:'1449-1',url:source.url}],events,subscriptions,subscriptionsTargets:{later:'start'}})};
 };
 const ctx={document,window,setInterval:(f)=>ticks.push(f),setTimeout,clearTimeout,AbortController,URL,Intl,Date:FakeDate,Option,fetch};
 vm.runInNewContext(code,ctx);
 const idle=()=>new Promise(resolve=>setTimeout(resolve,1));
 await idle();
 const el=elements.events;
 assert.match(elements['calendar-news'].text,/جديد.*التعليم عن بُعد/);
 assert.match(el.text,/تسجيل المقررات/);
 assert.doesNotMatch(el.text,/موعد الانتظام/);
 elements.program.value='general';elements.program.handlers.change();
 assert.match(el.text,/موعد الانتظام/);assert.doesNotMatch(el.text,/تسجيل المقررات/);
 elements.program.value='distance';elements.program.handlers.change();
 assert.match(el.text,/نتائج القبول/);
 assert.match(el.text,/يبدأ بعد/);
 const milestone=el.querySelectorAll('article').find(card=>card.text.includes('بداية الدراسة'));
 assert.match(milestone.text,/الموعد اليوم/);
 assert.doesNotMatch(milestone.text,/النهاية|ينتهي بعد|نبّهني قبل نهاية/);
 assert.doesNotMatch(el.text,/اختبار قديم/);
 assert.equal(sent[0].initData,signed?'fixture':'');
 const action=()=>el.querySelectorAll('button').find(b=>b.attrs['aria-label']==='قبل ٢٤ ساعة — تسجيل المقررات');
 if(signed){
   assert.equal(action().attrs['aria-pressed'],'false');
   action().handlers.click();await idle();
   assert.deepEqual(sent.at(-1),{initData:'fixture',action:'set',eventId:'later',leads:[1440]});
   assert.equal(action().attrs['aria-pressed'],'true');
   action().handlers.click();await idle();
   assert.deepEqual(sent.at(-1).leads,[]);
 }else assert.equal(el.querySelectorAll('button').length,0);
 now+=40;ticks[0]();
 assert.doesNotMatch(el.text,/نتائج القبول/);
 elements.filter.value='ended';elements.filter.handlers.change();
 assert.match(el.text,/نتائج القبول/);
 assert.match(el.text,/اختبار قديم/);
 assert.equal(el.querySelectorAll('a').length,2);
}
test(true).then(()=>test(false)).then(()=>console.log('Academic calendar actual frontend script: countdown, state transition, filter, save/cancel, anonymous read, safe source links PASS'));

