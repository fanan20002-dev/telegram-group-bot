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
const document={hidden:false,getElementById(id){if(!ids.has(id))ids.set(id,node());return ids.get(id)},createElement:node,querySelectorAll(){return selectors},createTextNode(s){return s},addEventListener(n,f){this[n]=f}};
let now=10000, raf, fixture, slowPoll=false, pollSignal, actions=[];
const window={Telegram:{WebApp:{initData:'fixture'}},crypto:{randomUUID:()=> 'carrom-test'},addEventListener(){}};
const uri='https://games.example/carrom/?room=test';
const page={window,document,console,URLSearchParams,URL,location:{href:uri,search:'?room=test'},history:{replaceState(){}},localStorage:{carromSound:'on'},AbortController,AbortSignal,devicePixelRatio:2,performance:{now:()=>now},requestAnimationFrame(f){rafRequests++;callbacks.push(f);raf=t=>callbacks.shift()?.(t)},setTimeout(){return 1},clearTimeout(){},
 fetch(path,req){
  if(path==='/arena/applause-correct-v1.mp3'){fetches++;return Promise.resolve({ok:true,arrayBuffer:async()=>new ArrayBuffer(4)})}if(path!=='/api/arena')return Promise.reject(Error('unexpected'));
  const data=JSON.parse(req.body);actions.push(data);
  if(data.action==='state'&&slowPoll){pollSignal=req.signal;return new Promise(()=>{})}
  if(data.action==='shoot'){fixture={...fixture,turn:false,phase:'rolling',rev:fixture.rev+1,shotSeq:1,motion:{duration:1,frames:[fixture.balls,fixture.balls],events:[[.2,'hit',.7],[.5,'pocket',1]]}}}
  return Promise.resolve({ok:true,json:()=>Promise.resolve(fixture)});
 }
};
const one={room:'test',phase:'lobby',rev:1,shotSeq:0,host:true,member:true,capacity:2,count:1,turn:false,boardNo:1,side:0,mode:null,balls:[[1,320,320],[19,320,344]],roster:[]};
fixture=one;
const starts=[],stops=[];let fetches=0,resumes=0,ctx;
class MockAudio{
 constructor(){ctx=this;this.state='suspended';this.sampleRate=8000;this.currentTime=10;this.destination={};}
 addEventListener(n,fn){this[n]=fn}
 resume(){resumes++;if(resumes===1)return Promise.reject(new Error('autoplay'));this.state='running';this.statechange?.();return Promise.resolve()}
 createBuffer(n,len,sr){const array=new Float32Array(len);return {duration:len/sr,getChannelData:()=>array}}
 decodeAudioData(){return Promise.resolve({duration:5})}
 createBufferSource(){return {connect(){},disconnect(){},start(...args){starts.push(args)},stop(){stops.push(this)}}}
 createGain(){return {gain:{value:0,setValueAtTime(){},exponentialRampToValueAtTime(){}},connect(){},disconnect(){}}}
 createOscillator(){const s=this.createBufferSource();s.frequency={};return s}
}
window.AudioContext=MockAudio;
const vp=vm.createContext(page);
vm.runInContext(fs.readFileSync(require('node:path').join(__dirname,'carrom.js'),'utf8'),vp);
const step=()=>new Promise(r=>setImmediate(r));
const $=document.getElementById.bind(document);
(async()=>{
 await step();
 document.pointerdown();await step();
 assert.equal(resumes,1);assert.equal(starts.length,0);
 document.touchend();await step();
 assert.equal(resumes,2);assert.equal(ctx.state,'running');assert.equal(fetches,1);
 const pkt={...one,phase:'rolling',rev:2,shotSeq:1,elapsed:.10,motion:{duration:2,frames:[one.balls,one.balls],events:[[0,'strike',.8],[.5,'hit',.4],[1.2,'rail',.5],[1.8,'pocket',1]]},shotAudio:{seq:1,elapsed:.10,potted:1,duration:2,power:.8}};
 vp.pkt=pkt;vm.runInContext('apply(pkt)',vp);
 assert.equal(starts.length,5,'all 4 effects and applause are scheduled even before a canvas frame');
 const eps=1e-7;for(const [actual,want] of starts.map((a,i)=>[a[0],[10,10.4,11.1,11.7,11.7][i]]))assert.ok(Math.abs(actual-want)<eps);
 now+=1000;raf(now);vm.runInContext('apply(pkt)',vp);
 assert.equal(starts.length,5,'no duplicate sounds during a stalled frame or repeated packet');
 $('audioToggle').onclick();assert.equal(stops.length,5,'muting immediately cancels scheduled audio');
 $('audioToggle').onclick();await step();
 assert.equal(starts.length,8,'playing resumes only future hit/rail/pocket timeline (no strike replay)');
 assert.equal(fetches,1,'cached applause never downloads again');
 document.hidden=true;document.visibilitychange();
 assert.equal(stops.length,8);
 console.log('PASS Carrom audio: iOS refused gesture then retry, audio-clock scheduled effects without frames, stale state dedup, mute/visibility cancellation and cached applause');
})().catch(e=>{console.error(e);process.exitCode=1});
