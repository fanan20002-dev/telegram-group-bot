'use strict';
const $=id=>document.getElementById(id);
const tg=window.Telegram?.WebApp;
const room=new URLSearchParams(location.search).get('room');
const page=window.crypto.randomUUID?.()||Array.from(window.crypto.getRandomValues(new Uint8Array(16)),v=>v.toString(16).padStart(2,'0')).join('');
const fmt=new Intl.NumberFormat('ar-SA');
const normalDelay=1200;
let state, rosterVersion=-1, deadline=0, applauseAt=0, sequence=0, applied=0, pending=0, actionPending=false, running=true, poll;
let sound=true, ctx, music, voice, effect, lastTick, lastSoundKey='', avatarKey='';
const clips=new Map();
const tracks={music:'/arena/quiz-score-v2.mp3',correct:'/arena/applause-correct-v1.mp3',final:'/arena/applause-win-v1.mp3'};
tg?.ready();tg?.expand();
function api(action,extra={},keepalive=false){
 return fetch('/api/arena',{method:'POST',cache:'no-store',credentials:'omit',keepalive,
  headers:{'Content-Type':'application/json','X-Telegram-Init-Data':tg.initData},
  body:JSON.stringify({room,page,action,stamp:state?.stamp,roster:rosterVersion,...extra}),
  signal:keepalive?undefined:window.AbortSignal?.timeout?.(action==='bank_photo'?10000:8500)});
}
async function request(action='state',extra={}){
 const polling=action==='state';
 if(!running||(polling?pending:actionPending))return;
 pending++;
 if(!polling)actionPending=true;
 clearTimeout(poll);
 const seq=++sequence, began=performance.now();
 try{
  const resp=await api(action,extra), data=await resp.json();
  if(!running||seq<applied||(polling&&actionPending))return;
  if(!resp.ok){
   $('notice').textContent=data.error||'تعذّر الاتصال بالمسابقة.';
   if([401,410].includes(resp.status)||(resp.status===403&&action==='state')){
    running=false;stopSounds();window.ArcadeInvite?.show(null);window.GameLeaderboard?.show(null);document.documentElement?.classList.remove('playing');$('game').hidden=$('chat').hidden=$('meta').hidden=$('winner').hidden=$('players').hidden=true;
    for(const id of ['join','start','startComputer','share','copy','stop','link'])$(id).hidden=true;
    $('gate').hidden=false;$('status').textContent='هذه المسابقة لم تعد متاحة.';
   }
   return;
  }
  applied=seq;
  const newPhase=state?.stamp!==data.stamp||state?.phase!==data.phase||state?.joined!==data.joined;
  const expired=state?.phase==='open'&&data.phase==='result'&&!data.winner&&lastTick!==0;
  state=data;
  const travel=Math.min(500,(performance.now()-began)/2);
  deadline=performance.now()+Math.max(0,data.left*1000-travel);
  applauseAt=data.applauseIn===null?0:performance.now()+data.applauseIn*1000-travel;
  $('notice').textContent='';
  render();
  if(data.stoppedByHost){
   running=false;stopSounds();
   $('exit').hidden=false;
   return;
  }
  if(newPhase){lastTick=null;lastSoundKey='';soundPhase();if(expired)tone('end');}
 }catch{if(running)$('notice').textContent='انقطع الاتصال. جارٍ إعادة المحاولة…';}
 finally{
  pending--;
  if(!polling)actionPending=false;
  if(running&&!pending){
   const edge=['reading','tie_intro','open','result'].includes(state?.phase)&&deadline>performance.now();
   const next=edge?Math.min(normalDelay,Math.max(160,deadline-performance.now()+45)):normalDelay;
   poll=setTimeout(request,document.hidden?4200:next);
  }
 }
}
function from64(base){return Uint8Array.from(atob(base),c=>c.charCodeAt(0));}
function decode(bytes){
 return new Promise((resolve,reject)=>{
  try{ctx.decodeAudioData(bytes.slice(0),resolve,reject)?.then?.(resolve,reject);}
  catch(error){reject(error);}
 });
}
function track(key){
 if(!clips.has(key)){
  const job=fetch(tracks[key],{credentials:'omit'}).then(r=>{
   if(!r.ok)throw Error('audio');return r.arrayBuffer();
  }).catch(error=>{clips.delete(key);throw error;});
  clips.set(key,job);job.catch(()=>{});
 }
 return clips.get(key);
}
const notes={
 tick:[[950,.059,.097],[2230,.04,.071]],
 urgent:[[1110,.085,.145],[2680,.047,.115],[1570,.057,.077,.105]],
 end:[[650,.26,.095],[1053,.21,.041,.015]],
 test:[[920,.16,.28],[1380,.14,.16,.06]],
 silent:[]
};
const cueUrls={};
function cue(kind){
 if(cueUrls[kind])return cueUrls[kind];
 const rate=12000,n=kind==='silent'?1440:3900, samples=new ArrayBuffer(44+n*2), v=new DataView(samples);
 const word=(offset,s)=>Array.from(s).forEach((c,j)=>v.setUint8(offset+j,c.charCodeAt(0)));
 word(0,'RIFF');v.setUint32(4,36+n*2,true);word(8,'WAVE');word(12,'fmt ');
 v.setUint32(16,16,true);v.setUint16(20,1,true);v.setUint16(22,1,true);v.setUint32(24,rate,true);
 v.setUint32(28,rate*2,true);v.setUint16(32,2,true);v.setUint16(34,16,true);word(36,'data');v.setUint32(40,n*2,true);
 for(let i=0;i<n;i++){
  const val=notes[kind].reduce((acc,[freq,dur,vol,delay=0])=>{
   const t=i/rate-delay;
   return t<0||t>dur?acc:acc+Math.sin(2*Math.PI*freq*t)*vol*Math.min(1,t*240)*(1-t/dur)**2;
  },0);
  v.setInt16(44+i*2,Math.round(val*32767),true);
 }
 cueUrls[kind]='data:audio/wav;base64,'+btoa(String.fromCharCode(...new Uint8Array(samples)));
 return cueUrls[kind];
}
function media(){
 const el=new Audio();
 el.preload='auto';el.playsInline=true;el.setAttribute('playsinline','');
 return el;
}
let mainMedia,clockMedia,mediaUrl,mediaTimer,spokenTimer;
let audioArmed=false,audioUnlocked=false,audioBlocked=false,attemptId=0;
const forceMedia=tg?.platform==='ios'||/iPhone|iPad|iPod/.test(navigator.userAgent)
 ||navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1;
