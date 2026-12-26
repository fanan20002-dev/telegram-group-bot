'use strict';
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const content=fs.readFileSync('bank.js','utf8');
const wait=(ms=15)=>new Promise(resolve=>setTimeout(resolve,ms));
function simulated({platform='ios', rejectSound=false}={}){
 const elements=new Map(), native=[], hits=[], packets=[];
 let pressed=false, reject=rejectSound;
 const fakeElement=()=>({hidden:false,textContent:'',children:[],classList:{toggle(){}},setAttribute(){},addEventListener(){}});
 class Audio{
  constructor(){this.duration=10;this.currentTime=0;native.push(this);}
  set src(value){this._src=value;this.currentTime=0;}
  get src(){return this._src;}
  setAttribute(){}
  play(){
   hits.push({src:this.src,position:this.currentTime,initiatedByTap:pressed});
   if(reject||!this.allowed&&!pressed)return Promise.reject(Error('NotAllowedError'));
   if(pressed)this.allowed=true;
   this.paused=false;
   return Promise.resolve();
  }
  pause(){this.paused=true;}
 }
 const tg={platform,initData:'',ready(){},expand(){}};
 const fetch=async(url,opts)=>{
  if(url!=='/api/arena')return {ok:true,arrayBuffer:async()=>new ArrayBuffer(16)};
  const json=JSON.parse(opts.body);packets.push(json);
  const audio=Buffer.from('RIFF----WAVE').toString('base64');
  return {ok:true,json:async()=>json.action==='bank_announcement'?{audio}:{audio,startsIn:.04,duration:7}};
 };
 let counter=0;
 class URLShim extends URL{static createObjectURL(){return 'blob:mock'+ ++counter;}static revokeObjectURL(){}}
 const tapGuard={};
 const document={hidden:false,getElementById(id){if(!elements.has(id))elements.set(id,fakeElement());return elements.get(id);},addEventListener(){}};
 const window={Telegram:{WebApp:tg},crypto:require('node:crypto').webcrypto,AbortSignal,addEventListener(){}};
 const context=vm.createContext({window,document,location:{search:'?room=test'},navigator:{userAgent:'iPhone',platform:'iPhone',maxTouchPoints:5,audioSession:{type:'auto'}},Audio,fetch,URL:URLShim,URLSearchParams,AbortSignal,Blob,setTimeout,clearTimeout,setInterval(){},atob,btoa,performance,Intl,console,tapGuard});
 const run=(source)=>vm.runInContext(source,context);
 run(content);tg.initData='valid-test';
 function tap(control){pressed=true;try{elements.get(control).onclick();}finally{pressed=false;}}
 function stage(phase,joined=true,canAnswer=true){
  run(`running=true; state={stamp:'${phase}',phase:'${phase}',joined:${joined},canAnswer:${canAnswer}};deadline=performance.now()+28800;`);
 }
 return {hits,packets,native,elements,run,tap,stage,window,getRoute:()=>context.navigator.audioSession.type,
  allow:()=>{reject=false;},stop:()=>run('running=false; stopSounds();')};
}
(async()=>{
 const a=simulated();
 const b=simulated();
 const blocked=simulated({rejectSound:true});
 try{
  for(const [client,button,action] of [[a,'start','bank_start'],[b,'join','join']]){
   client.stage('lobby');
   client.run('request=(act)=>{tapGuard.action=act;}');
   client.tap(button);await wait();
   assert.equal(client.run('tapGuard.action'),action);
   assert(client.hits.some(hit=>hit.initiatedByTap&&hit.src.startsWith('data:audio/wav')));
   assert.equal(client.getRoute(),'playback');
  }
  for(const client of [a,b]){
   client.stage('reading');await client.run('soundPhase()');await wait(80);
   assert(client.hits.some(hit=>hit.src.startsWith('blob:')));
   client.stage('open');await client.run('soundPhase()');await wait();
   const music=client.hits.findLast(hit=>hit.src.endsWith('quiz-score-v2.mp3'));
   assert(music&&music.position>=.9,'music should seek to the common live clock');
   client.run("tone('urgent')");await wait();
   assert(client.hits.at(-1).src.startsWith('data:audio/wav'));
   client.stage('result');client.run("state.winner='خالد';applauseAt=performance.now()-5000;");
   await client.run('soundPhase()');await wait(100);
   assert(client.hits.some(hit=>hit.src.endsWith('applause-correct-v1.mp3')));
   assert(client.packets.some(p=>p.action==='bank_announcement'));
   assert(client.hits.filter(hit=>hit.src.startsWith('blob:')).length>=2);
  }
  blocked.stage('reading');blocked.tap('sound');await wait(35);
  assert.equal(blocked.elements.get('soundHelp').hidden,false);
  assert(!blocked.packets.some(p=>p.action==='bank_prompt'));
  blocked.allow();blocked.tap('sound');await wait(85);
  assert.equal(blocked.elements.get('soundHelp').hidden,true);
  assert(blocked.hits.some(hit=>hit.src.startsWith('blob:')));
  blocked.stage('reading',true,false);
  const prior=blocked.packets.length;await blocked.run("lastSoundKey='';soundPhase()");assert.equal(blocked.packets.length,prior);
  console.log('PASS iOS without AudioContext: both gestures, narration, music position, ticks, applause, retry, private finalist audio');
 }finally{a.stop();b.stop();blocked.stop();}
})().catch(e=>{console.error(e);process.exitCode=1;});
