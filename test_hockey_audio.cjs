'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const script=fs.readFileSync('hockey_audio.js','utf8');
const settle=async()=>{for(let i=0;i<8;i++)await Promise.resolve()};
function fixture({noContext=false,firstResumeFails=false}={}){
 const event={},windowEvents={},sources=[],media=[],store=new Map();let now=100,nResume=0;
 const document={hidden:false,addEventListener:(k,cb)=>event[k]=cb};
 const button={textContent:'',attrs:{},setAttribute(k,v){this.attrs[k]=v}};
 class Context{
  constructor(){this.state='suspended';this.sampleRate=24000;this.currentTime=0;this.destination={};this.events={}}
  addEventListener(k,cb){this.events[k]=cb}
  createBuffer(ch,len,sr){const data=new Float32Array(len);return {length:len,duration:len/sr,getChannelData:()=>data}}
  createBufferSource(){const o={connect(){},disconnect(){},start(){sources.push(o)},stop(){o.stopped=true;o.onended?.()}};return o}
  createGain(){return{gain:{value:0},connect(){},disconnect(){}}}
  resume(){nResume++;if(firstResumeFails&&nResume===1)return Promise.reject(new Error('blocked until a gesture'));this.state='running';this.events.statechange?.();return Promise.resolve()}
  suspend(){this.state='suspended';this.events.statechange?.();return Promise.resolve()}
 }
 class Media{
  constructor(path){this.path=path;this.plays=[];this.currentTime=0;media.push(this)}
  setAttribute(){}
  play(){this.plays.push({muted:this.muted});return Promise.resolve()}
  pause(){}
 }
 const window={AudioContext:noContext?undefined:Context,addEventListener:(k,cb)=>windowEvents[k]=cb};
 const scope={window,document,navigator:{audioSession:{}},Audio:Media,localStorage:{getItem:k=>store.get(k),setItem:(k,v)=>store.set(k,v)},performance:{now:()=>now},Math,Promise};
 vm.runInNewContext(script,scope);
 const sound=window.HockeySound;sound.bind(button);
 const fire=k=>event[k]({isTrusted:true,target:{closest:()=>null}});
 return {sound,button,sources,media,event,fire,advance:()=>{now+=80},document,store,getResumes:()=>nResume};
}
(async()=>{
 const f=fixture({firstResumeFails:true});
 assert.match(f.button.textContent,/تشغيل/);f.fire('pointerdown');await settle();
 f.fire('touchend');await settle();assert(f.getResumes()>=2);
 assert.equal(f.button.textContent,'🔊 الصوت');
 f.sound.hit();f.advance();f.sound.clap();
 const playing=f.sources.filter(s=>s.buffer.length>1);
 assert.equal(playing.length,2);
 for(const src of playing){const data=src.buffer.getChannelData(0);assert(data.some(x=>Math.abs(x)>.1));assert(data.every(Number.isFinite));assert(data.every(x=>Math.abs(x)<=.83))}
 assert(playing[0].buffer.duration<.2);assert(playing[1].buffer.duration>1.2);
 f.button.onclick();assert.equal(f.button.textContent,'🔇 الصوت');assert(playing.every(s=>s.stopped));f.advance();f.sound.hit();assert.equal(f.sources.filter(s=>s.buffer.length>1).length,2);
 f.button.onclick();await settle();assert.equal(f.sources.filter(s=>s.buffer.length>1).length,3);assert.equal(f.store.get('hockeySound'),'on');
 f.document.hidden=true;f.event.visibilitychange();await settle();const before=f.sources.length;f.sound.clap();assert.equal(f.sources.length,before);
 f.document.hidden=false;f.event.visibilitychange();await settle();f.fire('touchend');f.sound.clap();assert(f.sources.length>before);
 const fallback=fixture({noContext:true});fallback.fire('touchend');await settle();assert.equal(fallback.media.length,2);
 fallback.sound.hit();fallback.sound.clap();await settle();
 assert(fallback.media.every(a=>a.plays.some(p=>p.muted===false)));
 console.log('PASS: touch-end unlock retry, nonzero impact/applause samples, mute/resume, local-media fallback');
})().catch(e=>{console.error(e);process.exit(1)});
