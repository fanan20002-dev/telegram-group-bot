'use strict';
const $=id=>document.getElementById(id), tg=window.Telegram?.WebApp, num=n=>Number(n).toLocaleString('ar-SA',{maximumFractionDigits:0});
const canvas=$('board'), g=canvas.getContext('2d',{alpha:false}), W=640, M=27, P=W+2*M;
const pageId=window.crypto?.randomUUID?.()??Date.now().toString(36)+Math.random().toString(36).slice(2)+Math.random().toString(36).slice(2);
let paintPending=false, clockTimer=null, lastRoster='';
let room=new URLSearchParams(location.search).get('room'), state=null, seen=0, deadline=0, timer, poll=null, busy=false, terminal=false, motion=null, zoomSide=0, localAngle=0, offset=0, power=.50, beforeKey='', lastDraw='', lastChat='', lastWarning='', lastSound=0, lastPot=0, sound=true;
try{sound=localStorage.carromSound!=='off';tg?.ready();tg?.expand();tg?.setHeaderColor?.('#201815')}catch{}
const BASE=532, HALF=184;
const piv=(x,y,s)=>{switch(s){case 1:return [y,W-x];case 2:return [W-x,W-y];case 3:return [W-y,x];default:return [x,y]}};
const inverse=(x,y,s)=>piv(x,y,(4-s)%4);
const normalized=a=>Math.atan2(Math.sin(a),Math.cos(a));
const pieceRadius=id=>id===0?17:13.2;
function worldStriker(){return inverse(W/2+offset*HALF,BASE,zoomSide)}
const backdrop=document.createElement('canvas');backdrop.width=P;backdrop.height=P;
const b=backdrop.getContext('2d');
function ellipse(c,x,y,r,fill){c.fillStyle=fill;c.beginPath();c.arc(x,y,r,0,Math.PI*2);c.fill()}
function boardArt(){
 const frame=b.createLinearGradient(0,0,P,P);frame.addColorStop(0,'#542c1d');frame.addColorStop(.22,'#a8683b');frame.addColorStop(.55,'#5d2d1b');frame.addColorStop(.79,'#8e4d2a');frame.addColorStop(1,'#381c15');b.fillStyle=frame;b.fillRect(0,0,P,P);
 for(let i=1;i<16;i++){b.strokeStyle=i%2?'#24120c28':'#ffc6882a';b.strokeRect(i,i,P-2*i,P-2*i)}
 b.translate(M,M);
 const wood=b.createLinearGradient(0,0,W,W);wood.addColorStop(0,'#fae4b6');wood.addColorStop(.5,'#dfb97f');wood.addColorStop(1,'#f3d29b');b.fillStyle=wood;b.fillRect(0,0,W,W);
 let r=3271;const rand=()=>{r=(Math.imul(r,1664525)+1013904223)>>>0;return r/4294967296};
 b.save();b.beginPath();b.rect(0,0,W,W);b.clip();
 for(let y=-9;y<W;y+=1.5+rand()*4){const t=.015+rand()*.038;b.strokeStyle='rgba(94,51,19,'+t+')';b.beginPath();b.moveTo(0,y);b.bezierCurveTo(194,y+15*rand()-6,419,y+10*rand()-5,W,y+15*rand()-6);b.stroke()}
 const shade=b.createRadialGradient(W*.43,W*.35,W*.2,W/2,W/2,W*.73);shade.addColorStop(0,'#fff1c544');shade.addColorStop(1,'#3b150057');b.fillStyle=shade;b.fillRect(0,0,W,W);b.restore();
 b.lineWidth=2;b.strokeStyle='#3c1d16';b.strokeRect(3,3,W-6,W-6);
 b.strokeStyle='#8d443c';for(const a of [49,98]){b.beginPath();b.arc(320,320,a,0,Math.PI*2);b.stroke()}
 b.save();b.translate(320,320);b.strokeStyle='#9c4b43a6';for(let i=0;i<8;i++){b.rotate(Math.PI/4);b.beginPath();b.moveTo(0,13);b.quadraticCurveTo(31,15,0,42);b.quadraticCurveTo(-31,15,0,13);b.stroke()}b.restore();
 for(let i=0;i<4;i++){
  b.save();b.translate(320,320);b.rotate(i*Math.PI/2);b.translate(-320,-320);
  b.lineWidth=3;b.strokeStyle='#592a22';b.beginPath();b.moveTo(320-HALF,BASE-10);b.lineTo(320+HALF,BASE-10);b.moveTo(320-HALF,BASE+10);b.lineTo(320+HALF,BASE+10);b.stroke();
  for(const x of [320-HALF,320+HALF]){ellipse(b,x,BASE,11,'#4d2521');ellipse(b,x,BASE,8,'#ab4d43')}
  b.restore();
 }
 for(const [x,y] of [[12,12],[628,12],[12,628],[628,628]]){
  ellipse(b,x,y,25,'#764329');ellipse(b,x,y,21,'#130b0a');ellipse(b,x-3,y-3,15,'#24120d');
 }
}
boardArt();
const sprites=new Map();
function sprite(id){
 const key=id===0?'strike':id===19?'red':id<=9?'white':'black';
 if(sprites.has(key))return sprites.get(key);
 const c=document.createElement('canvas');c.width=c.height=96;const ctx=c.getContext('2d');ctx.translate(48,48);ctx.scale(2,2);
 const r=pieceRadius(id), palette={strike:['#eab66b','#78411e','#693516'],red:['#e65f55','#741c17','#4c1516'],white:['#fff9e5','#caac7e','#755b37'],black:['#4b4040','#211817','#0e0b0b']}[key];
 ellipse(ctx,1,2,r+1,'#39221965');const grad=ctx.createRadialGradient(-r/3,-r/2,1,0,0,r);grad.addColorStop(0,palette[0]);grad.addColorStop(.7,palette[1]);grad.addColorStop(1,palette[2]);ellipse(ctx,0,0,r,grad);
 ctx.lineWidth=1;ctx.strokeStyle=key==='white'?'#f9eac6aa':'#fff2ba60';for(const i of [.83,.67]){ctx.beginPath();ctx.arc(0,-.5,r*i,0,Math.PI*2);ctx.stroke()}sprites.set(key,c);return c;
}
let ac,clapClip,clipLoading,audioResume=null,audioActive=true,warm=false,audioShot=0,applauseRetryAt=0,lastScheduledShot=0;
const audioNodes=new Set();
const sounds=new Map();
function sfx(kind){
 if(sounds.has(kind))return sounds.get(kind);
 const hz=ac.sampleRate, len=(hz*(kind==='pocket'?.105:.052))|0, file=ac.createBuffer(1,len,hz),data=file.getChannelData(0);let seed=4687,prev=0;
 for(let i=0;i<len;i++){const t=i/hz;seed=(Math.imul(seed,1664525)+1013904223)>>>0;const n=seed/2147483648-1;const no=n-prev;prev=n;
  const pocket=kind==='pocket',base=pocket?160:kind==='rail'?420:kind==='cue'?770:1270;
  const tap=Math.sin(t*Math.PI*2*base)*.44*Math.exp(-t*(pocket?62:144))+Math.sin(t*Math.PI*2*base*2.22)*.27*Math.exp(-t*291);
  data[i]=Math.min(1,t*4500)*(tap+(pocket?n*.06:no*.21)*Math.exp(-t*700));
 }
 sounds.set(kind,file);return file;
}
function audioReady(){return sound&&audioActive&&!document.hidden&&ac?.state==='running'}
function play(buffer,volume,delay=0,limit=0){
 if(!buffer||!audioReady())return;
 const s=ac.createBufferSource(),v=ac.createGain(),t=ac.currentTime+Math.max(0,delay);
 s.buffer=buffer;v.gain.value=volume;s.connect(v);v.connect(ac.destination);
 audioNodes.add(s);s.onended=()=>{audioNodes.delete(s);s.disconnect();v.disconnect()};
 if(limit)s.start(t,0,Math.min(limit,buffer.duration));else s.start(t);
}
function audio(kind,x=1,delay=0){if(audioReady())play(sfx(kind),.14+.28*Math.min(1,Math.max(.12,x)),delay)}
function cheer(delay=0){if(clapClip)play(clapClip,.30,delay,1.8)}
function stopAudio(){
 for(const src of audioNodes)try{src.stop()}catch{}
 audioNodes.clear();audioShot=0;
 const firstPot=motion?.events?.find(e=>e[1]==='pocket'&&e[2]>0)?.[0];
 if(lastPot===seen&&firstPot!=null&&firstPot>(performance.now()-motion.start)/1000)lastPot=0;
}
function loadApplause(){
 if(clapClip||clipLoading||performance.now()<applauseRetryAt)return;
 clipLoading=fetch('/arena/applause-correct-v1.mp3',{credentials:'omit',signal:AbortSignal.timeout?.(12000)})
  .then(r=>r.ok?r.arrayBuffer():null).then(x=>x&&ac.decodeAudioData(x)).then(x=>clapClip=x)
  .catch(()=>{}).finally(()=>{clipLoading=null;if(!clapClip)applauseRetryAt=performance.now()+15000});
}
// Schedule from the physics event timeline on the audio clock, not in
// requestAnimationFrame. A slow canvas frame or network state poll can
// no longer skip the entire collision sound.
function scheduleShotSounds(){
 if(!audioReady()||!motion||state?.phase!=='rolling'||audioShot===seen)return;
 const elapsed=Math.max(0,(performance.now()-motion.start)/1000);
 if(elapsed>motion.duration+.12)return;
 const lateLimit=lastScheduledShot===seen?.12:.55;
 audioShot=lastScheduledShot=seen;
 let overdue=0;
 const events=motion.events||[];
 for(const [at,kind,value] of events){
  // On mid-shot joins/resume, don't replay outdated effects.
  if(at<elapsed-lateLimit)continue;
  const delay=at<elapsed?Math.min(.09,overdue++*.018):at-elapsed;
  if(kind==='pocket'){
   audio('pocket',.66,delay);
   if(value>0&&lastPot!==seen){lastPot=seen;cheer(delay)}
  }else if(kind==='strike'){
   if(lastSound!==seen){lastSound=seen;audio('cue',Number(value)||.4,delay)}
  }else if(kind==='hit'||kind==='rail')audio(kind,Number(value)||.4,delay);
 }
}
function warmAudio(){
 if(!audioReady())return;
 if(!warm){warm=true;for(const k of ['cue','hit','rail','pocket'])sfx(k)}
 loadApplause();scheduleShotSounds();
}
function unlock(){
 if(!sound||!audioActive||document.hidden)return;
 try{
  if(!ac){
   ac=new (window.AudioContext||window.webkitAudioContext)();
   ac.addEventListener?.('statechange',()=>{if(ac.state==='running')warmAudio();else stopAudio()});
  }
  if(ac.state==='running'){warmAudio();return}
  if(!audioResume){
   // Invoke on the real touch/click; iOS may decline the first gesture.
   audioResume=Promise.resolve(ac.resume()).then(warmAudio).catch(()=>{}).finally(()=>{audioResume=null});
  }
 }catch{}
}
function warn(){
 if(!audioReady())return;
 const t=ac.currentTime,s=ac.createOscillator(),v=ac.createGain();s.frequency.value=940;v.gain.setValueAtTime(.08,t);v.gain.exponentialRampToValueAtTime(.0002,t+.105);s.connect(v);v.connect(ac.destination);
 audioNodes.add(s);s.onended=()=>{audioNodes.delete(s);s.disconnect();v.disconnect()};s.start();s.stop(t+.108);
}
$('audioToggle').onclick=()=>{
 sound=!sound;$('audioToggle').setAttribute('aria-pressed',String(sound));$('audioToggle').textContent=sound?'🔊 الصوت':'🔇 الصوت';
 try{localStorage.carromSound=sound?'on':'off'}catch{}
 if(sound)unlock();else stopAudio();
};
if(!sound){$('audioToggle').textContent='🔇 الصوت';$('audioToggle').setAttribute('aria-pressed','false')}
const camera={zoom:1,flip:false,x:0,y:0};
const clamp=(v,lo,hi)=>Math.max(lo,Math.min(hi,v));
function boardToView(x,y){
 const k=camera.flip?-camera.zoom:camera.zoom;
 return [P/2+camera.x+k*(x-W/2),P/2+camera.y+k*(y-W/2)];
}
function viewToBoard(x,y){
 const k=camera.flip?-camera.zoom:camera.zoom;
 return [(x-P/2-camera.x)/k+W/2,(y-P/2-camera.y)/k+W/2];
}
function positionCamera(){
 const limit=(camera.zoom-1)*P/2;
 camera.x=clamp(camera.x,-limit,limit);camera.y=clamp(camera.y,-limit,limit);
 $('viewZoomOut').disabled=camera.zoom<=1;
 $('viewZoomIn').disabled=camera.zoom>=2.2;
 $('viewFlip').setAttribute('aria-pressed',String(camera.flip));
 requestPaint();
}
function resetCamera(){
 Object.assign(camera,{zoom:1,flip:false,x:0,y:0});
 positionCamera();
}
function zoomTo(z,x=P/2,y=P/2,atX=x,atY=y){
 const [a,b]=viewToBoard(x,y);
 camera.zoom=clamp(z,1,2.2);
 const [cx,cy]=boardToView(a,b);
 camera.x+=atX-cx;camera.y+=atY-cy;
 positionCamera();
}
$('viewZoomOut').onclick=()=>zoomTo(camera.zoom-.25);
$('viewZoomIn').onclick=()=>zoomTo(camera.zoom+.25);
$('viewFlip').onclick=()=>{camera.flip=!camera.flip;camera.x=-camera.x;camera.y=-camera.y;positionCamera()};
$('viewReset').onclick=resetCamera;
resetCamera();
function guideGeometry(x,y,a,rows){
 const dx=Math.sin(a),dy=-Math.cos(a);
 const edge=(at,delta)=>Math.abs(delta)<1e-7?Infinity:(delta>0?W-4-at:4-at)/delta;
 const end=Math.max(20,Math.min(edge(x,dx),edge(y,dy)));
 let collision=end;
 for(const [id,xx,yy] of rows){
  if(!id)continue;
  const [u,v]=piv(xx,yy,zoomSide),ox=u-x,oy=v-y,forward=ox*dx+oy*dy,cross=ox*dy-oy*dx;
  if(forward>0&&Math.abs(cross)<30.2)collision=Math.min(collision,Math.max(17.5,forward-Math.sqrt(30.2**2-cross**2)));
 }
 return {dx,dy,end,collision};
}
function drawGuide(rows){
 const x=W/2+offset*HALF,y=BASE,{dx,dy,end,collision}=guideGeometry(x,y,localAngle,rows);
 const path=(start,finish)=>{g.beginPath();g.moveTo(x+dx*start,y+dy*start);g.lineTo(x+dx*finish,y+dy*finish)};
 g.save();g.lineCap='round';
 if(end>collision+6){
  path(collision,end);g.setLineDash([6,9]);g.lineWidth=4.5;g.strokeStyle='#3d271eb0';g.stroke();
 }
 if(collision>22){
  path(20,collision);g.setLineDash([9,7]);g.lineWidth=8;g.strokeStyle='#3b241c';g.stroke();
  g.lineWidth=3.5;g.strokeStyle='#fff8df';g.stroke();
 }
 g.setLineDash([]);g.fillStyle='#fff8df';g.strokeStyle='#3b241c';g.lineWidth=2.2;
 g.beginPath();g.arc(x+dx*end,y+dy*end,5,0,Math.PI*2);g.fill();g.stroke();
 if(end>collision+6){
  g.beginPath();g.arc(x+dx*collision,y+dy*collision,6.5,0,Math.PI*2);g.strokeStyle='#3b241c';g.lineWidth=4.5;g.stroke();
  g.strokeStyle='#fff8df';g.lineWidth=2;g.stroke();
 }
 g.restore();
}
function requestPaint(){
 if(paintPending||document.hidden||!state||$('game').hidden)return;
 paintPending=true;requestAnimationFrame(paint);
}
function syncClock(){
 clearTimeout(clockTimer);clockTimer=null;
 if(document.hidden||!state||$('game').hidden)return;
 const t=performance.now(), ready=state.phase==='ready', paused=state.phase==='paused';
 const left=paused?Math.max(0,state.left||0):Math.max(0,Math.ceil((deadline-t)/1000));
 const clock=$('clock'),timeText=ready||paused?num(left)+' ث':'';
 if(clock.textContent!==timeText)clock.textContent=timeText;
 clock.classList.toggle('urgent',ready&&left<=10);
 if(ready&&left>0&&state.timerHuman!==false&&left<=10){
  const key=[room,state.boardNo,state.shotSeq,state.turnName,left].join('/');
  if(lastWarning!==key){lastWarning=key;warn()}
 }
 if(ready&&left>0)clockTimer=setTimeout(syncClock,Math.max(24,deadline-t-(left-1)*1000+12));
}
function paint(t){
 paintPending=false;
 if(document.hidden)return;
 if(state&&state.phase!=='lobby'&&!$('game').hidden){
  const roll=state.phase==='rolling'&&motion, rows=state.balls||[],t2=Math.max(0,(t-(roll?.start||0))/1000);
  const dpr=Math.min(2,devicePixelRatio||1), width=Math.max(1,Math.round(canvas.clientWidth*dpr));
  const paintKey=[state.rev,zoomSide,offset,localAngle,power,width,camera.zoom,camera.flip,camera.x,camera.y,roll?Math.floor(t2*65):0].join('/');
  if(lastDraw!==paintKey){
   lastDraw=paintKey;if(canvas.width!==width){canvas.width=width;canvas.height=width}
   g.setTransform(width/P,0,0,width/P,0,0);
   g.fillStyle='#2a1a15';g.fillRect(0,0,P,P);
   g.save();g.translate(P/2+camera.x,P/2+camera.y);
   const k=camera.flip?-camera.zoom:camera.zoom;
   g.scale(k,k);g.translate(-P/2,-P/2);
   g.drawImage(backdrop,0,0);g.translate(M,M);
   if(state.phase==='ready'&&state.turn)drawGuide(rows);
   if(roll){
    const f=roll.frames||[],at=t2/Math.max(.02,roll.duration)*(f.length-1),i=Math.min(f.length-1,Math.floor(at)),p=at-i;
    const a=f[i]||rows;
    if(roll.cacheIndex!==i){roll.cacheIndex=i;roll.after=new Map((f[i+1]||a).map(z=>[z[0],z]));}
    const after=roll.after;
    for(const [id,x,y] of a){const next=after.get(id);const [xx,yy]=piv(x+(next?(next[1]-x)*p:0),y+(next?(next[2]-y)*p:0),zoomSide);g.drawImage(sprite(id),xx-24,yy-24,48,48)}
   }else{
    for(const [id,x,y] of rows){const [xx,yy]=piv(x,y,zoomSide);g.drawImage(sprite(id),xx-24,yy-24,48,48)}
    if(state.phase==='ready'&&state.turn)g.drawImage(sprite(0),320+offset*HALF-24,BASE-24,48,48);
   }
   g.restore();
  }
  if(roll&&t2<=roll.duration+.08)requestPaint();
 }
}
if(typeof ResizeObserver==='function')new ResizeObserver(requestPaint).observe(canvas);
window.addEventListener('resize',requestPaint,{passive:true});
function expandMotion(motion){
 if(motion.encoding!=='delta1')return motion;
 const positions=new Map();
 return {...motion,frames:motion.frames.map(delta=>{
  for(const row of delta){if(row.length===1)positions.delete(row[0]);else positions.set(row[0],row)}
  return Array.from(positions.values()).sort((a,b)=>a[0]-b[0]);
 })};
}
function apply(s){
 if(!s||!s.phase)return;
 const prev=state;
 if(prev?.room!==s.room){stopAudio();room=s.room||room;seen=0;lastScheduledShot=0;lastSound=0;lastPot=0;beforeKey='';lastDraw='';motion=null;resetCamera()}
 zoomSide=Number.isInteger(s.side)&&s.side>=0&&s.side<=3?s.side:0;
 if(s.motion&&s.shotSeq!==seen){stopAudio();motion={...expandMotion(s.motion),start:performance.now()-(s.elapsed||0)*1000,event:0};seen=s.shotSeq}
 if(s.phase!=='rolling')motion=null;
 const a=s.shotAudio;
 if(a&&!motion&&audioReady()&&a.seq!==lastSound){lastSound=a.seq;if(a.elapsed<.20)audio('cue',a.power)}
 if(a&&s.phase!=='rolling'&&audioReady()&&a.potted>0&&a.seq!==lastPot&&a.elapsed<=(a.duration??a.elapsed)+.35){lastPot=a.seq;audio('pocket',.6);cheer()}
 const key=[s.room,s.boardNo,s.shotSeq,s.turnName,s.turn].join('/');
 if(s.phase==='ready'&&key!==beforeKey){localAngle=0;offset=typeof s.offset==='number'?s.offset:0;$('aim').value='0';$('offset').value=String(offset);beforeKey=key}
 state=s;deadline=performance.now()+(s.leftMs??(s.left||0)*1000);scheduleShotSounds();render();syncClock();requestPaint();
 window.CarromVoice?.render(s.member&&!s.spectator?s.voice:null);
}
function render(){
 const s=state;if(!s)return;
 window.GameLeaderboard?.show(s,s.room||room);
 const lobby=s.phase==='lobby',fin=s.phase==='finished',ready=s.phase==='ready', paused=s.phase==='paused', closeable=ready||paused;
 $('lobby').hidden=!lobby;$('game').hidden=lobby||fin;$('result').hidden=!fin;document.body?.classList.toggle('playing',!lobby&&!fin);
 $('notice').textContent=s.note||'';
 const lobbyInvite=window.ArcadeInvite?.show?.(s.invite);
 const watcher=Boolean(s.spectator), canShare=!watcher&&s.member&&Boolean(shareURL(s.shareUrl))&&!fin&&!(lobby&&lobbyInvite), spectatorCount=Number(s.spectatorCount)||0;
 const hostEntry=!s.privateSolo&&s.host&&s.member&&!watcher&&!fin;
 $('watchBar').hidden=(!canShare&&!watcher&&!spectatorCount&&!hostEntry)||fin;
 $('entryToggle').hidden=!hostEntry;
 $('entryToggle').textContent=s.entryOpen===false?'فتح الدخول':'قفل الدخول';
 $('share').hidden=!canShare;
 $('share').textContent=lobby?'مشاركة رابط المباراة':'مشاركة رابط المشاهدة';
 $('watchStatus').textContent=(watcher?'👁 مشاهدة مباشرة':'')+(spectatorCount?(watcher?' · ':'')+num(spectatorCount)+' مشاهد':'')+(s.entryOpen===false?(watcher||spectatorCount?' · ':'')+'الدخول مقفل':'');
 if(lobby){
  $('seatCount').textContent=s.mode?'اللاعبون المنضمون '+num(s.count||0)+' من '+num(s.capacity||2):s.privateSolo?'تدريب خاص ضد الكمبيوتر.':'فردي، زوجي، أو تدريب ضد الكمبيوتر.';
  const canChangeGroupMode=!s.privateSolo&&s.member&&s.count===1;
  for(const k of ['human','doubles','computer']){
   $(k).hidden=!s.host||(s.privateSolo?k!=='computer'||Boolean(s.mode):Boolean(s.mode)&&(!canChangeGroupMode||k===s.mode));
  }
  $('join').hidden=s.entryOpen===false||!!s.member||!(s.mode==='human'||s.mode==='doubles')||(s.count>=s.capacity);
  $('invite').hidden=!!s.privateSolo||!s.host||s.invitePosted||!s.mode;$('cancel').hidden=!s.host;
 }
 $('turn').textContent=paused?'⏸️ توقف مؤقت':s.phase==='between'?'جارٍ تجهيز اللوح التالي…':s.phase==='simulating'?'جارٍ تجهيز الضربة…':ready?(s.turn?'دورك في الضرب':'الدور على '+(s.turnName||'المنافس')):'القطع تتحرك…';
 $('boardNo').textContent='الجولة '+num(s.boardNo||1);
 for(const [i,k] of ['white','black'].entries())$(k).textContent=num(s.pots?.[i]||0)+' قطع · '+num(s.totals?.[i]||0)+' نقطة';
 const queenName=s.queenTeam===0?'الأبيض':s.queenTeam===1?'الأسود':'الفريق';
 $('queen').textContent=s.queen==='pending'?'◉ الملكة تحتاج تغطية من '+queenName:s.queen==='covered'?'◉ الملكة مغطّاة لصالح '+queenName:'◉ الملكة الحمراء على اللوح';
 $('controls').hidden=watcher||!(ready&&s.turn);$('shoot').disabled=busy;$('shoot').textContent=busy?'جارٍ الضرب…':'اضرب';
 $('pause').hidden=watcher||!ready||!s.member;$('resume').hidden=watcher||!paused||!s.member;$('resign').hidden=watcher||!closeable||!s.member;
 const roster=s.roster||[], rosterKey=JSON.stringify(roster.map(p=>[p.team,p.name,p.mine,p.turn]));
 if(rosterKey!==lastRoster){
  lastRoster=rosterKey;
  $('roster').replaceChildren(...roster.map(p=>{const el=document.createElement('span');el.className=p.turn?'on':'';el.textContent=(p.team===0?'⚪ ':'⚫ ')+p.name+(p.mine?' · أنت':'');el.title=el.textContent;return el}));
 }
 if(fin){$('resultTitle').textContent=s.result?.won?'🏆 فزت بالكيرم':s.result?.hasWinner?'الفائز: '+s.result.name:'انتهت المباراة';$('resultBody').textContent=s.result?.reason||'';$('replay').hidden=watcher||!s.canReplay}
 const items=Array.isArray(s.chat)?s.chat:null;
 $('chat').hidden=!items||fin;
 const sig=JSON.stringify(items);
 if(sig!==lastChat){
  lastChat=sig;
  $('messages').replaceChildren(...(items||[]).map(m=>{const el=document.createElement('div'),name=document.createElement('b');el.className=(m.mine?'mine ':'')+(m.spectator?'spectator-message':'');name.textContent=(m.mine?'أنت':m.name||'مشارك')+(m.spectator?' · مشاهد':'');el.append(name,document.createTextNode(m.text||''));return el}));
  $('messages').scrollTop=$('messages').scrollHeight;
 }
}
async function send(action,extra={},signal,keepalive=false){
 const res=await fetch('/api/arena',{method:'POST',credentials:'omit',cache:'no-store',keepalive,signal:signal||AbortSignal.timeout?.(9000),headers:{'Content-Type':'application/json','X-Telegram-Init-Data':tg.initData},body:JSON.stringify({room,action,page:pageId,rev:state?.rev,seen,motionEncoding:'delta1',device:window.CarromVoice?.device,...extra})});
 const out=await res.json();
 if(!res.ok){if(action==='state'&&!signal?.aborted&&[401,403,410].includes(res.status)){terminal=true;window.GameLeaderboard?.show(null);window.CarromVoice?.reset();for(const k of ['lobby','game','chat','result'])$(k).hidden=true;}throw Error(out.error||'تعذّر الاتصال بالمباراة.')}
 return out;
}
window.CarromVoice?.configure((action,body,keepalive=false)=>send(action,body,undefined,keepalive));
function pollDelay(s){
 if(s?.phase==='simulating')return 240;
 if(s?.phase==='rolling')return 380;
 if(s?.phase==='finished')return 3200;
 if(s?.phase==='ready'&&!s.turn)return 500;
 return 725;
}
function schedule(){clearTimeout(timer);if(!busy&&!poll&&!terminal&&!document.hidden)timer=setTimeout(()=>go(),pollDelay(state))}
async function go(action='state',extra={}){
 if(terminal||!room||!tg?.initData||document.hidden)return false;
 if(action==='state'){
  if(poll||busy)return false;
  const pending=new AbortController();poll=pending;const watchdog=setTimeout(()=>pending.abort(),5000);
  try{const value=await send(action,extra,pending.signal);if(poll===pending&&!pending.signal.aborted)apply(value)}
  catch(e){if(poll===pending&&!pending.signal.aborted)$('notice').textContent=e.message||'الاتصال متقطع.'}
  finally{clearTimeout(watchdog);if(poll===pending){poll=null;schedule()}}return true;
 }
 if(busy)return false;
 const pending=poll;poll=null;pending?.abort();busy=true;clearTimeout(timer);render();
 try{
  const value=await send(action,extra);
  if(value.go&&value.state){const url=new URL(location.href);url.searchParams.set('room',value.go);history.replaceState(null,'',url);apply(value.state)}
  else apply(value);return true;
 }catch(e){$('notice').textContent=e.message||'الاتصال متقطع.';return false}
 finally{busy=false;if(state){$('shoot').disabled=false;$('shoot').textContent='اضرب'}schedule()}
}
for(const el of document.querySelectorAll('[data-action]'))el.onclick=()=>{unlock();const action=el.dataset.action;if(action==='resign'||action==='cancel'){const q=action==='resign'?'تنسحب من المباراة؟':'تلغي المباراة؟';if(tg?.showConfirm)tg.showConfirm(q,ok=>{if(ok)void go(action)});else if(confirm(q))void go(action)}else void go(action)};
function shareURL(raw){
 try{const u=new URL(raw);return u.protocol==='https:'&&u.hostname==='t.me'&&!u.username&&!u.password?u.href:null}catch{return null}
}
$('entryToggle').onclick=()=>{if(state?.host&&!state.spectator)void go('set_entry',{open:state.entryOpen===false})};
$('share').onclick=()=>{
 const url=shareURL(state?.shareUrl);
 if(!url||state?.spectator)return;
 const share='https://t.me/share/url?url='+encodeURIComponent(url);
 if(tg?.openTelegramLink)tg.openTelegramLink(share);
 else window.open(share,'_blank','noopener,noreferrer');
};
$('offset').oninput=e=>{offset=Number(e.target.value);requestPaint()};
$('aim').oninput=e=>{localAngle=Number(e.target.value)*Math.PI/180;requestPaint()};
$('power').oninput=e=>{power=Number(e.target.value)/100;$('powerValue').textContent=num(power*100)+'٪';requestPaint()};
const fingers=new Map();let dragging=false,multi=false,initialAim=null;
function touchPoint(e){
 const r=canvas.getBoundingClientRect();
 return [(e.clientX-r.left)/r.width*P,(e.clientY-r.top)/r.height*P];
}
function aimTouch(x,y){
 if(state?.spectator||state?.phase!=='ready'||!state.turn||busy)return;
 if(x<0||x>W||y<0||y>W)return;
 const near=(state.balls||[]).some(([id,u,v])=>{const [xx,yy]=piv(u,v,zoomSide);return id&&Math.hypot(x-xx,y-yy)<23});
 if(!near&&Math.abs(y-BASE)<=12&&Math.abs(x-320)<=HALF+16){
  offset=clamp((x-320)/HALF,-1,1);$('offset').value=String(offset);requestPaint();return;
 }
 const dx=x-(320+offset*HALF),dy=BASE-y;
 if(Math.hypot(dx,dy)<2)return;
 localAngle=Math.atan2(dx,dy);$('aim').value=String(localAngle*180/Math.PI);requestPaint();
}
canvas.addEventListener('pointerdown',e=>{
 if(!fingers.size){dragging=false;multi=false;initialAim={offset,localAngle}}
 const p=touchPoint(e);
 fingers.set(e.pointerId,p);
 if(fingers.size>1){
  dragging=true;
  if(!multi&&initialAim){
   ({offset,localAngle}=initialAim);$('offset').value=String(offset);$('aim').value=String(localAngle*180/Math.PI);requestPaint();
  }
  multi=true;
 }else if(camera.zoom===1)aimTouch(...viewToBoard(...p));
 try{canvas.setPointerCapture?.(e.pointerId)}catch{}
 unlock();
});
canvas.addEventListener('pointermove',e=>{
 const old=fingers.get(e.pointerId);if(!old)return;
 const p=touchPoint(e),other=[...fingers].find(([id])=>id!==e.pointerId)?.[1];
 if(other){
  const a=Math.hypot(old[0]-other[0],old[1]-other[1]),b=Math.hypot(p[0]-other[0],p[1]-other[1]);
  if(a>4&&b>4)zoomTo(camera.zoom*b/a,(old[0]+other[0])/2,(old[1]+other[1])/2,(p[0]+other[0])/2,(p[1]+other[1])/2);
  fingers.set(e.pointerId,p);
 }else if(camera.zoom>1&&(dragging||Math.hypot(p[0]-old[0],p[1]-old[1])>7)){
  camera.x+=p[0]-old[0];camera.y+=p[1]-old[1];
  fingers.set(e.pointerId,p);dragging=true;positionCamera();
 }else if(!multi&&camera.zoom===1){
  fingers.set(e.pointerId,p);aimTouch(...viewToBoard(...p));
 }
});
canvas.addEventListener('pointerup',e=>{
 if(!fingers.delete(e.pointerId)||multi||dragging)return;
 aimTouch(...viewToBoard(...touchPoint(e)));
 if(document.activeElement===$('message'))$('message').blur?.();
});
canvas.addEventListener('pointercancel',e=>{fingers.delete(e.pointerId);multi=true});
canvas.addEventListener('gesturestart',e=>e.preventDefault(),{passive:false});
canvas.addEventListener('gesturechange',e=>e.preventDefault(),{passive:false});
$('shoot').onclick=()=>{if(state?.spectator||state?.phase!=='ready'||!state.turn||busy)return;unlock();const [x,y]=worldStriker(),[a,b]=inverse(320+offset*HALF+Math.sin(localAngle)*25,BASE-Math.cos(localAngle)*25,zoomSide);void go('shoot',{offset,angle:normalized(Math.atan2(b-y,a-x)),power})};
$('rulesOpen').onclick=()=>{$('rules').showModal?.();if(!$('rules').open)$('rules').setAttribute('open','')};$('rulesClose').onclick=()=>{$('rules').close?.();$('rules').removeAttribute('open')};
$('messageForm').onsubmit=async e=>{e.preventDefault();const input=$('message'),text=input.value.trim();if(text&&await go('chat',{text})&&input.value.trim()===text)input.value=''};
document.addEventListener('pointerdown',unlock,{capture:true,passive:true});
document.addEventListener('pointerup',unlock,{capture:true,passive:true});
document.addEventListener('touchend',unlock,{capture:true,passive:true});
document.addEventListener('keydown',unlock,{capture:true});
document.addEventListener('visibilitychange',()=>{if(document.hidden){audioActive=false;stopAudio();window.CarromVoice?.leave();clearTimeout(timer);const pending=poll;poll=null;pending?.abort()}else{audioActive=true;if(ac)unlock();requestPaint();void go()}syncClock()});
window.addEventListener('pageshow',()=>{audioActive=true;if(ac)unlock()});
window.addEventListener('pagehide',e=>{audioActive=false;stopAudio();window.CarromVoice?.leave();if(!e.persisted&&room&&tg?.initData&&state?.member&&state.phase!=='finished')void send('close_page',{closeMatch:room},null,true).catch(()=>{})});
if(room&&tg?.initData)void go();else $('notice').textContent='افتح الكيرم من زر الألعاب التفاعلية في القروب.';

window.AppsNavigation?.beforeLeave(()=>{
 if(terminal||!tg?.initData||!room)return true;
 if(busy||!state&&poll){$('notice').textContent='لحظة، انتظر اكتمال الطلب قبل الرجوع.';return false}
 if(!state?.member||state.spectator||state.phase==='finished')return true;
 const warning=state.phase==='lobby'?(state.host?'الرجوع يلغي دعوة الكيرم. تريد المتابعة؟':'الرجوع يخرجك من انتظار مباراة الكيرم. تريد المتابعة؟'):'الرجوع الآن يُعد انسحابًا ويُنهي مباراة الكيرم. تريد المتابعة؟';
 return window.AppsNavigation.confirm(warning);
});
