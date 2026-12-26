const fs=require('fs'),vm=require('vm'),assert=require('node:assert/strict'),{webcrypto}=require('node:crypto')
const code=fs.readFileSync(require('node:path').join(__dirname,'color_voice.js'),'utf8');
const delay=ms=>new Promise(r=>setTimeout(r,ms));
async function wait(pred,msg){for(let i=0;i<70;i++){if(pred())return;await delay(5);}throw Error(msg);}
function browser(){
 const elems=new Map(),signals=[],tracks=[], sockets=[];
 const el=id=>{if(!elems.has(id))elems.set(id,{dataset:{},setAttribute(){},scrollIntoView(){}});return elems.get(id)};
 class Audio {
  constructor(){this.state='running';this.destination={};this.audioWorklet={addModule:async()=>{}};}
  resume(){return Promise.resolve()} close(){return Promise.resolve()}
  createMediaStreamSource(){return {connect(){},disconnect(){}}}
 }
 class Worklet { constructor(){this.port={postMessage(){}}}connect(){}disconnect(){} }
 class WS {
  constructor(){this.readyState=1;this.bufferedAmount=0;sockets.push(this);queueMicrotask(()=>this.onopen?.());}
  send(v){if(typeof v==='string')queueMicrotask(()=>this.onmessage?.({data:'ready'}))}
  close(){this.readyState=3;this.onclose?.()}
 }
 const ctx={document:{getElementById:el,hidden:false},window:{AudioContext:Audio,AudioWorkletNode:Worklet},AudioWorkletNode:Worklet,
  navigator:{mediaDevices:{getUserMedia:async()=>{const t={enabled:true,stopped:false,stop(){this.stopped=true}};tracks.push(t);return {getTracks:()=>[t],getAudioTracks:()=>[t]};}}},
  location:{protocol:'https:',host:'test'},WebSocket:WS,crypto:webcrypto,Uint8Array,ArrayBuffer,atob,btoa,
  setTimeout,clearTimeout,num:n=>n,unlock(){},effect(){},notice(){},request(a,d){signals.push([a,d]);},postArena:async()=>{}};
 vm.createContext(ctx);vm.runInContext(code,ctx);const voice=vm.runInContext('Voice',ctx);
 return {el,signals,tracks,sockets,voice};
}
(async()=>{
 const p=[browser(),browser(),browser()];
 for(const a of p)a.voice.render({phase:'idle',available:true});
 await p[0].el('callInvite').onclick();
 await wait(()=>p[0].signals.length,'caller signal');
 const id='three-way';
 p[0].voice.settled('voice_invite',true);
 p[0].voice.render({phase:'ring',id,outgoing:true,approved:1,count:3,left:28});
 for(const a of p.slice(1))a.voice.render({phase:'ring',id,outgoing:false,approved:1,count:3,left:28});
 await p[1].el('callAccept').onclick();
 await wait(()=>p[1].signals.length,'second signal');
 p[1].voice.settled('voice_accept',true);
 for(const a of p.slice(0,2))a.voice.render({phase:'ring',id,outgoing:true,approved:2,count:3,left:28});
 assert.ok(p.every(a=>a.tracks.length===0));
 await p[2].el('callAccept').onclick();await wait(()=>p[2].signals.length,'third signal');
 p[2].voice.settled('voice_accept',true);
 for(let i=0;i<p.length;i++){
  const peers=p.flatMap((a,j)=>i===j?[]:[{key:a.signals[0][1].key,ticket:'fixture-'+i+j}]);
  p[i].voice.render({phase:'talk',id,peers});
 }
 await wait(()=>p.every(a=>a.tracks.length===1&&a.sockets.length===2),'one capture per player, two relay peers');
 p[1].el('callMute').onclick();assert.equal(p[1].tracks[0].enabled,false);
 for(const a of p)a.voice.render(null);
 assert.ok(p.every(a=>a.tracks[0].stopped&&a.sockets.every(s=>s.readyState===3)));
 console.log('PASS browser voice lifecycle: three approvals, 1 mic and 2 links per player, mute and cleanup');
})().catch(e=>{console.error(e);process.exitCode=1});
