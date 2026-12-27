const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict')
const dom=new Map(),listeners={},calls=[],draws=[]
function el(id){
 if(!dom.has(id))dom.set(id,{id,textContent:'',hidden:false,value:'',open:false,
   classList:{toggle(){}},addEventListener(){},setAttribute(){},showModal(){this.open=true},close(){this.open=false}})
 return dom.get(id)
}
Object.defineProperty(el('yards'),'innerHTML',{get(){return this.html},set(v){this.html=v}})
Object.defineProperty(el('panel'),'innerHTML',{get(){return this.html},set(v){this.html=v}})
const document={hidden:false,getElementById:el,querySelectorAll:()=>[],addEventListener(k,f){listeners[k]=f}}
let frame,holdPoll,releasePoll;const time=Math.floor(Date.now()/1000);
let state={now:time,me:{name:'خالد',serial:'0042'},coins:500,estate:{offers:[],contracts:[],qualification:{build:50,produce:40,eligible:false,buildings:[],products:[]}},yard:1,yards:2,yardPrice:50000,progress:{index:0,peak:500,stages:[{target:500,title:'البداية',tip:'ازرع'},{target:1500,title:'الحصاد',tip:'وسّع'}]},playerCount:4,shareUrl:"https://t.me/test_bot?start=lounge_f_100_0123456789abcdef0123456789abcdef",phase:'day',untilNight:900,worldEnds:time+900,worldCycle:42,work:1200,reset:time+7200,
 animals:[{id:'testhen',type:'hen',ready:time-2,inside:true}],stock:{feed:4,wheat:3},buildings:{barn:1,land:1,well:1},jobs:{},
 field:4,plots:[],barn:6,stockSpace:24,door:true,project:{done:true},listing:[],debts:[],locked:[],neighbors:[],ledger:[],mail:[],prices:{}}
const x=vm.createContext({window:{addEventListener(){},Telegram:{WebApp:{initData:'verified',initDataUnsafe:{start_param:'f_100_0123456789abcdef0123456789abcdef'},ready(){},expand(){},setHeaderColor(){}}}},
 FarmScene:null,document,localStorage:{},AbortSignal,URLSearchParams,location:{search:''},
 requestAnimationFrame(f){frame=f;return 1},setTimeout(){return 1},clearTimeout(){},setInterval(){},
 fetch:async(url,opt)=>{
  const b=JSON.parse(opt.body);calls.push(b)
  if(b.action==='farm_leaderboard')return {ok:true,json:async()=>({farmLeaderboard:[{rank:1,name:'<مزارع>',coins:760}]})};
  if(b.action==='farm_state'&&holdPoll){
    holdPoll=false;
    await new Promise(resolve=>{releasePoll=resolve});
  }
  if(b.action==='farm_state'&&b.yard===2)state={...state,yard:2};
  if(b.action==='farm_herd')state={...state,animals:state.animals.map(x=>({...x,inside:true}))};
  if(b.action==='farm_door')state={...state,door:b.closed};
  if(b.action==='farm_release'&&state.phase==='night')return {ok:false,status:403,json:async()=>({error:'انتظر النهار قبل إخراج القطيع.'})};
  if(b.action==='farm_plant')state={...state,plots:[{id:'plot1',slot:b.slot,item:b.crop,end:time+90}]}
  if(b.action==='farm_harvest')state={...state,plots:[]}
  return {ok:true,json:async()=>({farmState:state})}
 }})
