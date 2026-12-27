/* Test actual Mini App JavaScript and user navigation with a local DOM stub. */
'use strict';
const assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const realDate=Date;
let stamp=Date.parse('2026-12-27T23:59:00+03:00');
class TestDate extends Date{
 constructor(...args){super(...(args.length?args:[stamp]));}
 static now(){return stamp;}
}
const elements=new Map(),calls=[];
const doc={
 getElementById(id){
  if(!elements.has(id))elements.set(id,{getAnimations:()=>[]});
  return elements.get(id);
 },
 querySelectorAll(){return [];},
 addEventListener(){},
};
let failData=false;
const data={
 cities:{riyadh:['الرياض',[['الفجر','٥:٠٠']]]},readings:[['الأولى'],['الثانية']],
};
async function fetch(path){
 calls.push(path);
 if(path==='/apps/data.json'){
  if(failData){failData=false;return {ok:false};}
  return {ok:true,json:async()=>data};
 }
 return {ok:true,json:async()=>path==='/apps/stats.json'?{users:1,groups:1}:{news:[]}};
}
const ctx={window:{scrollTo(){}},document:doc,Date:TestDate,Intl,fetch,AbortSignal,setInterval(){},queueMicrotask};
const run=code=>vm.runInContext(code,ctx);
vm.createContext(ctx);
run(fs.readFileSync('hub.js','utf8'));
const dataCalls=()=>calls.filter(x=>x==='/apps/data.json').length;
const statsCalls=()=>calls.filter(x=>x==='/apps/stats.json').length;
(async()=>{
 await Promise.all([run('openApp(2)'),run('openApp(3)')]);
 assert.equal(doc.getElementById('text').textContent,'الثانية');
 assert.equal(dataCalls(),1);
 const sample=new Date(stamp);
 assert.equal(run('saudiTime(new Date())'),sample.toLocaleTimeString('ar-SA-u-nu-arab',{timeZone:'Asia/Riyadh',hourCycle:'h12',hour:'numeric',minute:'2-digit',second:'2-digit'}));
 assert.equal(run('fmt(new Date(), {}, "sv-SE")'),'2026-12-27');
 stamp+=2*60000;
 failData=true;
 await run('openApp(2)');
 assert.equal(dataCalls(),2);
 await run('openApp(2)');
 assert.equal(dataCalls(),3);
 assert.equal(doc.getElementById('text').textContent,'الأولى');
 const prior=statsCalls();
 await run('refreshStats()');
 assert.equal(statsCalls(),prior);
 run('home()');
 await new Promise(r=>setImmediate(r));
 assert.equal(statsCalls(),prior+1);
 await run('refreshStats()');
 assert.equal(statsCalls(),prior+1);
 assert.equal(run('fmt(new Date(), {}, "sv-SE")'),'2026-12-28');
 console.log('PASS hub navigation: one shared daily fetch, rollover, retry, Saudi clock parity, stats only on home');
})().catch(e=>{console.error(e);process.exitCode=1;});
