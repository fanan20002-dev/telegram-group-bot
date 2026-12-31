'use strict';
const $=id=>document.getElementById(id),tg=window.Telegram?.WebApp;
const W=1000,H=540,R=45,PUCK=24,PX=54,PY=70,CW=W+2*PX,CH=H+2*PY,MAX_PADDLE_SPEED=2400;
const canvas=$('board'),ctx=canvas.getContext('2d');
const pageId=window.crypto?.randomUUID?.()??Date.now().toString(36)+Math.random().toString(36).slice(2)+Math.random().toString(36).slice(2);
let room=new URL(location.href).searchParams.get('room'),state,frame,fromFrame,frameAt=0,target=null,pointer=null,mine=-1;
let frameSpan=.12,inputSeq=0,inputAck=0,lastPollStart=-Infinity,lastAuthority=null,lastVisualPuck=null;
let terminal=false,busy=false,pending=null,timer,animation,chatOpen=false,voiceOpen=false,chatSignature='',rosterSignature='',lastDetail=0;
let simulation=null,simTick=0,simAt=0,simCarry=0,netRtt=180,localOnly=false,practicePending=null,practiceSending=false;
let liveSocket=null,streamReady=false,streamRetryAt=0,streamPing=null,streamMoveTimer=null,streamLastMove=-Infinity;
let portrait=matchMedia('(orientation: portrait)').matches,backdrop=null,lastPaint=0,displayMine=null;
const clamp=(x,a,b)=>Math.max(a,Math.min(b,x));
const num=x=>Number(x).toLocaleString('ar-SA',{maximumFractionDigits:0});
const audio=()=>window.HockeySound?.unlock();
const clickSound=()=>window.HockeySound?.hit();
const applause=()=>window.HockeySound?.clap();
function worldTransform(g){if(portrait){g.translate(CH,0);g.rotate(Math.PI/2)}g.translate(PX,PY)}
function screen(x,y){x+=PX;y+=PY;return portrait?[CH-y,x]:[x,y]}
function field(g){
 g.save();worldTransform(g);
 const rr=(x,y,w,h,r)=>{g.beginPath();g.roundRect(x,y,w,h,r)};
 // Raised black cabinet, brushed metal cushion rails and the illuminated blue bed.
 g.shadowBlur=18;g.shadowColor='#010207';g.shadowOffsetY=8;rr(-51,-43,W+102,H+86,43);g.fillStyle='#16191d';g.fill();g.shadowBlur=0;g.shadowOffsetY=0;
 const rails=g.createLinearGradient(0,-40,0,H+40);for(const [p,c] of [[0,'#f6f7f7'],[.025,'#72787c'],[.06,'#c9d0d2'],[.12,'#4d555a'],[.5,'#c6c9cc'],[.9,'#798084'],[.94,'#f8f8f8'],[.98,'#62686b'],[1,'#cdd2d5']])rails.addColorStop(p,c);
 g.fillStyle=rails;rr(-35,-37,W+70,H+74,30);g.fill();
 // Bed shadow at the inner edges.
 g.fillStyle='#041541';rr(-7,-7,W+14,H+14,21);g.fill();
 const blue=g.createRadialGradient(W*.36,H*.43,20,W*.55,H*.45,W*.75);
 blue.addColorStop(0,'#0879ff');blue.addColorStop(.48,'#064ce5');blue.addColorStop(1,'#07157a');
 g.fillStyle=blue;rr(0,0,W,H,17);g.fill();
 g.save();rr(0,0,W,H,17);g.clip();
 g.fillStyle='#06155055';for(let y=11;y<H;y+=15)for(let x=11;x<W;x+=15){g.beginPath();g.arc(x,y,1.2,0,Math.PI*2);g.fill()}
 g.strokeStyle='#49c6fc70';g.lineWidth=4;g.strokeRect(13,13,W-26,H-26);
 g.beginPath();g.moveTo(W/2,13);g.lineTo(W/2,H-13);g.stroke();
 g.beginPath();g.arc(W/2,H/2,85,0,Math.PI*2);g.stroke();
 g.fillStyle='#35a7ee48';g.beginPath();for(let i=0;i<10;i++){const t=-Math.PI/2+i*Math.PI/5,r=i%2?30:69;g.lineTo(W/2+Math.cos(t)*r,H/2+Math.sin(t)*r)}g.closePath();g.fill();
 for(const x of [0,W]){g.beginPath();g.arc(x,H/2,118,-Math.PI/2,Math.PI/2,x===W);g.stroke()}
 if(state?.capacity===4){g.strokeStyle='#87ccfb61';g.setLineDash([10,13]);g.beginPath();g.moveTo(15,H/2);g.lineTo(W-15,H/2);g.stroke();g.setLineDash([])}
 g.restore();
 // Open dark scoring pockets in both silver side rails.
 for(const x of [-35,W-1]){g.fillStyle='#05060c';rr(x,H/2-105,36,210,8);g.fill();g.strokeStyle='#8598b080';g.lineWidth=3;g.stroke()}
 g.restore();
}
function setup(){
 portrait=matchMedia('(orientation: portrait)').matches;
 const width=portrait?CH:CW,height=portrait?CW:CH;
 canvas.width=width;canvas.height=height;
 backdrop=document.createElement('canvas');backdrop.width=width;backdrop.height=height;field(backdrop.getContext('2d'));
}
function paintDisc(g,r,puck=false,own=false,i=0){
 g.save();
 g.shadowBlur=puck?7:10;g.shadowColor='#000a';g.shadowOffsetY=5;
 const base=g.createRadialGradient(-r*.32,-r*.44,r*.07,0,0,r);
 if(puck){base.addColorStop(0,'#ffcc46');base.addColorStop(.55,'#ff8d04');base.addColorStop(1,'#bd4200')}
 else{base.addColorStop(0,'#ff7474');base.addColorStop(.42,i%2?'#ff202a':'#f51213');base.addColorStop(1,'#900509')}
 g.beginPath();g.arc(0,0,r,0,2*Math.PI);g.fillStyle=base;g.fill();g.shadowBlur=0;g.shadowOffsetY=0;
 g.strokeStyle=puck?'#ffcc3d':own?'#fff6aa':'#ff6557';g.lineWidth=own?5:2;g.stroke();
 if(!puck){
  const knob=g.createRadialGradient(-r*.18,-r*.36,r*.035,0,0,r*.62);knob.addColorStop(0,'#ff9795');knob.addColorStop(.4,'#d50b11');knob.addColorStop(1,'#71050a');
  g.beginPath();g.arc(0,-r*.1,r*.61,0,2*Math.PI);g.fillStyle=knob;g.fill();
  g.fillStyle='#fff';g.font='700 18px system-ui';g.textAlign='center';g.textBaseline='middle';g.fillText(String(i+1),0,3);
 }else{g.strokeStyle='#ffc64e';g.lineWidth=2;g.beginPath();g.arc(0,0,r*.56,0,Math.PI*2);g.stroke()}
 g.restore();
}
const discCache=new Map(),labelCache=new Map();
function disc(x,y,r,puck=false,own=false,i=0){
 const key=[puck,own,i,r].join(':');
 let icon=discCache.get(key);
 if(!icon){
  const pad=18,side=2*(r+pad),bitmap=document.createElement('canvas');bitmap.width=bitmap.height=side;
  const g=bitmap.getContext('2d');g.translate(side/2,side/2);paintDisc(g,r,puck,own,i);
  icon={bitmap,half:side/2};discCache.set(key,icon);
 }
 const [sx,sy]=screen(x,y);ctx.drawImage(icon.bitmap,sx-icon.half,sy-icon.half);
}
function label(player,p){
 if(!player||!p)return;
 const [x,y]=screen(p[0],p[1]),text=String(player.name||'').slice(0,24)+(player.mine?' · أنت':'');
 const key=(player.mine?'1':'0')+text;
 let label=labelCache.get(key);
 if(!label){
  // The name is stable throughout a match; avoid shaping and measuring
  // Arabic text or allocating gradients/paths on every iPhone paint.
  const bitmap=document.createElement('canvas'),g=bitmap.getContext('2d');
  g.font='bold 22px system-ui';const width=Math.ceil(Math.min(220,g.measureText(text).width+18));
  bitmap.width=width;bitmap.height=30;
  g.font='bold 22px system-ui';g.textAlign='center';g.textBaseline='middle';g.direction='rtl';
  g.fillStyle='#061225dd';g.beginPath();g.roundRect(0,0,width,30,8);g.fill();
  g.fillStyle=player.mine?'#fff8a0':'#fff';g.fillText(text,width/2,15,width-12);
  label={bitmap,width};if(labelCache.size>=24)labelCache.clear();labelCache.set(key,label);
 }
 const px=clamp(x,label.width/2+4,canvas.width-label.width/2-4),py=clamp(y-60,15,canvas.height-15);
 ctx.drawImage(label.bitmap,px-label.width/2,py-15);
}
function predict(arr,old,t,elapsed,isPuck){
 if(!old)return arr;
 if(t<1)return arr.map((v,i)=>i<2?old[i]+(v-old[i])*t:v);
 const e=clamp(elapsed-frameSpan,0,.055);
 return [clamp(arr[0]+arr[2]*e,isPuck?-PUCK:R,isPuck?W+PUCK:W-R),clamp(arr[1]+arr[3]*e,isPuck?PUCK:R,isPuck?H-PUCK:H-R),arr[2],arr[3]];
}
// Visual physics must never interpolate the disc through an obstacle. The
// server remains the only authority for rebound impulses, points and sounds.
const VIS_CONTACT=R+PUCK, VIS_MARGIN=.18;
function sweepVisual(a0,a1,b0,b1,radius=VIS_CONTACT){
 const x=a0[0]-b0[0],y=a0[1]-b0[1];
 const dx=a1[0]-a0[0]-b1[0]+b0[0],dy=a1[1]-a0[1]-b1[1]+b0[1];
 const c=x*x+y*y-radius*radius,b=x*dx+y*dy,a=dx*dx+dy*dy;
 if(c<=0)return b<0?0:null;
 if(a<1e-9||b>=0)return null;
 const d=b*b-a*c;if(d<0)return null;
 const t=(-b-Math.sqrt(d))/a;
 return t>=0&&t<=1?t:null;
}
function realScene(next,previous,t,elapsed,prior){
 let pads=next.m.map((p,i)=>predict(p,previous?.m?.[i],t,elapsed,false));
 let puck=predict(next.p,previous?.p,t,elapsed,true);
 // Interpolating positions independently can make a fast puck appear to run
 // across a stationary or moving mallet. If the relative sweep or endpoint
 // would penetrate, use the exact collision-resolved authoritative snapshot.
 const unsafe=pads.some((p,i)=>Math.hypot(puck[0]-p[0],puck[1]-p[1])<VIS_CONTACT-.25||
  (prior&&prior.pads[i]&&sweepVisual(prior.puck,puck,prior.pads[i],p,VIS_CONTACT-.25)!==null));
 if(unsafe){pads=next.m;puck=next.p}
 return {pads,puck};
}
function safeMallet(previous,desired,puck,authoritative){
 // Preserve fast response on open ice. At a predicted contact, stop the
 // *displayed* mallet at the disc surface until the server's puck rebound
 // arrives. Keep sending the full touch target; never fake a puck hit/score.
 const radius=VIS_CONTACT+VIS_MARGIN;
 let p=previous;
 if(Math.hypot(p[0]-puck[0],p[1]-puck[1])<radius){
  p=authoritative;
  if(Math.hypot(p[0]-puck[0],p[1]-puck[1])<VIS_CONTACT-.25)return authoritative.slice(0,2);
 }
 const t=sweepVisual(p,desired,puck,puck,radius);
 if(t!==null){
  const dx=desired[0]-p[0],dy=desired[1]-p[1];
  const retreat=Math.min(t,VIS_MARGIN/Math.max(1,Math.hypot(dx,dy)));
  const safe=Math.max(0,t-retreat);
  return [p[0]+dx*safe,p[1]+dy*safe];
 }
 if(Math.hypot(desired[0]-puck[0],desired[1]-puck[1])<VIS_CONTACT-.25)return p.slice(0,2);
 return desired.slice(0,2);
}
function localPractice(){return state?.localPractice===true}
function physicalWorld(next,v){
 const sim=window.HockeySim;if(!sim||!next)return;
 if(localPractice()&&simulation)return;
 const old=simulation,oldTick=simTick,size=v.capacity||state?.capacity||next.m.length;
 const fresh=sim.fromFrame(next,size);
 // Reconcile into the current estimated server time, not the old packet
 // time. Replaying fresh authoritative physics through the in-flight
 // input horizon makes both puck bounce and paddle motion continuous.
 const ageTicks=Math.round(clamp(netRtt/2000+.025,0,.45)/sim.DT);
 const horizon=clamp(Math.max(ageTicks,old&&old.round===fresh.round?oldTick-v.tick:0),0,60);
 for(let i=0;i<horizon;i++){
  if(target&&mine>=0)sim.control(fresh,mine,target[0],target[1]);
  if(state?.mode==='computer'&&i%2===0)sim.computer(fresh,state.level||4);
  sim.step(fresh,sim.DT,true);
 }
 // Continue a locally predicted rebound until the server has had time to
 // receive that stroke. Its actual score and sounds remain server-owned.
 const ahead=old&&old.round===fresh.round&&mine>=0&&target&&inputSeq>inputAck&&!old.awaiting&&old.contact>fresh.contact;
 if(ahead){
  fresh.puck=old.puck.slice();fresh.paddles[mine]=old.paddles[mine].slice();
  fresh.contact=old.contact;
  [fresh.puck[0],fresh.puck[1]]=sim.repair(fresh.puck[0],fresh.puck[1],fresh.paddles);
 }else if(old&&old.round===fresh.round&&mine>=0&&target&&inputSeq>inputAck&&!fresh.awaiting){
  const p=old.paddles[mine],actual=fresh.paddles[mine];
  if(p&&Math.hypot(p[0]-target[0],p[1]-target[1])<Math.hypot(actual[0]-target[0],actual[1]-target[1])&&
     Math.hypot(p[0]-fresh.puck[0],p[1]-fresh.puck[1])>=VIS_CONTACT-.05&&
     sweepVisual(actual,p,fresh.puck,fresh.puck,VIS_CONTACT-.05)===null)
   fresh.paddles[mine]=p.slice();
 }
 simulation=fresh;simTick=v.tick+horizon;simAt=performance.now();
}
function completePractice(){
 if(!localPractice()||!simulation||state.phase!=='playing')return;
 const score=simulation.score.slice(),winner=score.indexOf(window.HockeySim.TARGET);
 if(winner<0)return;
 frame=window.HockeySim.compact(simulation);
 state={...state,phase:'finished',canReplay:true,result:{team:winner,won:winner===0,name:winner===0?'أنت':'الكمبيوتر',reason:'اكتملت المباراة.',points:0}};
 practicePending=score;target=null;pointer=null;clearTimeout(timer);render();
 if(!localOnly)void confirmPractice();
}
async function confirmPractice(){
 if(!practicePending||localOnly||busy||practiceSending)return false;
 practiceSending=true;
 const score=practicePending,session=room;
 try{
  const v=await send('practice_finish',{score});
  if(session===room&&practicePending===score){
   practicePending=null;apply(v);
  }
  return true;
 }catch{return false}
 finally{practiceSending=false}
}
function advanceSimulation(now){
 const sim=window.HockeySim,w=simulation;
 if(!sim||!w)return false;
 simCarry+=clamp((now-(simAt||now))/1000,0,.08);simAt=now;
 const solo=localPractice();
 const oldHit=w.hit,oldPoint=w.round;
 let n=0;
 while(simCarry>=sim.DT&&n++<12){
  if(target&&mine>=0)sim.control(w,mine,target[0],target[1]);
  if(state.mode==='computer'&&simTick%2===0)sim.computer(w,state.level||4);
  sim.step(w,sim.DT,!solo);simTick++;simCarry-=sim.DT;
  if(solo&&w.score.includes(sim.TARGET))break;
 }
 if(solo){
  frame=sim.compact(w);
  $('scoreLeft').textContent=String(w.score[0]);$('scoreRight').textContent=String(w.score[1]);
  if(w.round>oldPoint)applause();else if(w.hit>oldHit)clickSound();
  if(w.score.includes(sim.TARGET))completePractice();
 }
 if(!pointer&&target&&mine>=0&&(solo||inputSeq<=inputAck)&&Math.hypot(w.paddles[mine][0]-target[0],w.paddles[mine][1]-target[1])<2)target=null;
 lastAuthority={puck:w.puck,pads:w.paddles};
 displayMine=mine>=0&&state.member&&!state.spectator?w.paddles[mine].slice(0,2):null;
 lastVisualPuck=w.puck.slice(0,2);
 return true;
}
function paint(now){
 if(!state||state.phase!=='playing'||document.hidden){animation=null;return}
 if(!backdrop)setup();
 ctx.drawImage(backdrop,0,0);
 if(frame){
  if(!simulation&&window.HockeySim)physicalWorld(frame,{tick:state.tick||0,capacity:state.capacity});
  let puck,pads;
  if(advanceSimulation(now)){
   puck=simulation.puck;pads=simulation.paddles;
  }else{
   // Asset unavailable on an old cached client: exact safe snapshot fallback.
   const elapsed=Math.max(0,(now-frameAt)/1000),t=clamp(elapsed/frameSpan,0,1);
   const scene=realScene(frame,fromFrame,t,elapsed,lastAuthority);
   lastAuthority=scene;puck=scene.puck;pads=scene.pads.slice();
   if(target&&mine>=0&&pads[mine]){
    const actual=pads[mine],p=displayMine||actual,dt=clamp((now-lastPaint)/1000,.008,.05);
    displayMine=safeMallet(p,approach(p,target,MAX_PADDLE_SPEED*dt),puck,actual);
    pads[mine]=displayMine;
   }else displayMine=null;
  }
  disc(puck[0],puck[1],PUCK,true);
  pads.forEach((p,i)=>{disc(p[0],p[1],R,false,i===mine,i);label(state.roster?.find(r=>r.side===i),p)});
 }
 lastPaint=now;animation=state.phase==='playing'?requestAnimationFrame(paint):null;
}
function paintStart(){if(animation===null||animation===undefined)animation=requestAnimationFrame(paint)}
function approach(p,t,maxStep){
 const dx=t[0]-p[0],dy=t[1]-p[1],d=Math.hypot(dx,dy),step=Math.min(d,maxStep);
 return d?[p[0]+dx/d*step,p[1]+dy/d*step]:[p[0],p[1]];
}
function setupSize(){
 const next=matchMedia('(orientation: portrait)').matches;
 if(next!==portrait||!backdrop){
  // Rotation invalidates old screen coordinates, not the latest world target.
  pointer=null;setup();
 }
}
window.addEventListener('resize',setupSize);
window.visualViewport?.addEventListener('resize',setupSize);
function bitmapPoint(clientX,clientY,rect,width,height,rotated,slot,size){
 if(!Number.isFinite(clientX)||!Number.isFinite(clientY)||!rect.width||!rect.height)return null;
 // The canvas bitmap may be letterboxed by object-fit:contain. Convert CSS
 // viewport coordinates to its actual drawn pixel area, then invert rotation.
 const scale=Math.min(rect.width/width,rect.height/height);
 const x=(clientX-rect.left-(rect.width-width*scale)/2)/scale;
 const y=(clientY-rect.top-(rect.height-height*scale)/2)/scale;
 let a=rotated?y-PX:x-PX,b=rotated?CH-x-PY:y-PY;
 a=clamp(a,slot%2?W/2+R:R,slot%2?W-R:W/2-R);
 b=clamp(b,size===4&&slot>=2?H/2+R:R,size===4&&slot<2?H/2-R:H-R);
 return [Math.round(a),Math.round(b)];
}
function point(e){
 setupSize();
 return bitmapPoint(e.clientX,e.clientY,canvas.getBoundingClientRect(),canvas.width,canvas.height,portrait,mine,state.capacity);
}
function dragAllowed(){return !!(!terminal&&state?.phase==='playing'&&state.member&&!state.spectator&&mine>=0)}
function targetDirty(){return target!==null&&inputSeq>inputAck}
function steer(e){
 if(!dragAllowed())return;
 const next=point(e);
 if(!next)return;
 if(!target||next[0]!==target[0]||next[1]!==target[1]){
  target=next;inputSeq++;
  if(simulation&&mine>=0)window.HockeySim?.control(simulation,mine,next[0],next[1]);
 }
 paintStart();kickPoll();
}
function startDrag(kind,id,e){
 if(!dragAllowed()||pointer!==null)return false;
 audio();pointer={kind,id};steer(e);return true;
}
function matchesDrag(kind,id){return pointer?.kind===kind&&pointer.id===id}
function stopDrag(kind,id,e){
 if(!matchesDrag(kind,id))return;
 // Safari can deliver the final coordinate only in changedTouches/touchend.
 if(e&&dragAllowed())steer(e);
 pointer=null;
 kickPoll();
}
function prevent(e){if(e.cancelable)e.preventDefault()}
const nativeTouch=('ontouchstart' in window||navigator.maxTouchPoints>0)&&typeof TouchEvent!=='undefined';
// Prefer genuine touch events on iOS: Telegram/WebKit may cancel pointer capture
// during a gesture. Keep their listeners non-passive while a player is dragging.
canvas.addEventListener('touchstart',e=>{
 if(!nativeTouch||!dragAllowed())return;
 const t=e.changedTouches[0];
 if(t&&startDrag('touch',t.identifier,t))prevent(e);
},{passive:false});
window.addEventListener('touchmove',e=>{
 if(pointer?.kind!=='touch')return;
 const t=Array.from(e.changedTouches).find(t=>matchesDrag('touch',t.identifier));
 if(t){prevent(e);steer(t)}
},{passive:false,capture:true});
for(const name of ['touchend','touchcancel'])window.addEventListener(name,e=>{
 if(pointer?.kind!=='touch')return;
 const t=Array.from(e.changedTouches).find(t=>matchesDrag('touch',t.identifier));
 if(t){prevent(e);stopDrag('touch',t.identifier,name==='touchend'?t:null)}
},{passive:false,capture:true});
// Mouse, stylus and platforms without TouchEvents still have the same controls.
canvas.addEventListener('pointerdown',e=>{
 if(e.pointerType==='touch'&&nativeTouch)return;
 if(e.pointerType==='mouse'&&e.button!==0)return;
 if(startDrag('pointer',e.pointerId,e)){prevent(e);try{canvas.setPointerCapture(e.pointerId)}catch{}}
},{passive:false});
window.addEventListener('pointermove',e=>{
 if(matchesDrag('pointer',e.pointerId)){prevent(e);steer(e)}
},{passive:false,capture:true});
for(const name of ['pointerup','pointercancel'])window.addEventListener(name,e=>{
 if(matchesDrag('pointer',e.pointerId)){prevent(e);stopDrag('pointer',e.pointerId,name==='pointerup'?e:null)}
},{passive:false,capture:true});
canvas.addEventListener('lostpointercapture',e=>stopDrag('pointer',e.pointerId,null));
window.addEventListener('blur',()=>{if(pointer){pointer=null;kickPoll()}});
function updateFrame(next,v){
 if(!next)return;
 if(frame&&v.tick<state?.tick)return;
 if(frame){
  frameSpan=clamp(frameSpan*.65+(performance.now()-frameAt)/1000*.35,.075,.48);
  if(next.point>frame.point){applause();lastVisualPuck=null;}
  else if(next.hit>frame.hit)clickSound();
  // A contact serial includes sub-threshold glancing hits/rail pinches that
  // intentionally do not play a loud collision effect.
  const changed=next.point!==frame.point||next.hit!==frame.hit||next.contact!==frame.contact;
  fromFrame=changed?null:frame;
  if(changed)lastAuthority=null;
 }
 frame=next;frameAt=performance.now();
 $('scoreLeft').textContent=String(frame.score[0]);$('scoreRight').textContent=String(frame.score[1]);
}
function apply(v){
 if(!v?.phase)return;
 const full=Array.isArray(v.roster),same=state&&v.room===state.room;
 // Private practice runs on this device. Slow heartbeats may not rewind it
 // to a stale server frame, and an offline private session can keep playing.
 if(same&&localPractice()&&simulation&&v.phase==='playing'&&v.localPractice){
  if(full&&state.phase==='playing'){state={...state,...v,phase:'playing'};paintStart()}
  return;
 }
 if(same&&localPractice()&&state.phase==='playing'&&v.phase==='finished'&&!practicePending)return;
 if(same&&v.rev<state.rev)return;
 if(same&&v.rev===state.rev&&v.tick!=null&&state.tick!=null&&v.tick<state.tick)return;
 if(v.phase==='playing'&&!full&&state?.phase!=='playing')return;
 if(Number.isSafeInteger(v.inputAck)&&v.inputAck>=0){inputAck=Math.max(inputAck,v.inputAck);inputSeq=Math.max(inputSeq,inputAck)}
 if(!localPractice()||v.phase==='finished')updateFrame(v.frame,v);
 if(full){const priorSize=state?.capacity;state=v;mine=v.roster.find(r=>r.mine)?.side??-1;if(priorSize!==v.capacity)setup()}
 else state={...state,...v};
 if(v.phase==='playing'){
  physicalWorld(v.frame,v);paintStart();
  if(!localPractice())openLive();
 }else if(v.phase==='finished')closeLive();
 if(full)render();
}
function render(){
 const s=state;if(!s)return;const lobby=s.phase==='lobby',play=s.phase==='playing',fin=s.phase==='finished';
 document.body.classList.toggle('playing',play);
 $('lobby').hidden=!lobby;$('game').hidden=!play;$('result').hidden=!fin;$('notice').textContent=s.note||'';
 window.GameLeaderboard?.show(s,s.room||room);
 const roster=s.roster||[], key=JSON.stringify(roster);
 if(key!==rosterSignature){
  rosterSignature=key;
  for(let i=0;i<2;i++)$(i?'rightNames':'leftNames').textContent=roster.filter(p=>p.team===i).map(p=>p.name).join(' / ');
 }
 if(lobby){
  // A real rendered table preview, not an image download.
  if(!backdrop)setup();
  ctx.drawImage(backdrop,0,0);disc(W*.2,H*.5,R,false,true,0);disc(W*.8,H*.5,R,false,false,1);disc(W*.43,H*.45,PUCK,true);
  const preview=$('lobbyBoard');preview.width=canvas.width;preview.height=canvas.height;
  preview.getContext('2d').drawImage(canvas,0,0);
  $('seatCount').textContent=s.privateSolo?'تدريب خاص ضد الكمبيوتر.':num(s.count)+' من '+num(s.capacity)+' لاعبين · '+num(s.left)+' ث';
  $('human').hidden=$('doubles').hidden=!s.host||s.privateSolo||s.count>1;
  $('computer').hidden=!s.host||s.count>1;$('levelLabel').hidden=$('computer').hidden;
  $('join').hidden=s.member||s.entryOpen===false||!['human','doubles'].includes(s.mode)||s.count>=s.capacity;
  $('cancel').hidden=!s.host;
  window.ArcadeInvite?.show(s.invite);
 }else window.ArcadeInvite?.show(null);
 $('watchStatus').textContent=(s.spectator?'👁 مشاهدة مباشرة':'')+(s.spectatorCount?(s.spectator?' · ':'')+num(s.spectatorCount)+' مشاهد':'');
 $('share').hidden=!play||!s.shareUrl||s.spectator;
 $('entryToggle').hidden=!play||!s.host||s.privateSolo;
 $('entryToggle').textContent=s.entryOpen?'قفل الدخول':'فتح الدخول';
 $('resign').hidden=!play||!s.member||s.spectator;
 const hasChat=play&&Array.isArray(s.chat);$('chatToggle').hidden=!hasChat;$('chat').hidden=!hasChat||!chatOpen;
 const hasVoice=play&&s.member&&!s.spectator&&!!s.voice;
 $('voiceToggle').hidden=!hasVoice;
 if(hasVoice&&s.voice.phase==='ring'&&!s.voice.outgoing)voiceOpen=true;
 $('voicePanel').hidden=!hasVoice||!voiceOpen;
 $('voiceToggle').setAttribute('aria-expanded',String(voiceOpen));$('chatToggle').setAttribute('aria-expanded',String(chatOpen));
 window.CarromVoice?.render(hasVoice?s.voice:null);
 window.HockeySound?.voice(hasVoice&&s.voice.phase==='talk');
 const signature=JSON.stringify(s.chat||[]);
 if(signature!==chatSignature){
  chatSignature=signature;
  $('messages').replaceChildren(...(s.chat||[]).map(m=>{const el=document.createElement('div'),name=document.createElement('b');el.className=m.spectator?'spectator-message':'';name.textContent=(m.mine?'أنت':m.name)+(m.spectator?' · مشاهد':'');el.append(name,document.createTextNode(m.text));return el}));
  if(chatOpen)$('messages').scrollTop=$('messages').scrollHeight;
 }
 if(fin){
  const r=s.result||{};$('resultTitle').textContent=r.won?'🏆 فزت بالمباراة':r.name?'الفائز: '+r.name:'انتهت المباراة';
  $('resultBody').textContent=r.reason||'';$('resultScore').textContent=frame?frame.score.join(' : '):'';
  $('replay').hidden=!s.canReplay||s.spectator;target=null;pointer=null;displayMine=null;
 }
}
async function send(action,extra={},keepalive=false,signal){
 const response=await fetch('/api/arena',{method:'POST',credentials:'omit',cache:'no-store',keepalive,signal:signal||AbortSignal.timeout?.(6000),headers:{'Content-Type':'application/json','X-Telegram-Init-Data':tg.initData},body:JSON.stringify({room,action,page:pageId,rev:state?.rev,device:window.CarromVoice?.device,...extra})});
 const v=await response.json();if(!response.ok){if(!localPractice()&&['state','sync'].includes(action)&&[401,403,410].includes(response.status)){terminal=true;window.CarromVoice?.reset();for(const k of ['game','lobby','chat','result','voicePanel'])$(k).hidden=true}
  throw Error(v.error||'تعذّر الاتصال بالمباراة.')}return v;
}
window.CarromVoice?.configure((action,body,keepalive)=>send(action,body,keepalive));
function closeLive(){
 const socket=liveSocket;liveSocket=null;streamReady=false;
 clearInterval(streamPing);clearTimeout(streamMoveTimer);
 try{socket?.close()}catch{}
}
function streamMove(){
 clearTimeout(streamMoveTimer);
 if(!streamReady||!liveSocket||liveSocket.readyState!==1||localPractice()||!dragAllowed()||!targetDirty())return;
 const wait=Math.max(0,33-(performance.now()-streamLastMove));
 if(wait>0){streamMoveTimer=setTimeout(streamMove,wait);return}
 if(liveSocket.bufferedAmount>4096){streamMoveTimer=setTimeout(streamMove,60);return}
 try{
  liveSocket.send(JSON.stringify({x:target[0],y:target[1],inputSeq}));
  streamLastMove=performance.now();
 }catch{closeLive();schedule()}
}
function openLive(){
 if(localPractice()||state?.phase!=='playing'||state.privateSolo||terminal||document.hidden||liveSocket||
    performance.now()<streamRetryAt||typeof WebSocket!=='function')return;
 const socket=new WebSocket((location.protocol==='https:'?'wss://':'ws://')+location.host+'/hockey/live');
 liveSocket=socket;let first=true;
 const deadline=setTimeout(()=>{if(liveSocket===socket&&!streamReady){closeLive();streamRetryAt=performance.now()+4000;schedule()}},5500);
 socket.onopen=()=>{if(liveSocket!==socket)return;try{
  socket.send(JSON.stringify({initData:tg.initData,room,page:pageId,device:window.CarromVoice?.device||''}));
 }catch{closeLive();schedule()}};
 socket.onmessage=e=>{
  if(liveSocket!==socket)return;
  let v;try{v=JSON.parse(e.data)}catch{return}
  if(Number.isFinite(v.pong)){const r=performance.now()-v.pong;if(r>=0&&r<5000)netRtt=netRtt*.7+r*.3;return}
  if(v.terminal){closeLive();streamRetryAt=performance.now()+4000;schedule();return}
  if(!v.phase)return;
  if(first){
   first=false;clearTimeout(deadline);streamReady=true;
   const old=pending;pending=null;old?.abort();clearTimeout(timer);
   clearInterval(streamPing);streamPing=setInterval(()=>{
    if(liveSocket===socket&&socket.readyState===1)try{socket.send(JSON.stringify({ping:performance.now()}))}catch{}
   },3000);
   try{socket.send(JSON.stringify({ping:performance.now()}))}catch{}
  }
  apply(v);
  if(targetDirty()&&performance.now()-streamLastMove>60)streamMove();
 };
 socket.onclose=()=>{
  clearTimeout(deadline);if(liveSocket!==socket)return;
  liveSocket=null;streamReady=false;clearInterval(streamPing);clearTimeout(streamMoveTimer);
  streamRetryAt=performance.now()+3500;schedule();
 };
 socket.onerror=()=>{if(liveSocket===socket)try{socket.close()}catch{}};
}
function schedule(){
 clearTimeout(timer);if(terminal||busy||pending||document.hidden||streamReady||localOnly)return;
 const wait=localPractice()?state.phase==='playing'?12000:3000:state?.phase==='playing'?(state.spectator?220:targetDirty()?18:38):state?.phase==='finished'?3000:500;
 timer=setTimeout(poll,wait);
}
function kickPoll(){
 if(localPractice())return;
 if(streamReady){streamMove();return}
 if(terminal||busy||pending||document.hidden||!dragAllowed()||!targetDirty())return;
 clearTimeout(timer);timer=setTimeout(poll,Math.max(0,28-(performance.now()-lastPollStart)));
}
async function poll(){
 if(terminal||busy||pending||!room||!tg?.initData||document.hidden||streamReady||localOnly)return;
 if(localPractice()&&state.phase==='finished'){if(practicePending)void confirmPractice();return}
 const control=new AbortController();pending=control;lastPollStart=performance.now();
 const detail=performance.now()-lastDetail>900||!state;
 const playing=state?.phase==='playing',action=playing&&!localPractice()?'sync':'state';
 const body=action==='sync'?{detail,...(dragAllowed()&&targetDirty()?{x:target[0],y:target[1],inputSeq}:{})}:{};
 const watchdog=setTimeout(()=>control.abort(),localPractice()?6000:3500);
 try{const v=await send(action,body,false,control.signal);if(pending===control&&!control.signal.aborted){
  const r=performance.now()-lastPollStart;if(r<5000)netRtt=netRtt*.7+r*.3;
  if(detail)lastDetail=performance.now();apply(v);
 }}
 catch(e){if(pending===control&&!localPractice())$('notice').textContent=control.signal.aborted?'الاتصال متأخر، جارٍ إعادة المحاولة…':e.message}
 finally{clearTimeout(watchdog);if(pending===control){pending=null;schedule()}}
}
function prepareSolo(level){
 const myName=state.roster?.find(p=>p.mine)?.name||'أنت';
 state={...state,phase:'playing',mode:'computer',capacity:2,level,localPractice:true,
  roster:[{name:myName,side:0,team:0,mine:true},{name:'الكمبيوتر',side:1,team:1,mine:false}],member:true,spectator:false,
  count:2,note:'حرّك المضرب بإصبعك داخل منطقتك.',chat:null,voice:null};
 mine=0;simulation=window.HockeySim.create(2);simTick=0;simCarry=0;simAt=performance.now();
 frame=window.HockeySim.compact(simulation);target=null;pointer=null;displayMine=null;lastAuthority=null;inputSeq=inputAck=0;
 $('scoreLeft').textContent='0';$('scoreRight').textContent='0';
 render();paintStart();
}
async function act(action,extra={}){
 if(terminal||busy||!room||!tg?.initData)return false;
 if(action==='replay'&&localPractice()&&practicePending&&!localOnly){
  const ok=await confirmPractice();
  if(!ok){localOnly=true;practicePending=null;prepareSolo(state.level||4);return true}
 }
 if(action==='replay'&&localPractice()&&localOnly){practicePending=null;prepareSolo(state.level||4);return true}
 if(action==='resign'&&localPractice()&&localOnly){
  state={...state,phase:'finished',canReplay:true,result:{won:false,name:'الكمبيوتر',reason:'انتهى التدريب.'}};render();return true;
 }
 const old=pending;pending=null;old?.abort();busy=true;clearTimeout(timer);
 const starting=action==='computer'&&state?.privateSolo&&state.phase==='lobby'&&!!window.HockeySim;
 if(starting)extra={...extra,localPractice:true};
 try{
  const request=send(action,extra);
  if(starting)prepareSolo(extra.level||4);  // fully local motion immediately
  const v=await request;
  if(v.go&&v.state){
   closeLive();room=v.go;const url=new URL(location.href);url.searchParams.set('room',room);history.replaceState(null,'',url);
   state=frame=fromFrame=null;simulation=null;simTick=simCarry=0;simAt=0;localOnly=false;practicePending=null;
   lastAuthority=lastVisualPuck=null;target=null;pointer=null;displayMine=null;inputSeq=inputAck=0;mine=-1;streamRetryAt=0;apply(v.state)
  }else apply(v);
  return true;
 }catch(e){if(starting){localOnly=true;return true}$('notice').textContent=e.message;return false}
 finally{busy=false;if(practicePending&&!localOnly)void confirmPractice();schedule()}
}
for(const button of document.querySelectorAll('[data-action]'))button.onclick=async()=>{
 audio();const action=button.dataset.action;
 if(['cancel','resign'].includes(action)&&!(await (window.AppsNavigation?.confirm(action==='resign'?'تنسحب من المباراة؟':'تلغي الدعوة؟')??Promise.resolve(confirm('متأكد؟')))))return;
 void act(action,action==='computer'?{level:Number($('level').value)}:{});
};
$('entryToggle').onclick=()=>void act('set_entry',{open:!state.entryOpen});
$('share').onclick=()=>{try{const u=new URL(state.shareUrl);if(u.hostname==='t.me'&&u.protocol==='https:')tg?.openTelegramLink?.('https://t.me/share/url?url='+encodeURIComponent(u.href))}catch{}};
$('chatToggle').onclick=()=>{chatOpen=!chatOpen;render();if(chatOpen)$('message').focus()};
$('voiceToggle').onclick=()=>{voiceOpen=!voiceOpen;render()};
window.HockeySound?.bind($('audioToggle'));
$('messageForm').onsubmit=async e=>{e.preventDefault();const input=$('message'),text=input.value.trim();if(text&&await act('chat',{text})&&input.value.trim()===text)input.value=''};
$('rulesOpen').onclick=()=>$('rules').showModal();$('rulesClose').onclick=()=>$('rules').close();
document.addEventListener('visibilitychange',()=>{
 if(document.hidden){window.CarromVoice?.leave();closeLive();clearTimeout(timer);const p=pending;pending=null;p?.abort();if(animation!=null)cancelAnimationFrame(animation);animation=null;pointer=null;displayMine=null;lastAuthority=lastVisualPuck=null}
 else{simAt=performance.now();simCarry=0;if(state?.phase==='playing'){paintStart();if(!localPractice())openLive()}void poll()}
});
window.addEventListener('pagehide',e=>{window.CarromVoice?.leave();closeLive();if(!e.persisted&&room&&tg?.initData&&state?.member&&state.phase!=='finished')void send('close_page',{closeMatch:room},true).catch(()=>{})});
try{tg?.ready?.();tg?.expand?.();tg?.setHeaderColor?.('#03050a');tg?.setBackgroundColor?.('#03050a')}catch{}
if(room&&tg?.initData)void poll();else $('notice').textContent='افتح الهوكي من زر الألعاب التفاعلية في البوت.';

window.AppsNavigation?.beforeLeave(()=>!state?.member||state.spectator||state.phase==='finished'||window.AppsNavigation.confirm('الرجوع الآن ينهي مشاركتك. تريد المتابعة؟'));
