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
const document={body:{classList},hidden:false,getElementById:el,createElement:node,querySelectorAll:()=>actionButtons,addEventListener(n,f){this[n]=f}}
let now=1000,jobs=[],hits=[],seenChat=false,stalled=false,stalledSignal,releaseRead;
let fixture={room:'mock',phase:'lobby',playerCount:0,rev:1,shotSeq:0,host:true,member:true,mode:null,count:1,myName:'خالد',otherName:'',turn:true,turnName:'خالد',ballInHand:true,breaking:true,balls:[[0,140,210],[2,510,210],[8,615,210]],left:90,note:'اختر الخصم'};
let starts=[],stops=[],fetches=0,resumes=0,ctx;
class MockAudio{
 constructor(){ctx=this;this.state='suspended';this.sampleRate=8000;this.currentTime=10;this.destination={}}
 addEventListener(n,fn){this[n]=fn}
 resume(){resumes++;if(resumes===1)return Promise.reject(new Error('autoplay'));this.state='running';this.statechange?.();return Promise.resolve()}
 suspend(){this.state='suspended';this.statechange?.();return Promise.resolve()}
 createBuffer(n,len,sr){const arrays=Array.from({length:n},()=>new Float32Array(len));return {numberOfChannels:n,length:len,sampleRate:sr,duration:len/sr,getChannelData:c=>arrays[c]}}
 decodeAudioData(){const b=this.createBuffer(2,16000,8000);for(let c=0;c<2;c++)for(let i=0;i<16000;i++)b.getChannelData(c)[i]=i/16000;return Promise.resolve(b)}
 createBufferSource(){return {connect(){},disconnect(){},start(...args){starts.push([this,args])},stop(){stops.push(this)}}}
 createGain(){return {gain:{value:0,setValueAtTime(){},linearRampToValueAtTime(){},setTargetAtTime(){}},connect(){},disconnect(){}}}
}
const x=vm.createContext({window:{AudioContext:MockAudio,addEventListener(){},matchMedia:()=>({matches:true}),Telegram:{WebApp:{initData:'test',showConfirm(m,cb){cb(true)}}}},document,URLSearchParams,location:{search:'?room=mock',href:'https://example.com/pool/?room=mock'},history:{replaceState(){}},URL,AbortSignal,AbortController,Uint8Array,atob,
 requestAnimationFrame(fn){jobs.push(fn)},performance:{now:()=>now},setTimeout(){return 1},clearTimeout(){},Option:class{constructor(label,value){this.textContent=label;this.value=value}},localStorage:{},
 fetch:async(url,p)=>{
  if(url.endsWith('.mp3')){fetches++;return {ok:true,arrayBuffer:async()=>new ArrayBuffer(4)}}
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
 await idle();
 document.pointerdown();await idle();test.equal(resumes,1);
 document.touchend();await idle();test.equal(resumes,2);
 fixture={...fixture,phase:'ready',mode:'computer',rev:2};await vm.runInContext('go()',x);await idle();
 test.equal(fetches,3);test.equal(starts.length,1,'one music loop');
 const music=starts[0][0];
 test.equal(music.loop,true);test.equal(music.buffer.length,12400);
 const data=music.buffer.getChannelData(0);test.ok(Math.abs(data[0]-data.at(-1))<.001,'crossfade has a continuous wrap boundary');
 ctx.state='interrupted';ctx.statechange();await vm.runInContext('go()',x);
 test.equal(stops.includes(music),false,'OS interruption must not destroy loop on poll');
 document.touchend();await idle();test.equal(starts.length,1,'resume retained music node');
 const packet={...fixture,phase:'rolling',rev:3,shotSeq:1,elapsed:.1,motion:{duration:2,frames:[fixture.balls,fixture.balls],events:[[.4,'hit',.7],[1.1,'pocket',1]],applause:[1]},shotAudio:{seq:1,elapsed:.1,potted:1,duration:2,power:.8}};
 x.packet=packet;vm.runInContext('apply(packet)',x);await idle();
 test.equal(starts.length,5,'music plus cue, hit, pocket, applause scheduled before rendering');
 let times=starts.slice(1).map(([,a])=>a[0]);test.ok(Math.abs(times[1]-10.3)<1e-8);test.ok(Math.abs(times[2]-11)<1e-8);
 now+=700;vm.runInContext('apply(packet)',x);test.equal(starts.length,5);
 document.hidden=true;document.visibilitychange();await idle();test.equal(stops.length,5,'all music and scheduled effects stop when hidden');
 test.equal(fetches,3,'no extra network download');
 console.log('PASS billiards audio: seamless loop wrap, resume interrupted context without restart, scheduled effects independent of canvas frames, duplicate packets do not replay, hide cancels all');
})().catch(e=>{console.error(e);process.exitCode=1})
