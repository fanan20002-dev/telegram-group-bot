/* Original, local hockey sound effects. No microphone, music, or remote provider. */
'use strict';
window.HockeySound=(()=>{
 const paths={hit:'/hockey/hit-v1.mp3',clap:'/hockey/clap-v1.mp3'};
 let enabled=true,ac=null,button=null,resumePending=false,testWanted=false,active=true,voiceActive=false,lastHit=-Infinity;
 const samples=new Map(),nodes=new Set(),media=new Map();
 try{enabled=localStorage.getItem('hockeySound')!=='off'}catch{}
 const visible=()=>active&&!document.hidden;
 const webReady=()=>ac?.state==='running';
 const mediaReady=()=>[...media.values()].some(x=>x.primed);
 const ready=()=>webReady()||mediaReady();
 function label(){
  if(!button)return;
  button.textContent=!enabled?'🔇 الصوت':ready()?'🔊 الصوت':'🔊 تشغيل الصوت';
  button.setAttribute('aria-pressed',String(enabled&&ready()));
  button.title=enabled&&ready()?'إيقاف صوت اللعبة':'تشغيل وتجربة صوت اللعبة';
 }
 function rng(seed){return()=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed/2147483648-1}}
 function sample(kind){
  if(samples.has(kind))return samples.get(kind);
  const sr=ac.sampleRate,len=Math.ceil(sr*(kind==='hit'?.115:1.45)),buf=ac.createBuffer(1,len,sr),data=buf.getChannelData(0);
  const noise=rng(kind==='hit'?321:983);let peak=0;
  if(kind==='hit'){
   let prev=0;for(let i=0;i<len;i++){
    const t=i/sr,n=noise(),edge=n-prev;prev=n;
    data[i]=Math.min(1,t*10000)*(.34*edge*Math.exp(-t*360)+.46*Math.sin(2*Math.PI*580*t)*Math.exp(-t*100)+.34*Math.sin(2*Math.PI*1320*t)*Math.exp(-t*170)+.19*Math.sin(2*Math.PI*2800*t)*Math.exp(-t*285)+.1*Math.sin(2*Math.PI*4050*t)*Math.exp(-t*410));
   }
  }else{
   for(let k=0;k<42;k++){
    const start=Math.round(sr*(k*.026+(noise()+1)*.0475)),delay=Math.round(sr*(.002+(noise()+1)*.002)),gain=(.13+(noise()+1)*.125)*(1-k/60);let low=0,prev=0;
    for(let j=0;j<Math.min(Math.round(sr*.098),len-start);j++){
     const t=j/sr,v=noise(),edge=v-prev;prev=v;low+=.22*(v-low);
     const env=Math.min(1,j/(sr*.00065))*Math.exp(-t*55)+(j>=delay?.58*Math.exp(-(j-delay)/sr*90):0);
     data[start+j]+=gain*(.72*(v-low)+.15*edge)*env;
    }
   }
   for(let i=0;i<len;i++)data[i]*=Math.min(1,(len-i)/(sr*.1));
  }
  for(const n of data)peak=Math.max(peak,Math.abs(n));
  if(peak>0)for(let i=0;i<len;i++)data[i]*=.82/peak;
  samples.set(kind,buf);return buf;
 }
 function element(kind){
  if(media.has(kind))return media.get(kind);
  let elem;try{elem=new Audio(paths[kind]);elem.preload='auto';elem.playsInline=true;elem.setAttribute('playsinline','');elem.volume=kind==='hit'?.7:.8}catch{return null}
  const item={elem,primed:false,priming:false};media.set(kind,item);return item;
 }
 function primeMedia(){
  // WKWebView can reject the first WebAudio unlock. Authorize both tiny local
  // media clips inside the same trusted touch-end/click, without an extra prompt.
  for(const kind of ['hit','clap']){
   const item=element(kind);if(!item||item.primed||item.priming)continue;
   item.priming=true;const a=item.elem;
   try{
    a.muted=true;const promise=a.play();
    Promise.resolve(promise).then(()=>{
     a.pause();a.currentTime=0;a.muted=false;item.primed=true;settled();
    }).catch(()=>{a.muted=false;item.primed=false}).finally(()=>{item.priming=false;label()});
   }catch{a.muted=false;item.priming=false}
  }
 }
 function stop(){
  for(const src of nodes){try{src.stop()}catch{}}
  nodes.clear();
  for(const item of media.values()){try{item.elem.pause();item.elem.currentTime=0}catch{}}
 }
 function play(kind,force=false){
  if(!enabled||!visible())return false;
  if(kind==='hit'&&!force){const now=performance.now();if(now-lastHit<45)return false;lastHit=now}
  if(webReady()){
   try{
    const src=ac.createBufferSource(),gain=ac.createGain();src.buffer=sample(kind);
    gain.gain.value=kind==='hit'?.72:.78;src.connect(gain);gain.connect(ac.destination);
    nodes.add(src);src.onended=()=>{nodes.delete(src);try{src.disconnect();gain.disconnect()}catch{}};
    src.start(ac.currentTime);return true;
   }catch{}
  }
  const item=media.get(kind);
  if(item?.primed&&!item.priming){
   try{const a=item.elem;a.pause();a.currentTime=0;a.muted=false;
    Promise.resolve(a.play()).catch(()=>{item.primed=false;label()});return true
   }catch{item.primed=false;label()}
  }
  label();return false;
 }
 function settled(){
  label();
  if(!enabled||!visible()||!ready())return;
  if(testWanted&&play('hit',true))testWanted=false;
 }
 function unlock(test=false,trusted=false){
  if(!enabled||!visible())return;
  if(test===true)testWanted=true;
  try{if(trusted&&navigator.audioSession)navigator.audioSession.type=voiceActive?'auto':'playback'}catch{}
  try{
   if(!ac){
    const C=window.AudioContext||window.webkitAudioContext;
    if(C){
     ac=new C();
     ac.addEventListener?.('statechange',()=>{if(webReady())settled();else label()});
    }
   }
   if(webReady()){settled();return}
   if(ac&&ac.state!=='closed'&&(trusted||!resumePending)){
    // Safari needs a source scheduled during the actual gesture, not later in a fetch.
    if(trusted){try{const warm=ac.createBufferSource();warm.buffer=ac.createBuffer(1,1,ac.sampleRate);warm.connect(ac.destination);warm.onended=()=>warm.disconnect();warm.start(0)}catch{}}
    resumePending=true;
    Promise.resolve(ac.resume()).then(settled).catch(()=>{}).finally(()=>{resumePending=false;label()});
   }
  }catch{}
  if(trusted&&!webReady())primeMedia();
  settled();
 }
 function gesture(e){
  if(!e.isTrusted||e.target?.closest?.('#audioToggle'))return;
  unlock(false,true);
 }
 function bind(el){
  button=el;label();
  button.onclick=()=>{
   if(!enabled){enabled=true;try{localStorage.setItem('hockeySound','on')}catch{}unlock(true,true)}
   else if(!ready())unlock(true,true);
   else{enabled=false;testWanted=false;stop();try{localStorage.setItem('hockeySound','off')}catch{}}
   label();
  };
  // Pointer-down alone is insufficient on some iOS Telegram WebViews.
  for(const event of ['pointerdown','pointerup','touchend','click','keydown'])
   document.addEventListener(event,gesture,{capture:true,passive:true});
  document.addEventListener('visibilitychange',()=>{
   active=!document.hidden;
   if(!active){stop();try{ac?.suspend()?.catch(()=>{})}catch{}}
   else if(enabled)unlock(false,false);
  });
  window.addEventListener('pagehide',()=>{active=false;stop()});
  window.addEventListener('pageshow',()=>{active=true;if(enabled)unlock(false,false)});
 }
 function voice(isActive){
  if(voiceActive===!!isActive)return;voiceActive=!!isActive;
  try{if(navigator.audioSession)navigator.audioSession.type=voiceActive?'auto':enabled?'playback':'auto'}catch{}
 }
 return {bind,voice,unlock:()=>unlock(false,true),hit:()=>play('hit'),clap:()=>play('clap')};
})();
