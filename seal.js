'use strict';
(() => {
const $=id=>document.getElementById(id), E=window.SealEngine, tg=window.Telegram?.WebApp;
const q=new URLSearchParams(location.search), group=q.get('group'), room=q.get('room');
const online=Boolean(group && room), n=x=>String(x).replace(/\d/g,c=>'٠١٢٣٤٥٦٧٨٩'[+c]);
const dirs={up:[0,-1],right:[1,0],down:[0,1],left:[-1,0]};
const sealRole={runner:'الفقمة',hunter:'الشبح'};
const graphic=$('board'), flat=$('flat'), ctx=flat.getContext('2d');
let renderer, lite=false, failed3d=false;try {lite=localStorage.getItem('seal-lite')==='yes'}catch{}
let board=E.create(), local=!online, mode='idle', role='runner', round=null, notice='', sound=true, audio, noise, ambient, lastWet=false, nearAt=0, boostUntil=0, threat=false;
let direction=null,pending=null,sendDirection=false, working=false, nextPoll=0, movedAt=0, enemyAt=0, keyboard='', touch=null;
let stageBase=0, clearedFood=false, statsSent=false, connectLost=false, pausedByHelp=false, boundScore=null,lastPhase='';
let checkpoints={stage:1,score:0};
try {
 const x=JSON.parse(localStorage.getItem('seal-campaign-v1')||'null');
 if(x&&Number.isInteger(x.stage)&&x.stage>=1&&x.stage<=30&&Number.isInteger(x.score)&&x.score>=0&&x.score<=25000)checkpoints=x;
 sound=localStorage.getItem('seal-sound-v1')!=='off';
} catch {}
function initGraphics(){
  if(lite)return;
  try{renderer=window.Seal3D?.create(graphic);failed3d=!renderer}
  catch{failed3d=true}
}
function renderLabel(){
 const showingLite=lite||failed3d;
 $('renderMode').textContent=showingLite?'جرّب العرض الثلاثي':'عرض خفيف';
 $('renderMode').setAttribute('aria-pressed',String(showingLite));
}
initGraphics();renderLabel();
$('renderMode').onclick=()=>{
 if(failed3d){failed3d=false;lite=false;graphic.hidden=false;initGraphics()}
 else {lite=!lite;if(!lite){graphic.hidden=false;if(!renderer)initGraphics()}}
 try{localStorage.setItem('seal-lite',lite?'yes':'no')}catch{}
 renderLabel();
};
graphic.addEventListener('webglcontextlost',event=>{event.preventDefault();failed3d=true;renderLabel()});
const hash=location.hash.startsWith('#tgWebApp')?location.hash:'';
const backTo=online?'/lounge/?group='+encodeURIComponent(group)+hash:'/lounge/?mode=solo'+hash;
$('back').href=backTo;
tg?.ready?.(); tg?.expand?.();
try { tg?.BackButton?.show?.(); tg?.BackButton?.onClick?.(goBack); } catch {}
function soundLabel(){
 $('sound').textContent=sound?'🔊':'🔇';
 $('sound').setAttribute('aria-pressed',String(sound));
}
soundLabel();
function audioStart(){
 if(!sound)return;
 try{
   audio??=new (window.AudioContext||window.webkitAudioContext)();
   if(!noise){
    noise=audio.createBuffer(1,Math.ceil(audio.sampleRate*.12),audio.sampleRate);
    const data=noise.getChannelData(0);
    for(let i=0;i<data.length;i++)data[i]=(Math.random()*2-1)*(1-i/data.length);
   }
   if(!ambient){
    const wet=audio.createBuffer(1, audio.sampleRate*2,audio.sampleRate),samples=wet.getChannelData(0);
    let current=0;
    for(let i=0;i<samples.length;i++){
      current=.94*current+.06*(Math.random()*2-1);
      samples[i]=current*(.74+.26*Math.sin(i/samples.length*6.28));
    }
    const wash=audio.createBufferSource(),low=audio.createBiquadFilter();
    ambient=audio.createGain();ambient.gain.value=0;wash.buffer=wet;wash.loop=true;
    low.type='lowpass';low.frequency.value=370; wash.connect(low);low.connect(ambient);ambient.connect(audio.destination);wash.start();
   }
   if(audio.state==='suspended')void audio.resume().catch(()=>{});
 }catch{}
}
$('sound').onclick=()=>{sound=!sound;try{localStorage.setItem('seal-sound-v1',sound?'on':'off')}catch{}if(sound)audioStart();else audio?.suspend().catch(()=>{});soundLabel()};
function cue(type){
 if(!sound||document.hidden||audio?.state!=='running')return;
 const at=audio.currentTime;
 const gain=audio.createGain(), src=type==='eat'?audio.createBufferSource():audio.createOscillator();
 const duration={eat:.07,key:.22,gate:.34,near:.11,hit:.29,win:.42}[type]||.11;
 gain.gain.setValueAtTime(.0001,at);gain.gain.exponentialRampToValueAtTime(type==='near'?.035:.13,at+.012);
 gain.gain.exponentialRampToValueAtTime(.0001,at+duration);
 if(type==='eat'){
  src.buffer=noise;const f=audio.createBiquadFilter();f.type='bandpass';f.frequency.value=970;f.Q.value=.8;src.connect(f);f.connect(gain);
 }else{
  const shape={gate:[310,700],key:[625,955],near:[115,79],hit:[190,43],win:[460,970]}[type]||[200,120];
  src.type='sine';src.frequency.setValueAtTime(shape[0],at);src.frequency.exponentialRampToValueAtTime(shape[1],at+duration);src.connect(gain);
 }
 gain.connect(audio.destination);src.start(at);src.stop(at+duration+.01);
}
const keyText='ظهر المفتاح! ابحث عنه، الباب ما يفتح بدونه.';
const carryText='المفتاح معك! ابحث عن لوحة «خروج».';
function runnerGoal(){return board.remaining?'اجمع الجواهر وابتعد عن الشبح والحارس.':board.hasKey?carryText:keyText}
function events(list){
 for(const e of list){
  if(e.type==='collect'){cue(e.gold?'gate':'eat');if(e.gold)boostUntil=performance.now()+2400;postUse()}
  else if(e.type==='caught')cue('hit');
  else if(e.type==='clear'||e.type==='win')cue('win');
  else if(e.type==='key_reveal'){cue('key');$('hint').textContent=keyText}
  else if(e.type==='key_pickup'){cue('key');$('hint').textContent=carryText}
  else if(e.type==='locked')$('hint').textContent=board.remaining?'الباب مقفّل: بقي '+n(board.remaining)+' جوهرة.':'الباب مقفّل: خذ المفتاح أول.';
 }
 if(!clearedFood&&board.remaining===0){clearedFood=true;if(!list.some(e=>e.type==='key_reveal'))$('hint').textContent=runnerGoal()}
}
async function api(action, data={}){
 const response=await fetch('/api/lounge',{method:'POST',credentials:'omit',cache:'no-store',
 headers:{'Content-Type':'application/json','X-Telegram-Init-Data':tg?.initData||''},
 body:JSON.stringify({group:online?group:'private',room,action,...data}),signal:AbortSignal.timeout?.(4500)});
 const x=await response.json();if(!response.ok){const er=Error(x.error||'تعذر تحديث الجولة.');er.refused=response.status===400||response.status===403;throw er}return x;
}
function postUse(){
 if(!online&&!statsSent&&tg?.initData){statsSent=true;void api('seal_practice').catch(()=>{statsSent=false})}
}
function say(title,text,label,handler,tag='ممرّات الجليد'){
 $('overlay').hidden=false;$('title').textContent=title;$('notice').textContent=text;$('tag').textContent=tag;
 const p=$('primary');p.hidden=!handler;p.textContent=label||'';p.onclick=handler||null;
}
function hud(){
 const label=board.remaining?'باقي الجواهر':'المفتاح';
 if($('foodLabel').textContent!==label)$('foodLabel').textContent=label;
 const vals={stage:n(board.stage)+' من ٣٠',score:n(board.score),food:board.remaining?n(board.remaining):board.hasKey?'معك':'ابحث عنه'};
 for(const [key,val] of Object.entries(vals))if($(key).textContent!==val)$(key).textContent=val;
}
function start(stage,score,who='runner'){
 local=true; role=who; board=E.create(stage,score); stageBase=score;
 clearedFood=false;boostUntil=0;threat=false; mode='playing';$('overlay').hidden=true;$('share').hidden=true;$('openChat').hidden=true;if($('chat').open)$('chat').close();
 $('pause').hidden=false;$('pause').textContent='إيقاف مؤقت';
 $('roles').hidden=who==='runner';$('roles').textContent='دورك: الشبح · الفقمة يتحكم بها الكمبيوتر';
 $('hint').textContent='اسحب المقبض بإبهامك أو اضغط أحد الأسهم.';
 direction=null;pending=null;dropStick();audioStart();hud();
 movedAt=performance.now()-board.playerMs; enemyAt=performance.now()+350;
}
function saveCheckpoint(stage,score){
 if(online||stage<=checkpoints.stage)return;
 checkpoints={stage,score};
 try {localStorage.setItem('seal-campaign-v1',JSON.stringify(checkpoints))}catch{}
}
function finishLocal(){
 if(mode!=='playing')return;
 mode='finished';setDirection(null);dropStick();advAlert(performance.now(),false);$('pause').hidden=true;
 const iWon=role==='runner'?board.status!=='caught':board.status==='caught';
 if(iWon&&board.stage<30){
  if(role==='runner')saveCheckpoint(board.stage+1,board.score);
  say('نجحت في المرحلة '+n(board.stage),role==='runner'?'المرحلة التالية أصعب. نقاطك تبقى معك.':'أمسكت بالفقمة. المتاهة التالية أصعب.','المرحلة التالية',()=>start(board.stage+1,board.score,role));
 }else if(iWon){
  say('بطل ممرّات الجليد!','أنهيت المرحلة الأخيرة. رصيدك: '+n(board.score)+' نقطة.','جولة جديدة',()=>start(1,0,role));
 }else{
  say(role==='runner'?'أمسكوا بالفقمة!':'هربت الفقمة!','جرّب طريقًا ثانيًا. تعاد المرحلة من رصيدها عند البداية.','حاول مرة أخرى',()=>start(board.stage,stageBase,role));
 }
 if(online){$('share').textContent='الرجوع للألعاب';$('share').onclick=goBack;$('share').hidden=false}
}
function turnHunter(){
 const h=board.pursuers[0], path=dirs[direction];
 if(!path)return;
 const x=h.x+path[0],y=h.y+path[1];
 if(board.grid[y]?.[x]!==0||Math.abs(x-board.exit.x)+Math.abs(y-board.exit.y)<=1)return;
 const other=board.pursuers[1];if(other.x===x&&other.y===y)return;
 board.pursuers[0]={x,y};
 if(x===board.player.x&&y===board.player.y){board.status='caught';cue('win')}
}
function smartEscape(){
 const {width,grid,player,pursuers,exit,collectibles,remaining,keyCell,hasKey}=board;
 const key=(x,y)=>y*width+x;
 const startKey=key(player.x,player.y), wall=new Set(pursuers.map(p=>key(p.x,p.y)));
 const visited=new Set([startKey]), queue=[[player.x,player.y,null]];
 for(let i=0;i<queue.length;i++){
  const [x,y,move]=queue[i], id=key(x,y);
  if(move&&(remaining?collectibles.has(id):hasKey?id===key(exit.x,exit.y):id===keyCell))return E.step(board,move);
  for(const [d,[dx,dy]] of Object.entries(dirs)){
   const nx=x+dx,ny=y+dy,j=key(nx,ny);
   if(grid[ny]?.[nx]===0&&(hasKey||j!==key(exit.x,exit.y))&&!visited.has(j)&&!wall.has(j)){
    visited.add(j);queue.push([nx,ny,move||d]);
   }
  }
 }
 const options=Object.entries(dirs).filter(([, [x,y]])=>grid[player.y+y]?.[player.x+x]===0&&!wall.has(key(player.x+x,player.y+y)));
 options.sort((a,b)=>{
  const closest=(d)=>Math.min(...pursuers.map(p=>Math.abs(p.x-player.x-d[0])+Math.abs(p.y-player.y-d[1])));
  return closest(b[1])-closest(a[1]);
 });
 return options[0]?E.step(board,options[0][0]):[];
}
function localTick(now){
 if(mode!=='playing')return;
 if((pending||direction)&&now-movedAt>=board.playerMs*(role==='runner'&&now<boostUntil?.70:1)){
  movedAt=now; const d=pending||direction;pending=null;
  if(role==='hunter'){const old=direction;direction=d;turnHunter();direction=old}
  else if(d)events(E.step(board,d));
 }
 if(now-enemyAt>= (role==='hunter'?Math.max(145,420-board.stage*6)*(now<boostUntil?.70:1):board.enemyMs)){
  enemyAt=now;
  if(role==='runner')events(E.enemyStep(board));
  else{
    events(smartEscape());
    // The computer continues guarding the door when the human is the hunter.
    if(board.status==='playing'&&(board.autoMoves=(board.autoMoves||0)+1)%2===0)
      events(E.enemyStep(board,true));
  }
 }
 advAlert(now,false);
 hud();
 if(board.status!=='playing')finishLocal();
}
function advAlert(now,network){
 const active=mode==='playing'&&role==='runner';
 const danger=active&&board.pursuers.some(p=>Math.abs(p.x-board.player.x)+Math.abs(p.y-board.player.y)<=2);
 const boosted=active&&(network?board.boost:now<boostUntil);
 const frame=$('board').parentElement,h=$('hint');
 frame.classList.toggle('danger',danger);frame.classList.toggle('boost',boosted);
 h.classList.toggle('danger-label',danger&&!boosted);h.classList.toggle('boost-label',boosted);
 if(danger&&now-nearAt>1250){nearAt=now;cue('near')}
 if(boosted)h.textContent='⚡ دفعة الجوهرة الذهبية';
 else if(danger)h.textContent='انتبه! الشبح أو الحارس قريب.';
 else if(threat&&!network)h.textContent=board.remaining===0?runnerGoal():'اسحب المقبض بإبهامك أو اضغط أحد الأسهم.';
 threat=danger||boosted;
}
function setDirection(d){
 if(d===direction)return;
 direction=d;
 if(d)pending=d;
 if(!local&&round?.phase==='playing'){sendDirection=true;void netTick(performance.now())}
 document.querySelectorAll('[data-dir]').forEach(b=>b.classList.toggle('active',b.dataset.dir===d));
}
function dropStick(){
 $('stick').querySelector('i').style.transform='none';
 touch=null;keyboard='';setDirection(null);
}
function stickMove(e){
 const el=$('stick'),box=el.getBoundingClientRect();
 const x=e.clientX-(box.left+box.width/2),y=e.clientY-(box.top+box.height/2);
 const length=Math.hypot(x,y),lim=box.width*.275,s=Math.min(1,lim/Math.max(length,1));
 el.querySelector('i').style.transform='translate('+x*s+'px,'+y*s+'px)';
 setDirection(length<8?null:Math.abs(x)>Math.abs(y)?x>0?'right':'left':y>0?'down':'up');
}
$('stick').onpointerdown=e=>{if(mode!=='playing'||touch!==null)return;e.preventDefault();audioStart();touch=e.pointerId;$('stick').setPointerCapture(e.pointerId);stickMove(e)};
$('stick').onpointermove=e=>{if(touch===e.pointerId)stickMove(e)};
$('stick').onpointerup=$('stick').onpointercancel=$('stick').onlostpointercapture=e=>{if(touch===e.pointerId)dropStick()};
for(const b of document.querySelectorAll('[data-dir]')){
 b.onpointerdown=e=>{if(mode!=='playing')return;e.preventDefault();b.setPointerCapture(e.pointerId);audioStart();setDirection(b.dataset.dir)};
 b.onpointerup=b.onpointercancel=b.onlostpointercapture=()=>setDirection(null);
 b.onclick=e=>{if(e.detail===0&&mode==='playing'){audioStart();setDirection(b.dataset.dir);setDirection(null)}};
}
window.addEventListener('keydown',e=>{
 if(['INPUT','TEXTAREA','BUTTON'].includes(document.activeElement?.tagName)||mode!=='playing')return;
 const d=e.key.startsWith('Arrow')&&e.key.slice(5).toLowerCase();if(!d||!dirs[d])return;
 e.preventDefault();keyboard=e.key;audioStart();setDirection(d);
});
window.addEventListener('keyup',e=>{if(e.key===keyboard){keyboard='';setDirection(null)}});
function pause(){
 if(!local||mode!=='playing')return;
 mode='paused';dropStick();$('pause').hidden=true;
 say('توقفت الجولة','تقدر ترجع تكمل من مكان ما توقفت.','أكمل اللعب',resume);
}
function resume(){
 mode='playing';$('overlay').hidden=true;$('pause').hidden=false;movedAt=enemyAt=performance.now();audioStart();
}
$('pause').onclick=pause;
$('instructions').onclick=()=>{
 pausedByHelp=local&&mode==='playing';if(pausedByHelp)pause();dropStick();$('rules').showModal();
};
$('rulesClose').onclick=()=>$('rules').close();
$('rules').addEventListener('close',()=>{if(pausedByHelp&&mode==='paused')resume();pausedByHelp=false});
async function goBack(e){
 e?.preventDefault?.();
 if(mode==='playing'||mode==='intermission'||mode==='paused'||mode==='lobby'){
  const ok=await (window.AppsNavigation?.confirm?.('تبغى ترجع لقائمة الألعاب؟')??Promise.resolve(window.confirm('تبغى ترجع لقائمة الألعاب؟')));
  if(!ok)return;
  if(!local&&round){dropStick();try{await api('seal_leave')}catch{}}
 }
 location.replace(backTo);
}
$('back').onclick=goBack;
function showMessages(list){
 const box=$('messages'), last=list.at(-1)?.id||0;
 if(boundScore===last)return;boundScore=last;
 const nodes=list.map(m=>{
  const li=document.createElement('li'),who=document.createElement('strong');who.textContent=(m.mine?'أنت':m.name)+': ';li.append(who,document.createTextNode(m.text));return li;
 });
 box.replaceChildren(...nodes);box.scrollTop=box.scrollHeight;
}
function groupRender(x){
 if(!x||local)return;
 const prior=lastPhase;lastPhase=x.phase;round=x;role=x.role;
 $('roles').hidden=false;$('roles').textContent=x.players.map(p=>sealRole[p.role]+': '+(p.mine?'أنت':p.name)).join(' · ');
 if(x.board){
  if(prior==='playing'&&x.board.score>board.score)cue(x.board.boost&&!board.boost?'gate':'eat');
  if(prior==='playing'&&((board.remaining>0&&x.board.remaining===0)||(!board.hasKey&&x.board.hasKey)))cue('key');
  board=x.board;hud();
 }
 const canChat=x.phase==='playing'||x.phase==='intermission';
 $('openChat').hidden=!canChat;
 if(!canChat&&$('chat').open)$('chat').close();
 if(canChat)showMessages(x.chat||[]);
 if(x.phase==='lobby'){
  if(board.stage!==x.stage&&Number.isInteger(x.stage)){board=E.create(x.stage);hud()}
  mode='lobby';say('بانتظار الشبح','تنطلق الجولة تلقائيًا عند دخوله. باقي '+n(x.left)+' ث.','',null);
  const url=x.invite?.url;
  $('share').hidden=!url;
  $('share').onclick=()=>{audioStart();if(!url)return;try{
   const share='https://t.me/share/url?url='+encodeURIComponent(url)+'&text='+encodeURIComponent('🦭 انضم إلى هروب الفقمة');
   if(tg?.openTelegramLink)tg.openTelegramLink(share);else window.open(share,'_blank','noopener');
  }catch{}};
 }else if(x.phase==='playing'){
  mode='playing';$('overlay').hidden=true;$('share').hidden=true;
  $('hint').textContent=(role==='hunter'?'ابحث عن الفقمة؛ الكمبيوتر يحرس الباب.':runnerGoal())+' · '+n(Math.floor(x.left/60))+':'+n(String(x.left%60).padStart(2,'0'));
  advAlert(performance.now(),true);
 }else if(x.phase==='intermission'){
  mode='intermission';sendDirection=false;dropStick();advAlert(performance.now(),true);
  $('share').hidden=true;
  if(prior!=='intermission')cue('win');
  say('هربت الفقمة!', 'تستمر المطاردة مع نفس اللاعبين في المرحلة '+n(Math.min(30,x.stage+1))+' بعد '+n(x.left)+' ث.','',null);
 }else{
  mode='finished';dropStick();advAlert(performance.now(),true);const wins=x.winner===role;
  if(prior==='playing')cue(wins?'win':'hit');
  if(x.phase==='finished'){
   say(wins?'فزت بالجولة!':'انتهت الجولة',wins?'الكمبيوتر يأخذ دور اللاعب الآخر. كمل بنفس دورك.':'حاول مجددًا من قائمة الألعاب.',wins?'أكمل ضد الكمبيوتر':'الرجوع للألعاب',
    wins?()=>start(Math.min(30,board.stage+1),board.score,role):goBack);
  }else say('الدعوة انتهت','ابدأ جولة جديدة من قائمة الألعاب.','الرجوع للألعاب',goBack);
  $('share').hidden=true;
 }
}
async function netTick(now){
 if(local||working||document.hidden||mode==='finished'||(!sendDirection&&now<nextPoll))return;
 working=true;nextPoll=now+(round?.phase==='lobby'?850:230);
 const moving=sendDirection;sendDirection=false;
 // Short taps must still register if the entire gesture happened during a poll.
 const d=moving?(pending||direction):null;
 if(moving)pending=null;
 try{
  const r=await api(moving?'seal_move':'seal_state',moving?{direction:d}:{});
  connectLost=false;groupRender(r.sealState);
  if(moving&&d!==direction)sendDirection=true;
 }catch(err){
  if(!round||err.refused){
   mode='finished';say('تعذّر فتح الجولة',err.refused?err.message:'تأكد من الاتصال وحاول مجددًا.','رجوع',goBack);
  }else{
   nextPoll=now+1100;
   if(!connectLost){$('hint').textContent='انقطع الاتصال. نحاول نرجع للجولة…';connectLost=true}
   if(moving)sendDirection=true;
  }
 }finally{working=false}
}
$('openChat').onclick=()=>{dropStick();$('chat').showModal()};
$('closeChat').onclick=()=>$('chat').close();
$('chatForm').onsubmit=async e=>{
 e.preventDefault();if(local||(mode!=='playing'&&mode!=='intermission'))return;
 const entry=$('chatText'),value=entry.value.trim();if(!value)return;
 const button=e.currentTarget.querySelector('button');button.disabled=true;
 try {const r=await api('seal_chat',{text:value});if(!local&&(lastPhase==='playing'||lastPhase==='intermission'))showMessages(r.sealState?.chat||[]);if(entry.value.trim()===value)entry.value=''}
 catch(err){$('hint').textContent=err.message||'تعذّر إرسال الرسالة.'}finally{button.disabled=false}
};
document.addEventListener('visibilitychange',()=>{
 if(document.hidden){dropStick();if(local)pause();else if(round?.phase==='playing'){
    sendDirection=true;void fetch('/api/lounge',{method:'POST',keepalive:true,credentials:'omit',headers:{'Content-Type':'application/json','X-Telegram-Init-Data':tg?.initData||''},body:JSON.stringify({group,room,action:'seal_move',direction:null})}).catch(()=>{});
 } audio?.suspend().catch(()=>{})}
 else{nextPoll=0;audioStart()}
});
window.addEventListener('blur',()=>dropStick());
if(online){
 $('subtitle').textContent='فقمة وشبح في مطاردة واحدة، والكمبيوتر يحرس الباب.';
 say('جولة ثنائية','نتصل بقروبك ونجهّز الجولة…','',null);
}else{
 board=E.create(checkpoints.stage,checkpoints.score);hud();
 say(checkpoints.stage>1?'أكمل المغامرة':'ابدأ المطاردة',checkpoints.stage>1?'متوقّف عند المرحلة '+n(checkpoints.stage)+' على هذا الجهاز.':'٣٠ مرحلة. اجمع الجواهر، خذ المفتاح، واهرب من الباب.',checkpoints.stage>1?'أكمل المرحلة':'ابدأ اللعب',()=>start(checkpoints.stage,checkpoints.score));
 if(checkpoints.stage>1){$('share').hidden=false;$('share').textContent='ابدأ من المرحلة الأولى';$('share').onclick=()=>start(1,0)}
}
const water=new Image();water.src='/seal/water.webp';
function drawFlat(){
 const d=Math.min(1.4,window.devicePixelRatio||1);
 const w=Math.max(1,Math.round(flat.clientWidth*d)),h=Math.max(1,Math.round(flat.clientHeight*d));
 if(flat.width!==w||flat.height!==h){flat.width=w;flat.height=h}
 const unit=Math.min(w/board.width,h/board.height),dx=unit,dy=unit;
 const ox=(w-board.width*unit)*.5,oy=(h-board.height*unit)*.5;
 ctx.fillStyle='#080d11';ctx.fillRect(0,0,w,h);
 if(water.complete&&water.naturalWidth){ctx.globalAlpha=.24;ctx.drawImage(water,0,0,w,h);ctx.globalAlpha=1}
 for(let y=0;y<board.height;y++)for(let x=0;x<board.width;x++)if(!board.grid[y][x]){
  ctx.fillStyle='#f2f7fc';ctx.fillRect(ox+x*dx,oy+y*dy,dx+1,dy+1);
 }
 for(let y=0;y<board.height;y++)for(let x=0;x<board.width;x++)if(board.grid[y][x]){
  ctx.fillStyle='#527d96';ctx.fillRect(ox+x*dx,oy+y*dy,dx,dy);
  ctx.fillStyle='#526b80';ctx.fillRect(ox+x*dx+1,oy+y*dy+1,dx-2,dy*.78);
  ctx.fillStyle='#8ea7ba';ctx.fillRect(ox+x*dx+3,oy+y*dy+2,dx-6,dy*.18);
 }
 function dot(p,color,rad){
  ctx.beginPath();ctx.ellipse(ox+(p.x+.5)*dx,oy+(p.y+.5)*dy,rad*dx,rad*dy,0,0,6.3);
  ctx.fillStyle=color;ctx.fill();ctx.strokeStyle='#102337';ctx.lineWidth=1.6;ctx.stroke();
 }
 for(const i of board.collectibles){
  const x=ox+(i%board.width+.5)*dx,y=oy+(Math.floor(i/board.width)+.5)*dy,d=dx*(i===board.gold?.22:.165);
  const type=({blue:0,purple:1,red:2})[board.gemTypes?.[i]]??0;
  ctx.beginPath();
  if(type===1&&i!==board.gold){ctx.moveTo(x,y-d);ctx.lineTo(x+d,y+d);ctx.lineTo(x-d,y+d)}
  else if(type===2&&i!==board.gold){ctx.rect(x-d,y-d*.71,d*2,d*1.42)}
  else{ctx.moveTo(x,y-d);ctx.lineTo(x+d,y);ctx.lineTo(x,y+d);ctx.lineTo(x-d,y)}
  ctx.closePath();
  ctx.fillStyle=i===board.gold?'#ffbe42':['#1caeda','#8741cc','#df4a69'][type]||'#1caeda';ctx.fill();ctx.strokeStyle='#194052';ctx.lineWidth=1.3;ctx.stroke();
 }
 dot(board.exit,['cleared','won'].includes(board.status)?'#49ca83':'#c77a34',.28);
 for(let i=0;i<board.pursuers.length;i++)dot(board.pursuers[i],i?'#9b5ce3':'#1c8ecc',.33);
 if(Number.isInteger(board.keyCell)){
  const k=board.keyCell,x=ox+(k%board.width+.5)*dx,y=oy+(Math.floor(k/board.width)+.5)*dy;
  ctx.textAlign='center';ctx.textBaseline='middle';ctx.font='bold '+Math.max(12,dy*.74)+'px system-ui';ctx.fillText('🔑',x,y);
 }
 dot(board.player,'#ed393e',.34);
 const tx=ox+(board.exit.x+.5)*dx,ty=oy+(board.exit.y+.13)*dy,fs=Math.max(6,dy*.34);
 const bw=Math.max(dx*.79,fs*2.26),bh=fs*1.18;
 ctx.fillStyle='#ae232c';ctx.fillRect(tx-bw/2,ty-bh/2,bw,bh);
 ctx.strokeStyle='#fff';ctx.lineWidth=.9;ctx.strokeRect(tx-bw/2,ty-bh/2,bw,bh);
 ctx.font='bold '+fs+'px Tahoma, sans-serif';ctx.textAlign='center';ctx.textBaseline='middle';
 ctx.fillStyle='#fff';ctx.fillText('خروج',tx,ty+.25);

}
let lastDraw=0;
function frame(now){
 if(!document.hidden){
  if(local)localTick(now);else void netTick(now);
  const wet=mode==='playing'&&sound;
  if(ambient&&lastWet!==wet){lastWet=wet;ambient.gain.setTargetAtTime(wet?.095:0,audio.currentTime,.16)}
  if(now-lastDraw>=33){
    lastDraw=now;let ok=false;
    if(!lite&&!failed3d&&renderer){
     try{ok=renderer.draw(board)===true}catch{}
     if(!ok){failed3d=true;renderLabel()}
    }
    if(graphic.hidden!==!ok)graphic.hidden=!ok;if(flat.hidden!==ok)flat.hidden=ok;
    if(!ok)drawFlat();
  }
 }
 requestAnimationFrame(frame);
}
requestAnimationFrame(frame);
})();