x.window.FarmScene={draw(...args){draws.push(args)}}
vm.runInContext(fs.readFileSync(process.env.FARM_CLIENT_SOURCE||'farm.js','utf8'),x)
const idle=()=>new Promise(r=>setImmediate(r))
;(async()=>{
 await idle();assert.equal(el('who').textContent,'خالد');assert.equal(el('serial').textContent,'٠٠٤٢')
 assert.equal(el('gamePlayerCount').textContent,'عدد اللاعبين: ٤');
 assert.ok(el('nightLeft').textContent.includes('الليل بعد'));
 assert.equal(el('shareFarm').hidden,false);el('shareFarm').onclick();
 assert.ok(el('modalContent').innerHTML.includes('https://t.me/share/url?'));
 assert.ok(el('modalContent').innerHTML.includes('يفتح مزرعته بحسابه'));el('closeModal').onclick();
 assert.equal(el('app').hidden,false);assert.equal(calls[0].action,'farm_state');
 assert.equal(calls[0].group,'f_100_0123456789abcdef0123456789abcdef')
 frame(65);assert.equal(draws.length,1)
 const tap=(a,extras={})=>listeners.click({target:{closest:()=>({disabled:false,dataset:{act:a,...extras}})}})
 assert.equal(el('stageName').textContent,'البداية');assert.ok(el('yards').innerHTML.includes('المزرعة الثانية'));
 assert.ok(el('stageGoal').textContent.includes('باقي'));
 await tap('switch_yard',{yard:'2'});assert.equal(calls.at(-1).yard,2);
 await tap('plant',{crop:'wheat',slot:'2'})
 assert.equal(calls.at(-1).yard,2);
 assert.equal(calls.at(-1).slot,2);assert.equal(calls.at(-1).action,'farm_plant')
 assert.ok(calls.at(-1).op.length>=12)
 assert.ok(el('worldDetails').innerHTML.includes('احصد'))
 await tap('harvest',{id:'plot1'})
 assert.equal(calls.at(-1).action,'farm_harvest')
 state={...state,phase:'night',door:false,animals:state.animals.map(x=>({...x,inside:false}))};
 holdPoll=true;
 const polling=vm.runInContext("call('state',{},true)",x);
 await idle();assert.equal(typeof releasePoll,'function');
 const herd=tap('herd');
 await idle();
 assert.notEqual(calls.at(-1).action,'farm_herd');
 releasePoll();await polling;await herd;
 assert.equal(calls.at(-1).action,'farm_herd','a tap during polling must execute after polling');
 assert.ok(el('herdSummary').textContent.includes('١ من ١'));
 assert.ok(el('nightLeft').textContent.includes('النهار بعد'));
 assert.ok(el('herdFeedback').textContent.includes('إغلاق الباب'));
 await tap('door');
 assert.equal(calls.at(-1).action,'farm_door');
 assert.equal(calls.at(-1).closed,true);
 assert.ok(el('herdSummary').textContent.includes('مغلق'));
 await tap('release');
 assert.ok(el('herdFeedback').textContent.includes('انتظر النهار'));
 vm.runInContext("gameTab('animals')",x);
 assert.ok(el('panel').innerHTML.includes('داخل الحظيرة'));

 vm.runInContext("gameTab('wallet')",x)
 assert.ok(el('panel').innerHTML.includes('حوّل برقم المزارع'))
 assert.ok(el('panel').innerHTML.includes('ترتيب عملات مزرعتي'))
 await tap('leaderboard');
 assert.equal(calls.at(-1).action,'farm_leaderboard');
 assert.equal(calls.at(-1).op,undefined);
 assert.ok(el('modalContent').innerHTML.includes('&lt;مزارع&gt;'));
 assert.ok(el('modalContent').innerHTML.includes('٧٦٠'));
 assert.equal(vm.runInContext('state.coins',x),500);
 el('closeModal').onclick();
 state={...state,guest:true};
 await vm.runInContext("call('state')",x);
 assert.ok(!el('panel').innerHTML.includes('ترتيب عملات مزرعتي'));
 vm.runInContext("gameTab('market')",x)
 assert.ok(el('panel').innerHTML.includes('سوق القرية'))
 vm.runInContext("gameTab('estates')",x);
 assert.ok(el('panel').innerHTML.includes('أكمل ٥٠٪ في البناء'));
 assert.ok(el('panel').innerHTML.includes('عقود البيع والشراء'));
 console.log('PASS farm UI: permanent number, animated scene, plot selection, harvest, wallet and market')
})().catch(e=>{console.error(e);process.exitCode=1})
