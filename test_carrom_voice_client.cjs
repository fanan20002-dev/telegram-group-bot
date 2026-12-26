const assert=require('node:assert/strict'), fs=require('node:fs'), vm=require('node:vm');
const ids=new Map(), document={hidden:false,getElementById(id){if(!ids.has(id))ids.set(id,{hidden:true,textContent:'',dataset:{},attrs:{},setAttribute(k,v){this.attrs[k]=v}});return ids.get(id)}};
const q=id=>document.getElementById(id);
let captures=0,stopped=0, tracks=[], sockets=0, posts=[];
const navigator={mediaDevices:{getUserMedia(opts){captures++;assert.equal(opts.audio.echoCancellation,true);const t={stop(){stopped++}};tracks.push(t);return Promise.resolve({getTracks(){return [t]},getAudioTracks(){return [t]}})}}};
const crypto={getRandomValues(a){a.fill(2);return a},subtle:{generateKey:async()=>({publicKey:{},privateKey:{}}),exportKey:async()=>new Uint8Array(65).buffer,importKey:async()=>({}),deriveKey:async()=>({})}};
class Audio {constructor(){this.audioWorklet={addModule:async url=>assert.equal(url,'/arena/stream.js')};this.state='running'}resume(){return Promise.resolve()}close(){return Promise.resolve()}createMediaStreamSource(){return {connect(){},disconnect(){}}}}
class AudioWorkletNode {constructor(){this.port={}}connect(){}disconnect(){}}
class WebSocket {constructor(){sockets++;this.readyState=1;queueMicrotask(()=>this.onopen())} send(){queueMicrotask(()=>this.onmessage({data:'ready'}))}close(){}}
const page={window:{AudioContext:Audio,AudioWorkletNode},document,navigator,crypto,location:{protocol:'https:',host:'example.com'},AudioWorkletNode,WebSocket,Uint8Array,ArrayBuffer,setTimeout,clearTimeout,atob,btoa};
const vmctx=vm.createContext(page);
vm.runInContext(fs.readFileSync(require('node:path').join(__dirname,'carrom_voice.js'),'utf8'),vmctx);
const V=page.window.CarromVoice;const ring={id:'call',phase:'ring',outgoing:false,left:16,approved:2,count:4}, talk={phase:'talk',id:'call',peers:Array.from({length:3},(_,i)=>({peer:i,ticket:'t'+i,key:'AA=='}))};
const idle=()=>new Promise(r=>setImmediate(r));
(async()=>{
 V.configure(async(action,body)=>{posts.push([action,body]);return {voice:action==='voice_accept'?talk:{phase:'idle',available:true}}});
 V.render(null);assert.equal(q('carromVoice').hidden,true);assert.equal(captures,0);
 V.render(ring);assert.equal(q('cvAccept').hidden,false);assert.equal(captures,0);
 q('cvAccept').onclick();await idle();assert.equal(posts[0][0],'voice_accept');assert.equal(sockets,3);
 assert.equal(q('cvMic').hidden,false);assert.equal(captures,0);
 q('cvMic').onclick();await idle();assert.equal(captures,1);assert.equal(q('cvMic').attrs['aria-pressed'],'true');
 q('cvMic').onclick();await idle();assert.equal(stopped,1);assert.equal(q('cvMic').attrs['aria-pressed'],'false');
 V.render(null);assert.equal(q('carromVoice').hidden,true);
 V.render(ring);q('cvDecline').onclick();await idle();assert.equal(posts.at(-1)[0],'voice_decline');assert.equal(captures,1);
 console.log('PASS Carrom voice: hidden with no authorized state, explicit group approval + separately enabled mic, 3 peers, mute and decline do not capture.');
})().catch(e=>{console.error(e);process.exitCode=1})