function nativePrime(el,test){
 el.pause();el.loop=false;el.muted=false;el.src=cue(test?'test':'silent');
 // Must stay in the trusted click, not a timer, promise, or Telegram network callback.
 return Promise.resolve(el.play());
}
function useMedia(){return forceMedia||ctx?.state!=='running';}
function unlock(test=false){
 if(!sound)return;
 if(audioArmed&&!audioBlocked&&!test)return;
 const thisAttempt=++attemptId;
 audioArmed=true;audioUnlocked=false;audioBlocked=false;soundLabel();
 for(const key of Object.keys(tracks))track(key);
 try{if(navigator.audioSession)navigator.audioSession.type='playback';}catch{}
 let contextReady=Promise.resolve(false), nativeReady=Promise.resolve(false);
 try{
  const Engine=window.AudioContext||window.webkitAudioContext;
  if(Engine){
   ctx??=new Engine();
   contextReady=Promise.resolve(ctx.resume()).then(()=>ctx.state==='running',()=>false);
   // Some WebKit versions require a source kicked off in the same gesture.
   const primer=ctx.createBufferSource();
   primer.buffer=ctx.createBuffer(1,1,ctx.sampleRate);primer.connect(ctx.destination);primer.start(0);
  }
 }catch{}
 try{
  mainMedia??=media();clockMedia??=media();
  nativeReady=nativePrime(mainMedia,test&&(!state||state.phase==='lobby')).then(()=>true,()=>false);
  nativePrime(clockMedia,false).catch(()=>{});
 }catch{}
 let decided=false;
 const ready=(ok)=>{
  if(!ok||decided||!sound||thisAttempt!==attemptId)return;
  decided=true;audioUnlocked=true;audioBlocked=false;soundLabel();
  if(!forceMedia&&ctx?.state==='running'&&test&&(!state||state.phase==='lobby')&&!mainMedia)tone('test');
  lastSoundKey='';
  if(state&&state.phase!=='lobby')soundPhase();
 };
 nativeReady.then(ready);contextReady.then(ready);
 // A pending resume isn't an error, but offer another explicit gesture if neither method starts.
 const primed=Promise.all([contextReady,nativeReady]).then(([web,native])=>web||native);
 Promise.race([primed,new Promise(resolve=>setTimeout(()=>resolve(false),1050))]).then(ok=>{
  if(!ok&&!decided&&sound&&thisAttempt===attemptId){audioBlocked=true;soundLabel();}
 });
}
function kill(node){try{node?.stop();}catch{}}
function stopSounds(){
 for(const node of [music,voice,effect])kill(node);music=voice=effect=null;
 clearTimeout(mediaTimer);clearTimeout(spokenTimer);
 if(mainMedia){mainMedia.pause();mainMedia.onloadedmetadata=null;mainMedia.onerror=null;}
 if(clockMedia)clockMedia.pause();
 if(mediaUrl){URL.revokeObjectURL(mediaUrl);mediaUrl=null;}
}
function play(buffer, volume, when=0, offset=0, loop=false){
 if(!buffer||!ctx||ctx.state!=='running'||!sound||(!loop&&offset>=buffer.duration))return null;
 if(loop)offset%=buffer.duration;
 const node=ctx.createBufferSource(),gain=ctx.createGain();
 node.buffer=buffer;node.loop=loop;gain.gain.value=volume;
 node.connect(gain);gain.connect(ctx.destination);node.start(ctx.currentTime+when,offset);return node;
}
function nativePlay(source,at,volume,loop,fits,failed,offset=true){
 const el=mainMedia;if(!el){failed();return;}
 clearTimeout(mediaTimer);el.pause();el.onloadedmetadata=null;el.onerror=null;
 if(mediaUrl){URL.revokeObjectURL(mediaUrl);mediaUrl=null;}
 if(typeof source!=='string'){
  const view=new Uint8Array(source), wav=view[0]===82&&view[1]===73&&view[2]===70&&view[3]===70;
  source=mediaUrl=URL.createObjectURL(new Blob([source],{type:wav?'audio/wav':'audio/mpeg'}));
 }
 el.loop=loop;el.muted=false;
 try{el.volume=volume;}catch{}
 let errorSent=false;
 const fail=()=>{if(fits()&&!errorSent){errorSent=true;failed();}};
 const seek=()=>{
  if(!fits()||!offset)return;
  try{
   const time=Math.max(0,(performance.now()-at)/1000);
   if(time>.08&&Number.isFinite(el.duration)&&el.duration>0&&(loop||time<el.duration-.12))el.currentTime=loop?time%el.duration:time;
  }catch{}
 };
 el.onloadedmetadata=seek;el.onerror=fail;el.src=source;
 const go=()=>{
  if(!fits())return;
  seek();
  if(offset&&!loop&&Number.isFinite(el.duration)&&(performance.now()-at)/1000>=el.duration)return;
  try{Promise.resolve(el.play()).catch(fail);}catch{fail();}
 };
 const delay=at-performance.now();
 if(delay>15)mediaTimer=setTimeout(go,delay);else go();
}
function phaseKey(s=state){return s?.stamp+':'+s?.phase;}
function tone(kind){
 if(!sound||!audioUnlocked||audioBlocked)return;
 if(ctx?.state!=='running'&&clockMedia){
  const el=clockMedia;el.pause();el.loop=false;el.src=cue(kind);
  Promise.resolve(el.play()).catch(()=>{});return;
 }
 if(ctx?.state!=='running')return;
 for(const [freq,decay,volume,delay=0] of notes[kind]){
  const t=ctx.currentTime+delay,g=ctx.createGain(),osc=ctx.createOscillator();
  g.gain.setValueAtTime(.0001,t);g.gain.exponentialRampToValueAtTime(volume,t+.003);
  g.gain.exponentialRampToValueAtTime(.0001,t+decay);g.connect(ctx.destination);
  osc.frequency.setValueAtTime(freq,t);osc.frequency.exponentialRampToValueAtTime(freq*.93,t+decay);
  osc.connect(g);osc.start(t);osc.stop(t+decay);
 }
}
function noSound(fits){
 if(fits()){audioBlocked=true;lastSoundKey='';soundLabel();}
}
async function phaseClip({bytes,url,at=performance.now(),volume=.92,loop=false,offset=true,slot='voice'},fits){
 const asWeb=async()=>{
  if(ctx?.state!=='running')return false;
  try{
   const raw=bytes||await track(Object.keys(tracks).find(k=>tracks[k]===url));
   const buffer=await decode(raw);
   if(!fits())return true;
   const skew=(at-performance.now())/1000;
   const source=play(buffer,volume,Math.max(0,skew),offset?Math.max(0,-skew):0,loop);
   if(slot==='music')music=source;else if(slot==='effect')effect=source;else voice=source;
   return !!source||(offset&&-skew>=buffer.duration);
  }catch{return false;}
 };
 if(!useMedia()&&await asWeb())return;
 if(!fits())return;
 if(mainMedia)nativePlay(bytes||url,at,volume,loop,fits,()=>{asWeb().then(ok=>{if(!ok)noSound(fits);});},offset);
 else if(!await asWeb())noSound(fits);
}
async function soundPhase(){
 if(!state||!sound||!audioUnlocked||audioBlocked||document.hidden||state.phase==='lobby')return;
 const key=phaseKey(), s=state;
 if(key===lastSoundKey)return;
 lastSoundKey=key;stopSounds();
 const fits=()=>running&&sound&&!document.hidden&&key===phaseKey()&&key===lastSoundKey;
 try{
  if(s.joined&&(s.phase==='tie_intro'||s.phase==='reading'&&s.canAnswer!==false)){
   const start=performance.now(), r=await api('bank_prompt');
   const data=await r.json(), received=performance.now();
   if(!r.ok||!fits()||!data.audio)return;
   const at=received+data.startsIn*1000-Math.min(650,(received-start)/2);
   await phaseClip({bytes:from64(data.audio).buffer,at},fits);
  }else if(s.phase==='open'&&s.joined){
   const reservedStart=Math.min(performance.now(),deadline-30000);
   await phaseClip({url:tracks.music,at:reservedStart,volume:.42,loop:true,slot:'music'},fits);
  }else if(s.joined&&s.winner&&['result','finished'].includes(s.phase)){
   const q=api('bank_announcement').then(r=>r.ok?r.json():null).catch(()=>null);
   const at=applauseAt||performance.now();
   await phaseClip({url:s.phase==='finished'?tracks.final:tracks.correct,at,volume:.88,slot:'effect'},fits);
   const data=await q;
   if(!fits()||!data)return;
   const speakAt=at+5050;
   if(data.audio){
    // Native playback reuses one media element; do not replace applause before it ends.
    clearTimeout(spokenTimer);
    spokenTimer=setTimeout(()=>{if(fits())phaseClip({bytes:from64(data.audio).buffer,at:performance.now(),volume:.98,offset:false},fits);},Math.max(0,speakAt-performance.now()));
   }
  }
 }catch{noSound(fits);}
}
function tick(){
 const s=state;
 if(!s||s.phase!=='open')return;
 const left=Math.ceil(Math.max(0,deadline-performance.now())/1000);
 $('clock').textContent=fmt.format(left)+' ث';
 $('clock').classList.toggle('urgent',left<=10);
 if(lastTick!==null&&left<lastTick&&!document.hidden)tone(left===0?'end':left<=10?'urgent':'tick');
 if(left===0)for(const btn of $('answers').children)btn.disabled=true;
 lastTick=left;
}
let buttonsKey='', lastChat='', lastLeaders='';
function render(){
 const s=state;
 window.GameLeaderboard?.show(s,s.room||room);
 const end=['finished','cancelled'].includes(s.phase);
 const waiting=s.phase==='lobby';
 const inGame=['loading','tie_preparing','tie_intro','reading','open','result'].includes(s.phase);
 document.documentElement?.classList.toggle('playing',inGame||s.phase==='finished');
 const isTie=!!s.finalists?.length;
 const audience=isTie&&!s.canAnswer;
 $('meta').hidden=false;
 $('round').textContent=isTie?'السؤال الفاصل':'السؤال '+fmt.format(s.round)+' / '+fmt.format(s.total);
 $('leftQuestions').hidden=isTie;
 $('leftQuestions').textContent='المتبقي: '+fmt.format(Math.max(0,s.total-s.round));
 $('count').textContent='👥 '+fmt.format(s.count)+' متسابق';
 $('points').textContent='رصيدك: '+fmt.format(s.points)+' إجابة صحيحة';
 const matchInvite=window.ArcadeInvite?.show(!end&&!s.privateSolo?s.invite:null);
 $('gate').hidden=inGame&&s.joined&&!s.share&&!matchInvite || (s.phase==='finished'&&!!s.winner);
 $('status').textContent=s.notice||(waiting?(s.host?'ادعُ اللاعبين أو ابدأ فورًا ضد الكمبيوتر.':s.joined?'انتظر بدء المسابقة.':'انضم إلى المسابقة.'):
  inGame?(s.joined?'رابط الدعوة متاح لأعضاء القروب أثناء المسابقة.':'المسابقة جارية. انضم، وتبدأ مشاركتك من السؤال التالي.'):
  s.phase==='finished'?'انتهت المسابقة بدون إجابات صحيحة.':'انتهت المسابقة.');
 $('join').hidden=!s.canJoin;$('startComputer').hidden=!waiting||!s.host;$('start').hidden=!!s.privateSolo||$('startComputer').hidden;
 $('share').hidden=$('copy').hidden=!s.share||matchInvite;
 if(!s.share||matchInvite)$('link').hidden=true;
 const code=s.share;
 if(code)$('link').value=code;
 $('stop').hidden=end||!s.host;
 $('game').hidden=!inGame;
 $('phase').textContent={loading:'لحظة… نجهّز السؤال',tie_preparing:'النتيجة تعادل',tie_intro:'المذيعة تعلن اسمي المتعادلين',reading:'المذيعة تقرأ السؤال',open:s.attempted?'سُجّلت إجابتك':'أسرع إجابة صحيحة تفوز',result:'نتيجة السؤال'}[s.phase]||'';
 $('tieNames').hidden=!isTie;
 $('tieNames').textContent=isTie?s.finalists.join(' × '):'';
 $('clock').hidden=!['reading','open'].includes(s.phase);
 if(s.phase==='reading'){$('clock').textContent='٣٠ ث';$('clock').classList.remove('urgent');}
 $('question').textContent=s.prompt||(audience&&['reading','open'].includes(s.phase)?'السؤال والخيارات للمتسابقين المتعادلين فقط.':'');
 $('lateNotice').hidden=!s.waitingRound;
 $('lateNotice').textContent=s.waitingRound?(s.round>=s.total?'انضممت للمشاهدة؛ انتهت أسئلة التسجيل.':'انضممت! تبدأ إجاباتك من السؤال التالي.'):'';
 $('flag').hidden=!s.flag;$('flag').textContent=s.flag||'';
 const bkey=s.stamp+'|'+JSON.stringify(s.options);
 if(bkey!==buttonsKey){
  buttonsKey=bkey;
  $('answers').replaceChildren(...s.options.map((answer,index)=>{
   const b=document.createElement('button'); b.className='answer'; b.textContent=['أ','ب','ج','د'][index]+' · '+answer;
   b.onclick=()=>{if(state?.phase==='open'&&state.canAnswer!==false&&!state.attempted&&deadline>performance.now()){unlock();request('bank_answer',{choice:index});}};
   return b;
  }));
 }
 Array.from($('answers').children).forEach((b,i)=>{
  b.disabled=s.phase!=='open'||!s.canAnswer||s.attempted;
  b.classList.toggle('correct',s.phase==='result'&&i===s.correct);
 });
 $('result').textContent=s.phase==='result'?(s.winner?'👏 '+s.winner+' · أول إجابة صحيحة':isTie?'لا إجابة صحيحة في هذا السؤال الفاصل.':'لم تُسجّل إجابة صحيحة.'):'';
 $('winner').hidden=s.phase!=='finished'||!s.winner;
 $('winnerName').textContent=s.winner||'';
 $('winnerScore').textContent=s.winner?fmt.format(s.winnerScore)+' إجابة صحيحة':'';
 if(!$('winner').hidden&&s.stamp!==avatarKey){
  avatarKey=s.stamp;
  $('avatar').textContent=s.winnerComputer?'🖥️':'🏆';
  if(!s.winnerComputer)api('bank_photo').then(r=>r.ok?r.json():null).then(d=>{
   if(d?.photo?.startsWith('data:image/jpeg;base64,')&&state?.stamp===avatarKey){
    const photo=document.createElement('img');photo.src=d.photo;photo.alt='';
    $('avatar').replaceChildren(photo);
   }
  }).catch(()=>{});
 }
 $('ranking').hidden=!s.leaders.length;
 const leaders=JSON.stringify(s.leaders);
 if(lastLeaders!==leaders){
  lastLeaders=leaders;
  $('leaders').replaceChildren(...s.leaders.map(p=>{
   const row=document.createElement('li');row.textContent=p.name+' · '+fmt.format(p.points);return row;
  }));
 }
 $('chat').hidden=!s.chatLive;
 $('chatForm').hidden=!s.chatLive||!s.chatOpen;
 $('chatLock').hidden=!s.chatLive||s.chatOpen;
 $('chatToggle').hidden=!s.chatLive||!s.host;
 const toggleLabel=s.chatOpen?'قفل الدردشة':'فتح الدردشة';
 $('chatToggle').textContent=s.chatOpen?'🔒':'🔓';
 $('chatToggle').title=toggleLabel;
 $('chatToggle').setAttribute('aria-label',toggleLabel);
 $('players').hidden=false;
 if(s.people){
  rosterVersion=s.rosterVersion;
  const people=document.createDocumentFragment();
  for(const p of s.people){
   const row=document.createElement('li'), identity=document.createElement('span');
   const name=document.createElement('strong'), score=document.createElement('small');
   identity.className='player-identity';name.className='player-name';name.dir='auto';
   name.textContent=(p.computer?'🖥️ ':'')+p.name;identity.append(name);
   if(p.host||p.left){
    const role=document.createElement('span');role.className='player-role';
    role.textContent=[p.host?'مدير اللعبة':'',p.left?'غادر':''].filter(Boolean).join(' · ');identity.append(role);
   }
   score.className='player-score';score.textContent=fmt.format(p.score)+' صحيحة';row.append(identity,score);people.append(row);
  }
  $('people').replaceChildren(people);
 }
 const lines=JSON.stringify(s.chat);
 if(lastChat!==lines){
  lastChat=lines;
  const list=$('lines'), bottom=list.scrollHeight-list.scrollTop-list.clientHeight<45;
  list.replaceChildren(...s.chat.map(p=>{
   const row=document.createElement('li'), name=document.createElement('b');name.textContent=p.mine?'أنت:':p.name+':';
   row.append(name,document.createTextNode(p.text));return row;
  }));
  if(bottom)list.scrollTop=list.scrollHeight;
 }
 tick();
}
$('sound').onclick=()=>{
 if(sound&&audioUnlocked&&!audioBlocked){
  sound=false;audioUnlocked=false;audioArmed=false;attemptId++;lastSoundKey='';stopSounds();
 }else{
  sound=true;audioBlocked=false;audioArmed=false;unlock(true);
 }
 soundLabel();
};
function soundLabel(){
 const active=sound&&audioUnlocked&&!audioBlocked;
 $('sound').textContent=active?'🔊 الصوت شغّال':'🔇 تشغيل الصوت';
 $('sound').setAttribute('aria-pressed',String(active));
 $('soundHelp').hidden=!audioBlocked;
}
soundLabel();
$('join').onclick=()=>{unlock();request('join');};
$('start').onclick=()=>{unlock();request('bank_start');};
$('startComputer').onclick=()=>{unlock();request('bank_start_computer');};
$('stop').onclick=()=>{if(window.confirm('إيقاف المسابقة لكل المتسابقين؟'))request('bank_stop');};
$('share').onclick=()=>{
 if(state?.share)tg.openTelegramLink('https://t.me/share/url?url='+encodeURIComponent(state.share)+'&text='+encodeURIComponent('🎙️ انضم إلى مسابقة بنك الأسئلة'));
};
$('copy').onclick=async()=>{
 try{await navigator.clipboard.writeText(state.share);$('notice').textContent='نُسخ رابط المسابقة.';}
 catch{$('link').hidden=false;$('link').select();}
};
$('count').onclick=()=>{
 const players=$('players');if(!players.hidden){players.focus({preventScroll:true});players.scrollIntoView({block:'nearest'});}
};
$('chatToggle').onclick=()=>{if(state?.chatLive&&state.host)request('bank_chat_toggle',{open:!state.chatOpen});};
$('chatForm').onsubmit=e=>{
 e.preventDefault();
 const t=$('message').value.trim();
 if(!t||actionPending||!running)return;
 request('bank_chat',{text:t}).then(()=>{if(!$('notice').textContent&&$('message').value.trim()===t)$('message').value='';});
};
function leaving(){
 if(!running)return;
 running=false;stopSounds();
 if(state&&!['finished','cancelled'].includes(state.phase)&&state.joined)api('close_page',{closeMatch:state.match},true).catch(()=>{});
}
document.addEventListener('visibilitychange',()=>{
 if(document.hidden){lastSoundKey='';stopSounds();}
 else if(running&&audioArmed&&sound){
  try{ctx?.resume()?.catch?.(()=>{});}catch{}
  lastSoundKey='';soundPhase();
 }
});
window.addEventListener('pagehide',leaving);
$('exit').onclick=()=>{leaving();tg?.close();};
setInterval(tick,200);
if(room&&tg?.initData)request();else{
 running=false;$('status').textContent='افتح بنك الأسئلة من قائمة الألعاب في البوت أو من رابط المسابقة في تيليجرام.';
}

// After a host stops the game, keep the Mini App open for the results and back link.
window.AppsNavigation?.beforeLeave(()=>{
 if(!running||!room||!tg?.initData)return true;
 if(actionPending||!state&&pending){$('notice').textContent='لحظة، انتظر اكتمال الطلب قبل الرجوع.';return false}
 if(!state?.joined||['finished','cancelled'].includes(state.phase))return true;
 return window.AppsNavigation.confirm(state.host&&state.phase==='lobby'?'الرجوع يلغي هذه المسابقة قبل بدايتها. تريد المتابعة؟':'الرجوع الآن يخرجك من هذه المسابقة. تريد المتابعة؟');
});
