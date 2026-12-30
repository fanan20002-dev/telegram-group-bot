const test=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm')
const dom=new Map(),painted=[]
const classList={toggle(){},add(){},remove(){}}
const shader={addColorStop(){}}
const canvas=new Proxy({}, {get(obj,k){return obj[k]??((...a)=>{painted.push(k);if(k==='createRadialGradient'||k==='createLinearGradient')return shader})}})
function node(id){
 return {id,textContent:'',value:'',dataset:{},classList,hidden:false,disabled:false,children:[],
 setAttribute(){},replaceChildren(...children){this.children=children},
 getContext(){return canvas},getBoundingClientRect(){return {left:0,top:0,width:380,height:500}}, showModal(){this.open=true},close(){this.open=false},focus(){}}
}
function el(id){if(!dom.has(id))dom.set(id,node(id));return dom.get(id)}
const actionButtons=['computer','human','join','invite','cancel','pause','resume','resign','replay'].map(x=>{el(x).dataset.action=x;return el(x)})
const document={body:{classList},hidden:false,getElementById:el,createElement:node,querySelectorAll:()=>actionButtons,addEventListener(){}}
let now=1000,jobs=[],hits=[],seenChat=false,stalled=false,stalledSignal,releaseRead;
let fixture={room:'mock',phase:'lobby',playerCount:0,rev:1,shotSeq:0,host:true,member:true,mode:null,count:1,myName:'خالد',otherName:'',turn:true,turnName:'خالد',ballInHand:true,breaking:true,balls:[[0,140,210],[2,510,210],[8,615,210]],left:90,note:'اختر الخصم'};
const x=vm.createContext({window:{addEventListener(){},matchMedia:()=>({matches:true}),Telegram:{WebApp:{initData:'test',showConfirm(m,cb){cb(true)}}}},document,URLSearchParams,location:{search:'?room=mock',href:'https://example.com/pool/?room=mock'},history:{replaceState(){}},URL,AbortSignal,AbortController,Uint8Array,atob,
 requestAnimationFrame(fn){jobs.push(fn)},performance:{now:()=>now},setTimeout(){return 1},clearTimeout(){},Option:class{constructor(label,value){this.textContent=label;this.value=value}},localStorage:{},
 fetch:async(url,p)=>{
  const b=JSON.parse(p.body)
  if(b.action==='state'&&stalled){
   stalledSignal=p.signal;
   const previous=fixture;
   return await new Promise(resolve=>{releaseRead=()=>resolve({ok:true,json:async()=>previous})});
  }
  if(b.action==='computer')fixture={...fixture,phase:'ready',mode:'computer',otherName:'الكمبيوتر',count:2,playerCount:1,left:90,rev:2}
  if(b.action==='shoot'){
   hits.push(b)
   fixture={...fixture,breaking:false,shotSeq:1,phase:'ready',rev:3,group:'solids',myPots:2,otherPots:1,ballInHand:false,balls:[[0,270,190],[8,615,210]],note:'سقطت كرة'}
  }
  if(b.action==='pause')fixture={...fixture,phase:'paused',rev:4}
  if(b.action==='resume')fixture={...fixture,phase:'ready',rev:5,mode:'human',otherName:'أحمد',chat:[]}
  if(b.action==='chat'){seenChat=b.text==='أهلًا';fixture={...fixture,chat:[{mine:true,text:b.text}]}}
  if(b.action==='resign')fixture={...fixture,phase:'finished',result:{won:false,hasWinner:true,name:'أحمد',points:2,reason:'انسحب لاعب'},canReplay:true}
  return {ok:true,json:async()=>fixture}
 }
})
vm.runInContext(fs.readFileSync('pool.js','utf8'),x)
const idle=()=>new Promise(r=>setImmediate(r))
;(async()=>{
 await idle();test.equal(el('computer').hidden,false)
 el('computer').onclick();await idle();test.equal(el('game').hidden,false);test.equal(el('theirName').textContent,'الكمبيوتر');test.equal(el('gamePlayerCount').textContent,'عدد اللاعبين: ١')
 jobs.shift()(now);test.ok(painted.includes('arc'));const paints=painted.length; test.equal(jobs.length,0,'do not schedule an idle animation loop')
 test.equal(el('viewAngle').value,'90')
 x.compactFixture={encoding:'delta1',frames:[[[0,2,3],[8,4,5]],[[0,7,8]],[[8]],[]]};
 test.deepEqual(JSON.parse(JSON.stringify(vm.runInContext('expandMotion(compactFixture).frames',x))),[[[0,2,3],[8,4,5]],[[0,7,8],[8,4,5]],[[0,7,8]],[[0,7,8]]]);
 test.equal(vm.runInContext("pollDelay({phase:'ready',turn:false})",x),500);
 const [ax,ay]=vm.runInContext('projected(getCamera(),340,195)',x);
 el('table').onpointerdown({clientX:ax,clientY:ay,pointerId:99});
 test.ok(Number(el('angle').value)<0,'aim reacts on down, not only release');
 el('table').onpointerup({clientX:ax,clientY:ay,pointerId:99});

 for(const [degrees,zoom] of [[0,1],[90,1],[135,1.6],[180,2.2]]){
  const check=vm.runInContext(`(()=>{const m=cameraMatrix(380,500,${degrees},${zoom},18,-60);return cameraWorld(m,...projected(m,310,220))})()`,x)
  test.ok(Math.abs(check[0]-310)<1e-7&&Math.abs(check[1]-220)<1e-7)
 }
 el('viewAngle').oninput({target:{value:'180'}})
 el('viewZoom').oninput({target:{value:'180'}})
 test.equal(el('viewAngle').value,'180');test.equal(el('viewZoom').value,'180');test.equal(jobs.length,1,'coalesce consecutive camera events');jobs.shift()(now+16);test.ok(painted.length>paints,'camera must repaint')
 const loc=vm.runInContext('projected(getCamera(),340,195)',x)
 el('table').onpointerdown({clientX:loc[0],clientY:loc[1],pointerId:4})
 el('table').onpointerup({clientX:loc[0],clientY:loc[1],pointerId:4})
 x.beepLog=[]
 vm.runInContext("countdownSound=s=>beepLog.push(s); for(const sec of [12,11,10,10,9,8,7,6,5,4,3,2,1,0])warnClock({phase:'ready',timerHuman:true,room:'tone',shotSeq:1,turnName:'أنا'},sec); warnClock({phase:'rolling',autoShot:true},0)",x)
 test.deepEqual(x.beepLog,[10,9,8,7,6,5,4,3,2,1,0])
 const angleChosen=Number(el('angle').value)
 test.ok(angleChosen<0&&angleChosen>-12)
 el('rulesButton').onclick();test.equal(el('rulesPanel').open,true)
 el('rulesClose').onclick();test.equal(el('rulesPanel').open,false)
 test.equal(Number(el('angle').value),angleChosen)
 el('viewReset').onclick();test.equal(el('viewAngle').value,'90');test.equal(el('viewZoom').value,'100')
 stalled=true;void vm.runInContext("go('state')",x);test.equal(stalledSignal.aborted,false);
 el('shoot').onclick();test.equal(el('shoot').textContent,'جارٍ التسديد…');test.equal(stalledSignal.aborted,true);await idle();
 releaseRead();await idle();stalled=false;
 test.equal(el('myPots').textContent,'٢ كرة');test.equal(el('theirPots').textContent,'١ كرة');
 test.equal(hits.length,1);test.equal(hits[0].rev,2);test.equal(hits[0].motionEncoding,'delta1');test.ok(Math.abs(hits[0].angle-angleChosen*Math.PI/180)<1e-8);test.ok(hits[0].power>=.08)
 test.ok(el('hint').textContent.includes('حدّد'));test.ok(el('ball').children.some(o=>o.value==='8'))
 const tap=(px,py,id)=>{const [x0,y0]=vm.runInContext('projected(getCamera(),'+px+','+py+')',x);el('table').onpointerdown({clientX:x0,clientY:y0,pointerId:id});el('table').onpointerup({clientX:x0,clientY:y0,pointerId:id})}
 tap(615,210,8);test.equal(el('ball').value,'8');tap(834,414,9);test.equal(el('pocket').value,'5');
 test.match(el('targetSummary').textContent,/الكرة ٨.*الجيب ٦/);el('clearTarget').onclick();test.equal(el('ball').value,'');
 x.audioCues=[];
 vm.runInContext("impact=()=>audioCues.push('strike');clap=()=>audioCues.push('applause');const packet={...state,shotAudio:{seq:2,elapsed:.3,potted:1},phase:'ready'};apply(packet);apply(packet);",x);
 test.deepEqual(x.audioCues,['strike','applause']);
 el('pause').onclick();await idle();test.equal(el('resume').hidden,false)
 el('resume').onclick();await idle();test.equal(el('chat').hidden,false)
 el('message').value='أهلًا';el('chatForm').onsubmit({preventDefault(){}});await idle()
 test.equal(seenChat,true);test.equal(el('messages').children[0].textContent,'أهلًا')
 el('resign').onclick();await idle()
 test.equal(el('result').hidden,false);test.match(el('resultTitle').textContent,/أحمد/);test.equal(el('replay').hidden,false)
 console.log('PASS billiards client: enlarged rotated view, stable aim, modal rules, shot, pause, chat and replay')
})().catch(e=>{console.error(e);process.exitCode=1})
