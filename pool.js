'use strict';
const tg=window.Telegram?.WebApp;
const pageId=window.crypto?.randomUUID?.()??(Date.now().toString(36)+Math.random().toString(36).slice(2)+Math.random().toString(36).slice(2));
const $=id=>document.getElementById(id);
const num=n=>Number(n).toLocaleString('ar-SA',{maximumFractionDigits:0});
const roomFrom=()=>new URLSearchParams(location.search).get('room');
const W=840,H=420,R=9.6;
const pockets=[[6,6],[420,3],[834,6],[6,414],[420,417],[834,414]];
const colours=['#ecf0de','#e8aa18','#2855b0','#c52d32','#704992','#e4772c','#158049','#8c3332','#181819'];
const assets={music:'/arena/quiz-score-v2.mp3',clap:'/arena/applause-correct-v1.mp3',win:'/arena/applause-win-v1.mp3'};
let room=roomFrom(),state=null,deadline=0,seen=0,anim=null,waiting=null,busy=false,queued=null,terminal=false;
let paintPending=false,clockTimer=null;
let stateRead=null,shotSending=false,lastPaint='';
let placing=false,lastTurnKey='',lastChat='',angle=0,power=.95,notice='',until=0,lastClap=-Infinity;
let lastCueSeq=0,lastPocketSeq=0;
let audio,loop,loopGain,clipNodes=new Set(),samplePromises={},sampleRetryAt={},finalKey='',finalSoundTimer=0;
let audioResuming=null,audioActive=true,audioWarm=false,musicEpoch=0,audioShot=0,lastScheduledShot=0,shotAudioEpoch=0;
const shotNodes=new Set();
let sound=true;
try{sound=localStorage.poolSound!=='off';tg?.ready();tg?.expand();tg?.setHeaderColor?.('#071416')}catch{}
const table=$('table'),g=table.getContext('2d');
const defaultAngle=()=>window.matchMedia?.('(max-width:620px)')?.matches?90:0;
const cameraMenu=$('cameraMenu');
const camera={degrees:defaultAngle(),zoom:1,panX:0,panY:0,w:0,h:0,dpr:1};
function cameraMatrix(w,h,degrees,zoom,panX=0,panY=0){
 const rad=degrees*Math.PI/180,c=Math.cos(rad),s=Math.sin(rad);
 const bw=Math.abs(c)*(W+36)+Math.abs(s)*(H+36);
 const bh=Math.abs(s)*(W+36)+Math.abs(c)*(H+36);
 const scale=Math.max(.01,Math.min((w-8)/bw,(h-8)/bh))*zoom;
 const clamp=(v,lim)=>Math.max(-lim,Math.min(lim,v));
 const px=clamp(panX,Math.max(0,(bw*scale-w)/2));
 const py=clamp(panY,Math.max(0,(bh*scale-h)/2));
 return {rad,c,s,scale,x:w/2+px,y:h/2+py,px,py};
}
function projected(m,x,y){
 const a=(x-W/2)*m.scale,b=(y-H/2)*m.scale;
 return [m.x+a*m.c-b*m.s,m.y+a*m.s+b*m.c];
}
function cameraWorld(m,x,y){
 const dx=(x-m.x)/m.scale,dy=(y-m.y)/m.scale;
 return [W/2+dx*m.c+dy*m.s,H/2-dx*m.s+dy*m.c];
}
function sizeCamera(){
 const w=table.clientWidth||table.getBoundingClientRect().width,h=table.clientHeight||table.getBoundingClientRect().height;
 if(!w||!h)return;
 const dpr=Math.min(2,window.devicePixelRatio||1);
 if(camera.w!==w||camera.h!==h||camera.dpr!==dpr){
  if(camera.w&&camera.h){camera.panX*=w/camera.w;camera.panY*=h/camera.h}
  camera.w=w;camera.h=h;camera.dpr=dpr;table.width=Math.round(w*dpr);table.height=Math.round(h*dpr);
 }
}
function getCamera(){
 sizeCamera();
 const m=cameraMatrix(camera.w,camera.h,camera.degrees,camera.zoom,camera.panX,camera.panY);
 camera.panX=m.px;camera.panY=m.py;return m;
}
function cameraLabels(){
 $('viewAngle').value=String(camera.degrees);$('viewAngleValue').textContent=num(camera.degrees)+'°';
 $('viewZoom').value=String(Math.round(camera.zoom*100));
 $('viewZoomValue').textContent=camera.zoom.toLocaleString('ar-SA',{maximumFractionDigits:1})+'×';
}
function resizeView(zoom,anchorX,anchorY){
 const old=getCamera(),x=anchorX??camera.w/2,y=anchorY??camera.h/2;
 const world=cameraWorld(old,x,y);
 camera.zoom=Math.min(2.2,Math.max(1,zoom));
 const base=cameraMatrix(camera.w,camera.h,camera.degrees,camera.zoom);
 const [nx,ny]=projected(base,...world);
 camera.panX=x-nx;camera.panY=y-ny;getCamera();cameraLabels();requestPaint();
}
$('viewAngle').oninput=e=>{camera.degrees=Math.max(0,Math.min(180,Number(e.target.value)));getCamera();cameraLabels();requestPaint()};
$('viewZoom').oninput=e=>resizeView(Number(e.target.value)/100);
function resetView(){Object.assign(camera,{degrees:defaultAngle(),zoom:1,panX:0,panY:0});cameraLabels();requestPaint()}
$('viewReset').onclick=resetView;
cameraMenu.ontoggle=()=>{if(cameraMenu.open===false)resetView()};
cameraLabels();
const rules=$('rulesPanel');
function hideRules(){
 if(rules.close&&rules.open)rules.close();else rules.removeAttribute?.('open');
 document.body?.classList?.remove?.('rules-open');$('rulesButton').focus?.();
}
$('rulesButton').onclick=()=>{
 if(rules.open)return;
 if(rules.showModal)rules.showModal();else rules.setAttribute('open','');
 document.body?.classList?.add?.('rules-open');$('rulesClose').focus?.();
};
$('rulesClose').onclick=hideRules;
rules.addEventListener?.('cancel',e=>{e.preventDefault();hideRules()});
rules.addEventListener?.('click',e=>{if(e.target===rules){
 const box=rules.getBoundingClientRect();
 if(e.clientX<box.left||e.clientX>box.right||e.clientY<box.top||e.clientY>box.bottom)hideRules();
}});
const cloth=document.createElement('canvas');cloth.width=W;cloth.height=H;
const background=cloth.getContext('2d');
function buildCloth(){
 const green=background.createRadialGradient(400,205,28,414,213,523);
 green.addColorStop(0,'#267554');green.addColorStop(.72,'#195e43');green.addColorStop(1,'#103d30');
 background.fillStyle=green;background.fillRect(0,0,W,H);
 let rng=1234;
 for(let i=0;i<11600;i++){
  rng=(Math.imul(rng,1664525)+1013904223)>>>0;const x=rng%W;
  rng=(Math.imul(rng,1664525)+1013904223)>>>0;const y=rng%H;
  background.fillStyle=i%2?'#06181222':'#dff5c41c';background.fillRect(x,y,1+(i%3),1);
 }
 background.strokeStyle='#93ca7c55';background.lineWidth=2;
 background.strokeRect(12,12,W-24,H-24);
 background.strokeStyle='#081a1c66';background.lineWidth=6;background.strokeRect(3,3,W-6,H-6);
 for(const [x,y] of pockets){
  background.fillStyle='#0a1716';background.beginPath();background.arc(x,y,22,0,Math.PI*2);background.fill();
  background.fillStyle='#020807';background.beginPath();background.arc(x,y,16.3,0,Math.PI*2);background.fill();
 }
 for(const x of [105,210,315,525,630,735])for(const y of [8,412]){
  background.fillStyle='#deb679';background.beginPath();background.arc(x,y,2.1,0,Math.PI*2);background.fill();
 }
}
buildCloth();
function playBuffer(buffer,volume,delay=0,limit=0,shot=false){
 if(!buffer||!sound||audio?.state!=='running'||document.hidden||!audioActive)return;
 const t=audio.currentTime+delay,src=audio.createBufferSource(),gain=audio.createGain();
 src.buffer=buffer;src.connect(gain);gain.connect(audio.destination);gain.gain.setValueAtTime(volume,t);
 if(limit){
  gain.gain.setValueAtTime(volume,t+Math.max(0,limit-.24));
  gain.gain.linearRampToValueAtTime(.0001,t+limit);
 }
 clipNodes.add(src);if(shot)shotNodes.add(src);src.onended=()=>{clipNodes.delete(src);shotNodes.delete(src);src.disconnect();gain.disconnect()};
 if(limit)src.start(t,0,Math.min(limit,buffer.duration));else src.start(t);
}
function getClip(kind){
 if(!audio||performance.now()<(sampleRetryAt[kind]||0))return Promise.resolve(null);
 return samplePromises[kind]??=fetch(assets[kind],{credentials:'omit',signal:AbortSignal.timeout?.(12000)})
   .then(r=>{if(!r.ok)throw Error();return r.arrayBuffer()}).then(x=>audio.decodeAudioData(x))
   .then(x=>kind==='music'?smoothMusicLoop(x):x)
   .catch(()=>{delete samplePromises[kind];sampleRetryAt[kind]=performance.now()+15000;return null});
}
// The original MP3 fades to nearly silence before its end. Overlap the
// decoded tail/head once, so every loop stays continuous without downloads
// or extra nodes running for every repetition.
function smoothMusicLoop(track){
 const overlap=Math.min(Math.round(track.sampleRate*.45),Math.floor(track.length/4));
 if(overlap<2)return track;
 const length=track.length-overlap,out=audio.createBuffer(track.numberOfChannels,length,track.sampleRate);
 for(let c=0;c<track.numberOfChannels;c++){
  const original=track.getChannelData(c),data=out.getChannelData(c);
  data.set(original.subarray(0,length));
  for(let i=0;i<overlap;i++){
   const f=i/(overlap-1);
   data[i]=original[length+i]*Math.cos(f*Math.PI/2)+original[i]*Math.sin(f*Math.PI/2);
  }
 }
 return out;
}
function wantsMusic(){return sound&&audioActive&&!document.hidden&&state&&['ready','rolling','simulating'].includes(state.phase)}
function stopMusic(immediate=false){
 musicEpoch++;
 if(!loop)return;
 const ended=loop,gain=loopGain;loop=null;loopGain=null;
 try{
  if(immediate||audio.state!=='running')ended.stop();
  else{gain.gain.setTargetAtTime(.0001,audio.currentTime,.075);ended.stop(audio.currentTime+.24)}
 }catch{}
}
async function syncMusic(){
 if(!wantsMusic()){if(loop)stopMusic();return}
 // A phone audio interruption can temporarily suspend the context.
 // Keep the same loop node and its playback position instead of recreating
 // it on every state poll, and restore it when the browser permits playback.
 if(audio?.state!=='running'||loop)return;
 const epoch=musicEpoch,track=await getClip('music');
 if(!track||loop||epoch!==musicEpoch||!wantsMusic()||audio?.state!=='running')return;
 const source=audio.createBufferSource(),gain=audio.createGain();
 source.buffer=track;source.loop=true;gain.gain.value=.14;source.connect(gain);gain.connect(audio.destination);
 source.onended=()=>{if(loop===source){loop=null;loopGain=null;void syncMusic()}source.disconnect();gain.disconnect()};
 loop=source;loopGain=gain;source.start();
}
function warmAudio(){
 if(!sound||!audioActive||document.hidden||audio?.state!=='running')return;
 if(!audioWarm){
  audioWarm=true;
  for(const k of ['cue','ball','pocket'])impactSample(k);
  void getClip('clap');void getClip('win');
 }
 void syncMusic();schedulePoolAudio();
}
function unlock(){
 if(!sound||!audioActive||document.hidden)return;
 try{
  if(!audio){
   audio=new (window.AudioContext||window.webkitAudioContext)();
   audio.addEventListener?.('statechange',()=>{if(audio.state==='running')warmAudio();else stopShotAudio()});
  }
  if(audio.state==='running'){warmAudio();return}
  if(!audioResuming){
   const ctx=audio;
   // Call resume synchronously during the actual user gesture (iOS).
   const attempt=ctx.resume();
   audioResuming=Promise.resolve(attempt).then(warmAudio).catch(()=>{}).finally(()=>{audioResuming=null});
  }
 }catch{}
}
function audioOff(){
 clearTimeout(finalSoundTimer);
 stopShotAudio();for(const n of clipNodes)try{n.stop()}catch{}
 clipNodes.clear();stopMusic(true);
}
// Short, original percussive samples. Cache once so collisions don't synthesize on a render frame.
const impactSamples=new Map();
function impactSample(kind){
 if(!audio?.createBuffer)return null;
 if(impactSamples.has(kind))return impactSamples.get(kind);
 const sr=audio.sampleRate,cue=kind==='cue',pocket=kind==='pocket';
 const len=Math.round(sr*(pocket?.105:.064)),clip=audio.createBuffer(1,len,sr),data=clip.getChannelData(0);
 let seed=cue?571:pocket?821:439,prev=0,low=0;
 for(let i=0;i<len;i++){
  const t=i/sr;
  seed=(Math.imul(seed,1664525)+1013904223)>>>0;
  const n=(seed/2147483648)-1,edge=n-prev;prev=n;low+=.14*(n-low);
  const a=Math.min(1,t*5200);
  const mode=(hz,rate,amp)=>amp*Math.sin(2*Math.PI*hz*t)*Math.exp(-t*rate);
  const transient=pocket?low*.30*Math.exp(-t*70):edge*.24*Math.exp(-t*1100);
  data[i]=a*(transient+(
   pocket?mode(108,46,.35)+mode(232,82,.22)+mode(469,140,.09):
   cue?mode(465,123,.38)+mode(1280,189,.27)+mode(3225,510,.13):
   mode(960,187,.35)+mode(2270,299,.25)+mode(4250,602,.11)
  ));
 }
 impactSamples.set(kind,clip);return clip;
}
function impact(magnitude,kind='ball',delay=0){
 if(!sound||audio?.state!=='running'||document.hidden||!audioActive)return;
 playBuffer(impactSample(kind),.22+.49*Math.min(1,Math.max(0,Number(magnitude)||0)),delay,0,true);
}
let warningKey='',lastWarning=11;
function countdownSound(seconds){
 if(!sound||audio?.state!=='running'||document.hidden||!audioActive)return;
 const start=audio.currentTime;
 for(const [hz,volume,shift] of (seconds===0?[[233,.27,0],[520,.23,.06]]:seconds<=3?[[1040,.26,0],[1440,.16,.085]]:[[1040,.30,0]])){
  const t=start+shift,o=audio.createOscillator(),gain=audio.createGain();
  o.type='sine';o.frequency.setValueAtTime(hz,t);
  o.frequency.exponentialRampToValueAtTime(hz*.78,t+.13);
  gain.gain.setValueAtTime(.001,t);gain.gain.linearRampToValueAtTime(volume,t+.017);
  gain.gain.exponentialRampToValueAtTime(.001,t+.17);
  o.connect(gain);gain.connect(audio.destination);o.start(t);o.stop(t+.18);
  o.onended=()=>{o.disconnect();gain.disconnect()};
 }
 if(loopGain)loopGain.gain.setTargetAtTime(.10,start,.08);
}
function warnClock(s,seconds){
 if(s.phase==='ready'){
  const key=[s.room,s.shotSeq,s.turnName].join('/');
  if(key!==warningKey){
   warningKey=key;lastWarning=11;
   if(loopGain&&audio)loopGain.gain.setTargetAtTime(.14,audio.currentTime,.12);
  }
  if(s.timerHuman!==false&&seconds<=10&&seconds<lastWarning){lastWarning=seconds;countdownSound(seconds)}
 }else if(s.autoShot&&lastWarning!==0){
  lastWarning=0;countdownSound(0);
 }
}
function clap(delay=0){
 const now=performance.now(),scheduled=now+1000*delay;
 if(!sound||!audio||scheduled-lastClap<900)return;
 lastClap=scheduled;
 const thisRoom=room,epoch=shotAudioEpoch;
 getClip('clap').then(b=>{
  if(room===thisRoom&&shotAudioEpoch===epoch&&performance.now()-scheduled<350)
   playBuffer(b,.45,Math.max(0,(scheduled-performance.now())/1000),1.45,true);
 });
}
function stopShotAudio(){
 for(const src of shotNodes){try{src.stop()}catch{}clipNodes.delete(src)}
 shotNodes.clear();audioShot=0;shotAudioEpoch++;lastClap=-Infinity;
 const first=anim?.events?.find(e=>e[1]==='pocket'&&(anim.applause?.includes(e[2])||(e[2]!==0&&!anim.applause&&anim.legit)))?.[0];
 if(lastPocketSeq===seen&&first!=null&&first>(performance.now()-anim.started)/1000)lastPocketSeq=0;
}
function schedulePoolAudio(){
 if(!sound||audio?.state!=='running'||!audioActive||document.hidden||state?.phase!=='rolling'||!anim||audioShot===seen)return;
 const elapsed=Math.max(0,(performance.now()-anim.started)/1000);
 if(elapsed>anim.duration+.12)return;
 const lateLimit=lastScheduledShot===seen?.12:.40;
 audioShot=lastScheduledShot=seen;
 let overdue=0;
 const cue=state.shotAudio;
 if(cue&&lastCueSeq!==cue.seq&&elapsed<.60){lastCueSeq=cue.seq;impact(cue.power,'cue')}
 for(const [at,type,val] of anim.events||[]){
  if(at<elapsed-lateLimit)continue;
  const delay=at<elapsed?Math.min(.09,overdue++*.018):at-elapsed;
  if(type==='hit')impact(val,'ball',delay);
  else if(type==='pocket'){
   impact(.6,'pocket',delay);
   if(anim.applause?.includes(val)||(val!==0&&!anim.applause&&anim.legit)){
    lastPocketSeq=seen;clap(delay);
   }
  }
 }
}
function labelSound(){
 $('sound').setAttribute('aria-pressed',String(sound));$('sound').textContent=sound?'🔊 الصوت':'🔇 الصوت';
}
$('sound').onclick=()=>{sound=!sound;labelSound();try{localStorage.poolSound=sound?'on':'off'}catch{}if(sound)unlock();else audioOff()};
labelSound();
function tell(text,ms=4300){notice=text||'';until=performance.now()+ms;$('notice').textContent=notice;syncClock()}
function ballArt(g,n){
 g.save();
 g.fillStyle='#0007';g.beginPath();g.ellipse(2,3,R*.98,R*.78,0,0,Math.PI*2);g.fill();
 const c=n>=9?colours[n-8]:colours[n];g.beginPath();g.arc(0,0,R,0,Math.PI*2);g.clip();
 g.fillStyle=n>=9?'#eee9dc':c;g.fillRect(-R,-R,2*R,2*R);
 if(n>=9){g.fillStyle=c;g.fillRect(-R,-5,2*R,10)}
 const light=g.createRadialGradient(-3.9,-4.8,0,-2.1,-2.4,R*1.55);
 light.addColorStop(0,'#ffffffa0');light.addColorStop(.34,'#ffffff16');light.addColorStop(.81,'#00000019');light.addColorStop(1,'#000b');
 g.fillStyle=light;g.fillRect(-R,-R,2*R,2*R);
 if(n){
  g.beginPath();g.arc(0,0,4.5,0,Math.PI*2);g.fillStyle='#f4efdd';g.fill();
  g.fillStyle='#111';g.textAlign='center';g.textBaseline='middle';g.font='bold 6.5px system-ui';g.fillText(String(n),0,.3);
 }
 g.restore();
}
const ballSprites=new Map();
function drawBall(n,x,y,visible=1){
 let sprite=ballSprites.get(n);
 if(!sprite){
  sprite=document.createElement('canvas');sprite.width=56;sprite.height=56;
  const paint=sprite.getContext('2d');paint.translate(28,28);paint.scale(2,2);
  ballArt(paint,n);ballSprites.set(n,sprite);
 }
 if(visible<1){g.save();g.globalAlpha=visible;const r=14*(.55+.45*visible);g.drawImage(sprite,x-r,y-r,2*r,2*r);g.restore()}
 else g.drawImage(sprite,x-14,y-14,28,28);
}
function pocketLabels(m,pocket){
 for(let i=0;i<pockets.length;i++){
  const [x,y]=pockets[i],a=x<20?x+22:x>W-20?x-22:x,b=y<20?y+24:y-24,k=i===Number(pocket)&&pocket!=='';
  g.save();g.translate(a,b);g.rotate(-m.rad);
  g.beginPath();g.arc(0,0,11,0,Math.PI*2);
  g.fillStyle=k?'#f4d390':'#061813cf';g.fill();
  g.fillStyle=k?'#18221a':'#fff2cd';g.textAlign='center';g.textBaseline='middle';g.font='700 13px system-ui';g.fillText(num(i+1),0,0);g.restore();
 }
}
function animateShot(timestamp){
 if(!anim)return state?.balls||[];
 const elapsed=(timestamp-anim.started)/1000;
 const frames=anim.frames;
 if(elapsed>=anim.duration)return frames[frames.length-1]||[];
 const ix=Math.max(0,Math.min(frames.length-2,elapsed/anim.duration*(frames.length-1)));
 const i=Math.floor(ix),p=ix-i;
 if(anim.cacheIndex!==i){anim.cacheIndex=i;anim.after=new Map(frames[i+1].map(x=>[x[0],x]));}
 const after=anim.after;
 return frames[i].map(([n,x,y])=>{
  const b=after.get(n);if(b)return [n,x+(b[1]-x)*p,y+(b[2]-y)*p];
  const near=pockets.reduce((a,c)=>Math.hypot(c[0]-x,c[1]-y)<Math.hypot(a[0]-x,a[1]-y)?c:a);
  return [n,x+(near[0]-x)*p,y+(near[1]-y)*p,1-p];
 });
}
function requestPaint(){
 if(paintPending||document.hidden||!state||$('game').hidden)return;
 paintPending=true;requestAnimationFrame(draw);
}
function draw(t){
 paintPending=false;
 if(document.hidden)return;
 if(g&&state&&state.phase!=='lobby'&&!$('game').hidden){
  const m=getCamera();
  const paintKey=[state.room,state.phase,state.shotSeq,state.turn,state.ballInHand,placing,camera.w,camera.h,camera.dpr,m.x,m.y,m.rad,m.scale,angle,power,$('pocket').value,$('ball').value,...state.balls.flat()].join('/');
  if(paintKey!==lastPaint||state.phase==='rolling'){
   lastPaint=paintKey;
  g.setTransform(camera.dpr,0,0,camera.dpr,0,0);g.clearRect(0,0,camera.w,camera.h);
  const outer=g.createRadialGradient(camera.w*.5,camera.h*.4,15,camera.w*.5,camera.h*.5,Math.max(camera.w,camera.h)*.68);
  outer.addColorStop(0,'#112a24');outer.addColorStop(1,'#030a0a');
  g.fillStyle=outer;g.fillRect(0,0,camera.w,camera.h);
  g.save();g.translate(m.x,m.y);g.rotate(m.rad);g.scale(m.scale,m.scale);g.translate(-W/2,-H/2);
  g.shadowColor='#000b';g.shadowBlur=18;g.shadowOffsetY=6;
  const wood=g.createLinearGradient(0,-18,W*.22,H+18);
  wood.addColorStop(0,'#9c6740');wood.addColorStop(.38,'#56321e');wood.addColorStop(.59,'#774c30');wood.addColorStop(1,'#30190f');
  g.fillStyle=wood;g.beginPath();if(g.roundRect)g.roundRect(-17,-17,W+34,H+34,20);else g.rect(-17,-17,W+34,H+34);g.fill();
  g.shadowBlur=0;g.shadowOffsetY=0;
  g.strokeStyle='#d4a76b77';g.lineWidth=2;g.stroke();
  g.drawImage(cloth,0,0);
  const balls=(state.phase==='rolling'&&anim)?animateShot(t):state.balls;
  if(state.breaking){g.strokeStyle='#a8ceab66';g.setLineDash([7,7]);g.beginPath();g.moveTo(210,18);g.lineTo(210,402);g.stroke();g.setLineDash([])}
  const pocket=$('pocket').value;
  if(state.turn&&pocket!==''&&!state.breaking&&state.phase==='ready'){
   let [x,y]=pockets[Number(pocket)];g.strokeStyle='#ffdb86';g.lineWidth=3;g.beginPath();g.arc(x,y,24,0,Math.PI*2);g.stroke();
  }
  if(state.turn&&state.phase==='ready'&&!placing){
   const white=balls.find(b=>b[0]===0);
   if(white){
    const [,x,y]=white, ux=Math.cos(angle),uy=Math.sin(angle);
    let reach=560;
    for(const [n,bx,by] of balls){
     if(!n)continue;const dx=bx-x,dy=by-y,forward=dx*ux+dy*uy;
     const cross=dx*uy-dy*ux;
     if(forward>0&&Math.abs(cross)<2*R)reach=Math.min(reach,forward-Math.sqrt((2*R)**2-cross*cross));
    }
    g.save();g.strokeStyle='#e9f4cd88';g.lineWidth=2;g.setLineDash([7,8]);g.beginPath();g.moveTo(x+ux*(R+3),y+uy*(R+3));
    g.lineTo(x+ux*Math.max(R+3,reach),y+uy*Math.max(R+3,reach));g.stroke();g.setLineDash([]);
    g.translate(x,y);g.rotate(angle);
    const shift=18+16*power;
    const stick=g.createLinearGradient(0,-5,0,5);stick.addColorStop(0,'#6e4224');stick.addColorStop(.45,'#d2a673');stick.addColorStop(1,'#634328');
    g.fillStyle=stick;g.beginPath();g.moveTo(-shift,-2.8);g.lineTo(-shift-185,-6);g.lineTo(-shift-185,6);g.lineTo(-shift,2.8);g.fill();
    g.fillStyle='#668bae';g.fillRect(-shift,-2.8,4.5,5.6);g.restore();
   }
  }
  for(const [n,x,y,visible] of balls)drawBall(n,x,y,visible);
  if(state.turn&&!state.breaking&&state.phase==='ready'&&!placing){
   pocketLabels(m,pocket);
   const target=balls.find(b=>String(b[0])===$('ball').value);
   if(target){g.strokeStyle='#ffdb86';g.lineWidth=2.6;g.beginPath();g.arc(target[1],target[2],R+3.5,0,Math.PI*2);g.stroke()}
  }
  g.restore();
  }
 }
 if(state?.phase==='rolling'&&anim&&t-anim.started<1000*(anim.duration+.07))requestPaint();
}
function syncClock(){
 clearTimeout(clockTimer);clockTimer=null;
 if(document.hidden||!state)return;
 const t=performance.now(), ready=state.phase==='ready', paused=state.phase==='paused';
 const seconds=paused?state.left:Math.max(0,Math.ceil((deadline-t)/1000));
 const time=ready||paused?num(seconds)+' ث':state.autoShot?'ضربة تلقائية':'';
 const timer=$('clock');
 if(timer.textContent!==time)timer.textContent=time;
 timer.classList.toggle('urgent',ready&&seconds<=10);
 timer.classList.toggle('frozen',paused);warnClock(state,seconds);
 if(notice&&t>=until){notice='';$('notice').textContent=state.note||''}
 const nextSecond=ready&&seconds>0?deadline-t-(seconds-1)*1000+12:Infinity;
 const nextNotice=notice?until-t+12:Infinity;
 const next=Math.min(nextSecond,nextNotice);
 if(Number.isFinite(next))clockTimer=setTimeout(syncClock,Math.max(24,next));
}
if(typeof ResizeObserver==='function')new ResizeObserver(requestPaint).observe(table);
window.addEventListener('resize',requestPaint,{passive:true});
function groupLabel(x){return x==='solids'?'كرات سادة':x==='stripes'?'كرات مخططة':'الطاولة مفتوحة'}
function validBalls(s){
 return s.balls.map(a=>a[0]).filter(n=>{
  if(!n)return false;
  if(!s.group)return n!==8;
  const mine=m=>s.group==='solids'?m>=1&&m<=7:m>=9;
  if(n===8)return !s.balls.some(a=>mine(a[0]));
  return mine(n);
 });
}
function renderChat(items){
 $('chat').hidden=!items;
 if(!items){lastChat='';$('messages').replaceChildren();$('message').value='';return}
 const signature=JSON.stringify(items);
 if(signature===lastChat)return;
 lastChat=signature;
 $('messages').replaceChildren(...items.map(m=>{
  const div=document.createElement('div');div.className=m.mine?'bubble mine':'bubble';div.textContent=m.text;return div;
 }));
 $('messages').scrollTop=$('messages').scrollHeight;
}
function paintShot(){
 const button=$('shoot');
 button.disabled=shotSending||state?.phase!=='ready'||!state.turn||placing;
 button.textContent=shotSending?'جارٍ التسديد…':'سدّد';
 button.setAttribute('aria-busy',String(shotSending));
}
function paintTarget(){
 if(!state)return;
 const b=$('ball').value,p=$('pocket').value,hasBall=b!==''&&b!==undefined,hasPocket=p!==''&&p!==undefined;
 const hint=$('hint');
 hint.textContent=placing?'المس مكانًا خاليًا لوضع البيضاء.':state.breaking?'المس الطاولة للتصويب، ثم اضغط «سدّد».':
  hasBall&&!hasPocket?'حدّد الجيب بلمسه أو اختره يدويًا.':!hasBall&&hasPocket?'حدّد الكرة بلمسها أو اخترها يدويًا.':
  hasBall&&hasPocket?'تم تحديد الكرة والجيب. اضبط قوتك وسدّد.':'المس الطاولة للتصويب، أو حدّد الكرة والجيب بلمسهما.';
 $('targetSummary').textContent=(hasBall?'الكرة '+num(b):'')+(hasBall&&hasPocket?' · ':'')+(hasPocket?'الجيب '+num(Number(p)+1):'')||'ضربة أمان · بدون تحديد';
 $('clearTarget').hidden=!hasBall&&!hasPocket;
 requestPaint();
}
$('ball').onchange=paintTarget;$('pocket').onchange=paintTarget;
$('clearTarget').onclick=()=>{$('ball').value='';$('pocket').value='';paintTarget()};
function render(){
 const s=state;
 if(!s)return;
 window.GameLeaderboard?.show(s,s.room||room);
 const usageBadge=$('gamePlayerCount'),usageCount=s.playerCount;
 if(usageBadge&&Number.isInteger(usageCount)&&usageCount>=0){
   usageBadge.hidden=false;
   usageBadge.textContent='عدد اللاعبين: '+usageCount.toLocaleString('ar-SA');
 }
 window.ArcadeInvite?.show(s.invite);
 if(!notice)$('notice').textContent=s.note||'';
 const lobby=s.phase==='lobby',end=s.phase==='finished',ready=s.phase==='ready';
 $('lobby').hidden=!lobby;$('game').hidden=lobby||end;$('result').hidden=!end;
 document.body?.classList?.toggle('match-active',!lobby&&!end);
 if(lobby){
  $('lobbyTitle').textContent=s.host?'اختر خصمك':'تحدي البلياردو في القروب';
  $('lobbyInfo').textContent=s.mode==='human'?'بانتظار لاعب من القروب.':s.privateSolo?'اللعب ضد الكمبيوتر؛ أول من ينهي ٨ قانونيًا يفوز.':'اللعب ضد لاعب أو الكمبيوتر؛ أول من ينهي ٨ قانونيًا يفوز.';
  const canChangeGroupMode=s.member&&s.count===1;
  $('human').hidden=!!s.privateSolo||!s.host||!canChangeGroupMode||s.mode==='human';
  $('computer').hidden=!s.host||(!s.privateSolo&&!canChangeGroupMode);$('cancel').hidden=!s.host;
  $('join').hidden=s.member||s.mode!=='human'||s.count!==1;$('invite').hidden=!s.host||s.invitePosted||s.mode!=='human';
 }
 $('myName').textContent=s.myName;$('theirName').textContent=s.otherName;
 $('myPots').textContent=num(s.myPots??0)+' كرة';$('theirPots').textContent=num(s.otherPots??0)+' كرة';
 $('myGroup').textContent=groupLabel(s.group);$('theirGroup').textContent=groupLabel(s.otherGroup);
 $('myCard').classList.toggle('on',s.turn);$('theirCard').classList.toggle('on',!s.turn);
 $('turn').textContent=s.phase==='paused'?'⏸️ توقف مؤقت':s.phase==='rolling'||s.phase==='simulating'?(s.autoShot?'انتهى الوقت · ضربة تلقائية':'الكرات تتحرك…'):s.turn?'دورك':'الدور لـ '+s.turnName;
 $('controls').hidden=!ready||!s.turn;$('calls').hidden=s.breaking;
 paintShot();
 $('place').hidden=!ready||!s.turn||!s.ballInHand;$('place').setAttribute('aria-pressed',String(placing));
 $('pause').hidden=!ready;$('resume').hidden=s.phase!=='paused';$('resign').hidden=!ready&&s.phase!=='paused';

 const balls=validBalls(s), ball=$('ball'),previousBall=ball.value;
 if(ball.dataset.keys!==balls.join(',')){
  ball.dataset.keys=balls.join(',');
  const spare=new Option('بدون تحديد · أمان','');
  ball.replaceChildren(spare,...balls.map(n=>new Option(num(n),String(n))));
  if(balls.includes(Number(previousBall)))ball.value=previousBall;
 }
 paintTarget();
 if(end){
  $('resultTitle').textContent=s.result.won?'🏆 فزت بالبلياردو':s.result.hasWinner?'الفائز: '+s.result.name:'انتهت المباراة';
  $('resultText').textContent=s.result.reason+(s.result.points>0?' · حُدّث رصيد نقاط الجولة.':'');
  $('replay').hidden=!s.canReplay;
 }
 renderChat(s.chat);
}
function expandMotion(motion){
 if(motion.encoding!=='delta1')return motion;
 const positions=new Map();
 return {...motion,frames:motion.frames.map(delta=>{
  for(const row of delta){if(row.length===1)positions.delete(row[0]);else positions.set(row[0],row)}
  return Array.from(positions.values()).sort((a,b)=>a[0]-b[0]);
 })};
}
function apply(s){
 const before=state;
 const same=before?.room===s.room;
 if(!same){audioOff();placing=false;anim=null;seen=0;lastTurnKey='';lastChat='';finalKey='';lastCueSeq=0;lastPocketSeq=0;lastScheduledShot=0;room=s.room}
 if(s.motion&&seen!==s.shotSeq){
  stopShotAudio();const start=performance.now()-(s.elapsed||0)*1000;
  anim={...expandMotion(s.motion),started:start,index:0};seen=s.shotSeq;
 }
 const shotAudio=s.shotAudio;
 if(shotAudio){
  if(!anim&&shotAudio.seq!==lastCueSeq){lastCueSeq=shotAudio.seq;if(shotAudio.elapsed<.40)impact(shotAudio.power,'cue')}
  if(s.phase!=='rolling'&&shotAudio.potted>0&&shotAudio.seq!==lastPocketSeq){
   lastPocketSeq=shotAudio.seq;clap();
  }
 }
 if(s.phase!=='rolling')anim=null;
 if(s.phase==='ready'){
  const k=[s.turn,s.shotSeq,s.breaking,s.ballInHand].join('/');
  if(k!==lastTurnKey){
   placing=false;$('ball').value='';$('pocket').value='';
   if(s.turn){power=s.breaking?.95:.53;$('power').value=String(Math.round(power*100));$('powerValue').textContent=num(power*100)+'٪'}
   lastTurnKey=k;
  }
 }
 deadline=performance.now()+(s.leftMs??s.left*1000);state=s;schedulePoolAudio();render();syncClock();requestPaint();void syncMusic();
 if(s.phase==='finished'&&s.result?.hasWinner&&finalKey!==s.room){finalKey=s.room;void announce(s)}
}
async function announce(s){
 if(!sound||!audio||document.hidden)return;
 void getClip('win').then(b=>{if(state?.room===s.room&&state.phase==='finished')playBuffer(b,.72)});
 try{
  const data=await send('announce',{});
  if(!data.audio||state?.room!==s.room||!sound)return;
  const bytes=Uint8Array.from(atob(data.audio),c=>c.charCodeAt(0));
  const clip=await audio.decodeAudioData(bytes.buffer);
  if(state?.room===s.room&&state.phase==='finished')playBuffer(clip,.87,0.35);
 }catch{}
}
async function send(action,extra,keepalive=false,signal){
 const r=await fetch('/api/arena',{method:'POST',credentials:'omit',cache:'no-store',keepalive,
  headers:{'Content-Type':'application/json','X-Telegram-Init-Data':tg.initData},
  body:JSON.stringify({room,action,page:pageId,rev:state?.rev,seen,motionEncoding:'delta1',...extra}),signal:signal||AbortSignal.timeout?.(8500)});
 const data=await r.json();
 if(!r.ok){if(action==='state'&&!signal?.aborted&&[401,403,410].includes(r.status)){state=null;terminal=true;audioOff();window.ArcadeInvite?.show(null);window.GameLeaderboard?.show(null);for(const id of ['lobby','game','chat','result'])$(id).hidden=true;}throw Error(data.error||'تعذّر تحديث الطاولة.')}
 return data;
}
function pollDelay(s){
 if(s?.phase==='simulating')return 240;
 if(s?.phase==='rolling')return 380;
 if(s?.phase==='finished')return 3200;
 if(s?.phase==='ready'&&!s.turn)return 500;
 return 700;
}
function planRefresh(){
 clearTimeout(waiting);
 if(!terminal&&!document.hidden&&!busy&&!stateRead)
  waiting=setTimeout(()=>go(),pollDelay(state));
}
async function go(action='state',extra={}){
 if(terminal||!room||!tg?.initData||document.hidden)return;
 if(action==='state'){
  if(busy||stateRead)return;
  const pending=new AbortController();stateRead=pending;
  const timeout=setTimeout(()=>pending.abort(),5000);
  try{
   const value=await send(action,extra,false,pending.signal);
   if(stateRead===pending&&!pending.signal.aborted)apply(value);
  }catch(e){if(stateRead===pending&&!pending.signal.aborted)tell(e.message==='Failed to fetch'?'الاتصال متقطع، نعيد المحاولة.':e.message)}
  finally{
   clearTimeout(timeout);
   if(stateRead===pending){stateRead=null;planRefresh()}
  }
  return;
 }
 if(busy){if(action!=='shoot')queued={action,extra,rev:state?.rev,room};return}
 const pending=stateRead;stateRead=null;pending?.abort();
 busy=true;clearTimeout(waiting);
 if(action==='shoot'){shotSending=true;paintShot()}
 try{
  const value=await send(action,extra);
  if(value.go&&value.state){
   const url=new URL(location.href);url.searchParams.set('room',value.go);history.replaceState(null,'',url);
   apply(value.state);
  }else apply(value);
  if(action==='chat'&&$('message').value.trim()===extra.text)$('message').value='';
 }catch(e){tell(e.message==='Failed to fetch'?'الاتصال متقطع، نعيد المحاولة.':e.message);}
 finally{
  busy=false;if(action==='shoot'){shotSending=false;paintShot()}
  const next=queued;queued=null;
  if(next&&next.room===room)void go(next.action,{...next.extra,rev:next.rev});
  else planRefresh();
 }
}
for(const button of document.querySelectorAll('[data-action]')){
 button.onclick=()=>{
  unlock();const action=button.dataset.action;
  if(action==='resign'||action==='cancel'){
   const msg=action==='resign'?'تنسحب الآن ويُحتسب الفوز للمنافس؟':'تلغي الطاولة؟';
   if(tg?.showConfirm)tg.showConfirm(msg,ok=>{if(ok)void go(action)});
   else if(window.confirm(msg))void go(action);
   return;
  }
  void go(action);
 };
}
$('exit').onclick=()=>tg?.close();
$('place').onclick=()=>{posing();};
function posing(){unlock();placing=!placing;render();requestPaint()}
$('angle').oninput=e=>{angle=Number(e.target.value)*Math.PI/180;requestPaint()};
$('power').oninput=e=>{power=Number(e.target.value)/100;$('powerValue').textContent=num(power*100)+'٪';requestPaint()};
function aimAt(px,py,preview=false){
 if(state?.phase!=='ready'||!state.turn||busy)return;
 const [x,y]=cameraWorld(getCamera(),px,py);
 if(x<-13||x>W+13||y<-13||y>H+13)return;
 if(placing){if(preview)return;placing=false;render();requestPaint();void go('place',{x,y});return}
 if(!preview&&!state.breaking){
  const idx=pockets.findIndex(([u,v])=>Math.hypot(x-u,y-v)<43);
  if(idx>=0){$('pocket').value=String(idx);paintTarget();return}
  const valid=new Set(validBalls(state));
  const target=state.balls.filter(([n])=>valid.has(n)).map(([n,a,b])=>[n,Math.hypot(x-a,y-b)]).sort((a,b)=>a[1]-b[1])[0];
  if(target&&target[1]<Math.min(29,Math.max(19,13/getCamera().scale))){$('ball').value=String(target[0]);paintTarget()}

 }
 const white=state.balls.find(b=>b[0]===0);
 if(white){angle=Math.atan2(y-white[2],x-white[1]);$('angle').value=String(angle*180/Math.PI);requestPaint()}
}
const touches=new Map();
let moved=false,multitouch=false,initialAngle=0;
function at(e){
 const r=table.getBoundingClientRect();
 return [e.clientX-r.left,e.clientY-r.top];
}
table.onpointerdown=e=>{
 unlock();
 if(!touches.size){moved=false;multitouch=false;initialAngle=angle;}
 const point=at(e);touches.set(e.pointerId,point);
 if(touches.size>1){
  moved=true;
  if(!multitouch){angle=initialAngle;$('angle').value=String(angle*180/Math.PI);requestPaint()}
  multitouch=true;
 }else if(camera.zoom<=1)aimAt(...point,true);
 try{table.setPointerCapture?.(e.pointerId)}catch{}
};
table.onpointermove=e=>{
 const prev=touches.get(e.pointerId);if(!prev)return;
 const point=at(e);
 const other=[...touches].find(([id])=>id!==e.pointerId)?.[1];
 if(other){
  if(!cameraMenu.open)return;
  const a=Math.hypot(prev[0]-other[0],prev[1]-other[1]),b=Math.hypot(point[0]-other[0],point[1]-other[1]);
  if(a>3&&b>3)resizeView(camera.zoom*b/a,(point[0]+other[0])/2,(point[1]+other[1])/2);
  touches.set(e.pointerId,point);moved=true;
 }else{
  const dx=point[0]-prev[0],dy=point[1]-prev[1];
  if(camera.zoom>1&&(moved||Math.hypot(dx,dy)>3)){
   camera.panX+=dx;camera.panY+=dy;getCamera();requestPaint();touches.set(e.pointerId,point);moved=true;
  }else if(camera.zoom<=1&&!multitouch){touches.set(e.pointerId,point);if(Math.hypot(dx,dy)>4)moved=true;aimAt(...point,true)}
 }
};
table.onpointerup=e=>{
 if(!touches.has(e.pointerId))return;
 touches.delete(e.pointerId);
 if(!touches.size&&!multitouch&&(!moved||camera.zoom<=1))aimAt(...at(e));
};
table.onpointercancel=e=>{touches.delete(e.pointerId);moved=true;multitouch=true};
$('shoot').onclick=()=>{
 unlock();
 if(!state?.turn||state.phase!=='ready'||placing||busy||shotSending)return;
 const ball=$('ball').value,pocket=$('pocket').value;
 if(!state.breaking&&((ball==='')!==(pocket===''))){tell('حدّد الكرة والجيب معًا، أو اترك الحقلين لضربة أمان.');return}
 void go('shoot',{angle,power,ball:!state.breaking&&ball!==''?Number(ball):null,pocket:!state.breaking&&pocket!==''?Number(pocket):null});
};
$('chatForm').onsubmit=e=>{e.preventDefault();const text=$('message').value.trim();if(text)void go('chat',{text})};
window.addEventListener('pagehide',event=>{
 if(!event.persisted&&room&&tg?.initData&&state?.member&&state.phase!=='finished')
  send('close_page',{closeMatch:room},true).catch(()=>{});
 audioActive=false;audioOff();
});
window.addEventListener('pageshow',()=>{audioActive=true;if(!document.hidden&&audio)unlock()});
document.addEventListener('visibilitychange',()=>{
 clearTimeout(waiting);
 if(document.hidden){
  audioActive=false;audioOff();audio?.suspend().catch(()=>{}).finally(()=>{if(audioActive&&!document.hidden&&sound)unlock()});
 }else{audioActive=true;if(audio)unlock();requestPaint();void go()}
 syncClock();
});
// Retry on later trusted user gestures if iOS declined autoplay or a call
// interrupted the WebView. No extra requests after the samples are warm.
document.addEventListener('pointerdown',unlock,{capture:true,passive:true});
document.addEventListener('pointerup',unlock,{capture:true,passive:true});
document.addEventListener('touchend',unlock,{capture:true,passive:true});
document.addEventListener('keydown',unlock,{capture:true});
if(!room||!tg?.initData)tell('افتح البلياردو من زر الألعاب التفاعلية في قروب تيليجرام.',86400000);
else void go();

window.AppsNavigation?.beforeLeave(()=>{
 if(terminal||!tg?.initData||!room)return true;
 if(busy||!state&&stateRead){tell('لحظة، انتظر اكتمال الطلب قبل الرجوع.');return false}
 if(!state?.member||state.phase==='finished')return true;
 return window.AppsNavigation.confirm(state.phase==='lobby'?'الرجوع يلغي هذه الطاولة. تريد المتابعة؟':'الرجوع الآن يُعد انسحابًا ويُنهي المباراة. تريد المتابعة؟');
});
