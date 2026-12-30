const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
let rafRequests=0;
const callbacks=[];
function node(tag='div'){
 return {value:'',textContent:'',hidden:false,children:[],style:{},classList:{toggle(){}},clientWidth:340,width:0,height:0,
  append(...x){this.children.push(...x)},replaceChildren(...x){this.children=x},setAttribute(){},removeAttribute(){},
  getContext(){return fakeContext},getBoundingClientRect(){return {left:0,top:0,width:347,height:347}},
  addEventListener(n,f){this[n]=f}};
}
const fakeContext=new Proxy({},{get(_,k){if(k==='createLinearGradient'||k==='createRadialGradient')return ()=>({addColorStop(){}});return ()=>{}}});
const ids=new Map(), selectors=['human','doubles','computer','join','invite','cancel','pause','resume','resign','replay'].map(k=>Object.assign(node('button'),{dataset:{action:k}}));
const document={hidden:false,getElementById(id){if(!ids.has(id))ids.set(id,node());return ids.get(id)},createElement:node,querySelectorAll(){return selectors},createTextNode(s){return s},addEventListener(){}};
let now=10000, raf, fixture, slowPoll=false, pollSignal, actions=[];
const window={Telegram:{WebApp:{initData:'fixture'}},crypto:{randomUUID:()=> 'carrom-test'},addEventListener(){}};
const uri='https://games.example/carrom/?room=test';
const page={window,document,console,URLSearchParams,URL,location:{href:uri,search:'?room=test'},history:{replaceState(){}},localStorage:{carromSound:'off'},AbortController,AbortSignal,devicePixelRatio:2,performance:{now:()=>now},requestAnimationFrame(f){rafRequests++;callbacks.push(f);raf=t=>callbacks.shift()?.(t)},setTimeout(){return 1},clearTimeout(){},
 fetch(path,req){
  if(path!=='/api/arena')return Promise.reject(Error('unexpected'));
  const data=JSON.parse(req.body);actions.push(data);
  if(data.action==='state'&&slowPoll){pollSignal=req.signal;return new Promise(()=>{})}
  if(data.action==='shoot'){fixture={...fixture,turn:false,phase:'rolling',rev:fixture.rev+1,shotSeq:1,motion:{duration:1,frames:[fixture.balls,fixture.balls],events:[[.2,'hit',.7],[.5,'pocket',1]]}}}
  return Promise.resolve({ok:true,json:()=>Promise.resolve(fixture)});
 }
};
const one={room:'test',phase:'lobby',rev:1,shotSeq:0,host:true,member:true,capacity:2,count:1,turn:false,boardNo:1,side:0,mode:null,balls:[[1,320,320],[19,320,344]],roster:[]};
fixture=one;
const vp=vm.createContext(page);
vm.runInContext(fs.readFileSync(require('node:path').join(__dirname,'carrom.js'),'utf8'),vp);
const step=()=>new Promise(r=>setImmediate(r));
const $=document.getElementById.bind(document);
(async()=>{
 await step();assert.equal($('lobby').hidden,false);assert.equal($('human').hidden,false);
 fixture={...one,phase:'ready',rev:2,turn:true,side:1,leftMs:60000,queen:'pending',queenTeam:0,pots:[1,0],totals:[0,0],chat:[],roster:[{name:'أحمد',mine:true,team:0,turn:true}]};
 await vm.runInContext('go()',vp);raf(now); const idleRequests=rafRequests; assert.equal(callbacks.length,0,'idle board must stop requesting frames');
 const roster=$('roster').children[0]; await vm.runInContext('go()',vp);raf(now+1);assert.equal($('roster').children[0],roster,'same roster should preserve DOM');assert.equal(rafRequests,idleRequests+1);
 assert.equal($('game').hidden,false);assert.equal($('controls').hidden,false);assert.match($('queen').textContent,/تغطية/);assert.equal($('chat').hidden,false);
 assert.deepEqual(Array.from(vm.runInContext('worldStriker()',vp)),[108,320]);
 const compact={encoding:'delta1',frames:[[[0,2,3],[1,4,5]],[[0,7,8]],[[1]],[]]};
 vp.motionFixture=compact;
 assert.deepEqual(JSON.parse(JSON.stringify(vm.runInContext('expandMotion(motionFixture).frames',vp))),[[[0,2,3],[1,4,5]],[[0,7,8],[1,4,5]],[[0,7,8]],[[0,7,8]]]);
 assert.equal(vm.runInContext("pollDelay({phase:'ready',turn:false})",vp),500);
 const evt={pointerId:17,clientX:(27+425)/2,clientY:(27+320)/2};
 $('board').pointerdown(evt);
 assert.notEqual(Number($('aim').value),0,'aim updates on touch-down');
 $('board').pointerup(evt);

 const guide=vm.runInContext("guideGeometry(320,532,0,[])",vp);
 assert.ok(guide.end>520);
 const back=vm.runInContext("guideGeometry(320,532,Math.PI,[])",vp);
 assert.ok(back.dy>0&&back.end>100);
 $('viewZoomIn').onclick();$('viewZoomIn').onclick();$('viewFlip').onclick();
 const point=vm.runInContext("viewToBoard(...boardToView(218,610))",vp);
 assert.ok(Math.abs(point[0]-218)<1e-10&&Math.abs(point[1]-610)<1e-10);
 $('viewReset').onclick();assert.equal(vm.runInContext("camera.zoom",vp),1);assert.equal(vm.runInContext("camera.flip",vp),false);
 vm.runInContext("aimTouch(319,621)",vp);
 assert.ok(Math.abs(Number($('aim').value))>170);
 vm.runInContext("aimTouch(320,345)",vp);
 slowPoll=true;void vm.runInContext('go()',vp);assert.equal(pollSignal.aborted,false);
 $('shoot').onclick();await step();
 const shot=actions.find(a=>a.action==='shoot');assert.equal(pollSignal.aborted,true);assert.equal(shot.motionEncoding,'delta1');assert.equal(shot.power,.5);assert.equal(shot.offset,0);assert.equal(shot.angle,0);
 assert.equal($('controls').hidden,true);now+=500;raf(now);assert.ok(callbacks.length,'rolling should schedule next frame');now+=900;raf(now);assert.equal(callbacks.length,0,'rolling should stop after final animation frame');
 for(const [s,x,y] of [[0,320,532],[1,108,320],[2,320,108],[3,532,320]]){
  assert.deepEqual(Array.from(vm.runInContext('inverse(320,532,'+s+')',vp)),[x,y]);
 }
 console.log('PASS Carrom renderer/API contract, correct four-side transforms, drawer, scores and preempting slow reads');
})().catch(e=>{console.error(e);process.exitCode=1});
