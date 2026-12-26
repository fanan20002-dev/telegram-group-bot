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
try{sound=localStorage.bankSound!=='off';}catch{}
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
    running=false;stopSounds();$('game').hidden=$('chat').hidden=$('meta').hidden=$('winner').hidden=$('players').hidden=true;
    for(const id of ['join','start','share','copy','stop','link'])$(id).hidden=true;
    $('gate').hidden=false;$('status').textContent='هذه المسابقة لم تعد متاحة.';
   }
   return;
  }
  applied=seq;
  const newPhase=state?.stamp!==data.stamp||state?.phase!==data.phase;
  state=data;
  const travel=Math.min(500,(performance.now()-began)/2);
  deadline=performance.now()+Math.max(0,data.left*1000-travel);
  applauseAt=data.applauseIn===null?0:performance.now()+data.applauseIn*1000-travel;
  $('notice').textContent='';
  render();
  if(data.stoppedByHost){
   running=false;stopSounds();
   setTimeout(()=>tg?.close(),1250);
   return;
  }
  if(newPhase){lastTick=null;soundPhase();}
 }catch{if(running)$('notice').textContent='انقطع الاتصال. جارٍ إعادة المحاولة…';}
 finally{
  pending--;
  if(!polling)actionPending=false;
  if(running&&!pending)poll=setTimeout(request,document.hidden?4200:normalDelay);
 }
}
function decode(base){
 return ctx.decodeAudioData(Uint8Array.from(atob(base),c=>c.charCodeAt(0)).buffer);
}
function track(key){
 if(!clips.has(key)){
  const job=fetch(tracks[key],{credentials:'omit'}).then(r=>{
   if(!r.ok)throw Error('audio');return r.arrayBuffer();
  }).then(b=>ctx.decodeAudioData(b)).catch(()=>{clips.delete(key);return null;});
  clips.set(key,job);
 }
 return clips.get(key);
}
function unlock(){
 if(!sound)return;
 try{
  ctx??=new (window.AudioContext||window.webkitAudioContext)();
  ctx.resume().then(()=>{
   if(ctx.state==='running'&&state)soundPhase();
  }).catch(()=>{});
  for(const k of Object.keys(tracks))track(k);
 }catch{}
}
function kill(node){try{node?.stop();}catch{}}
function stopSounds(){for(const node of [music,voice,effect])kill(node);music=voice=effect=null;}
function play(buffer, volume, when=0, offset=0, loop=false){
 if(!buffer||!ctx||ctx.state!=='running'||!sound||offset>=buffer.duration)return null;
 const node=ctx.createBufferSource(),gain=ctx.createGain();
 node.buffer=buffer;node.loop=loop;gain.gain.value=volume;
 node.connect(gain);gain.connect(ctx.destination);node.start(ctx.currentTime+when,offset);return node;
}
function phaseKey(s=state){return s?.stamp+':'+s?.phase;}
function tone(kind){
 if(!sound||ctx?.state!=='running')return;
 const notes={
  tick:[[950,.059,.097],[2230,.04,.071,0,true]],
  urgent:[[1110,.085,.145],[2680,.047,.115,0,true],[1570,.057,.077,.105]],
  end:[[650,.26,.095],[1053,.21,.041,.015]]
 };
 for(const [freq,decay,volume,delay=0,noise=false] of notes[kind]){
  const t=ctx.currentTime+delay,g=ctx.createGain();
  g.gain.setValueAtTime(.0001,t);
  g.gain.exponentialRampToValueAtTime(volume,t+.003);
  g.gain.exponentialRampToValueAtTime(.0001,t+decay);
  g.connect(ctx.destination);
  if(noise){
   const src=ctx.createBufferSource(),filter=ctx.createBiquadFilter();
   const b=ctx.createBuffer(1,Math.ceil(ctx.sampleRate*decay),ctx.sampleRate);
   const f=b.getChannelData(0);for(let i=0;i<f.length;i++)f[i]=Math.random()*2-1;
   filter.type='bandpass';filter.frequency.value=freq;
   src.buffer=b;src.connect(filter);filter.connect(g);src.start(t);
  }else{
   const osc=ctx.createOscillator();osc.frequency.setValueAtTime(freq,t);
   osc.frequency.exponentialRampToValueAtTime(freq*.93,t+decay);
   osc.connect(g);osc.start(t);osc.stop(t+decay);
  }
 }
}
async function soundPhase(){
 if(!state||!sound||ctx?.state!=='running')return;
 const key=phaseKey(), s=state;
 if(key===lastSoundKey)return;
 lastSoundKey=key;stopSounds();
 const fits=()=>running&&sound&&key===phaseKey()&&key===lastSoundKey;
 try{
  if(s.joined&&(s.phase==='tie_intro'||s.phase==='reading'&&s.canAnswer!==false)){
   const start=performance.now(), r=await api('bank_prompt');
   const data=await r.json(), received=performance.now();
   if(!r.ok||!fits()||!data.audio)return;
   const clip=await decode(data.audio);
   if(!fits())return;
   const ahead=data.startsIn-(performance.now()-received)/1000-Math.min(.65,(received-start)/2000);
   voice=play(clip,.92,Math.max(0,ahead),Math.max(0,-ahead));
  }else if(s.phase==='open'&&s.joined&&s.canAnswer!==false){
   const clip=await track('music');
   if(fits())music=play(clip,.42,0,0,true);
  }else if(s.joined&&s.winner&&['result','finished'].includes(s.phase)){
   const query=api('bank_announcement').then(r=>r.ok?r.json():null).catch(()=>null);
   const clip=await track(s.phase==='finished'?'final':'correct');
   if(!fits())return;
   const ahead=(applauseAt-performance.now())/1000;
   effect=play(clip,.9,Math.max(0,ahead),Math.max(0,-ahead));
   const endsAt=ctx.currentTime+Math.max(0,(clip?.duration||0)+ahead);
   const data=await query;
   if(!fits()||!data)return;
   if(data.audio){
    const buffer=await decode(data.audio);
    if(fits())voice=play(buffer,.98,Math.max(0,endsAt-ctx.currentTime));
   }
  }
 }catch{}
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
 const end=['finished','cancelled'].includes(s.phase);
 const waiting=s.phase==='lobby';
 const inGame=['loading','tie_preparing','tie_intro','reading','open','result'].includes(s.phase);
 const isTie=!!s.finalists?.length;
 const audience=isTie&&!s.canAnswer;
 $('meta').hidden=false;
 $('round').textContent=isTie?'السؤال الفاصل':'السؤال '+fmt.format(s.round)+' / '+fmt.format(s.total);
 $('leftQuestions').hidden=isTie;
 $('leftQuestions').textContent='المتبقي: '+fmt.format(Math.max(0,s.total-s.round));
 $('count').textContent='👥 '+fmt.format(s.count)+' متسابق';
 $('points').textContent='رصيدك: '+fmt.format(s.points)+' إجابة صحيحة';
 $('gate').hidden=inGame || (s.phase==='finished'&&!!s.winner);
 $('status').textContent=s.notice||(waiting?(s.joined?'أرسل رابط المسابقة وانتظر المتسابقين.':'انضم قبل أن يبدأ المنظّم المسابقة.'):
  s.phase==='finished'?'انتهت المسابقة بدون إجابات صحيحة.':'انتهت المسابقة.');
 $('join').hidden=!waiting||s.joined;$('start').hidden=!waiting||!s.host;
 $('share').hidden=$('copy').hidden=!s.share;
 if(!s.share)$('link').hidden=true;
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
  b.disabled=s.phase!=='open'||s.canAnswer===false||s.attempted;
  b.classList.toggle('correct',s.phase==='result'&&i===s.correct);
 });
 $('result').textContent=s.phase==='result'?(s.winner?'👏 '+s.winner+' · أول إجابة صحيحة':isTie?'لا إجابة صحيحة في هذا السؤال الفاصل.':'لم تُسجّل إجابة صحيحة.'):'';
 $('winner').hidden=s.phase!=='finished'||!s.winner;
 $('winnerName').textContent=s.winner||'';
 $('winnerScore').textContent=s.winner?fmt.format(s.winnerScore)+' إجابة صحيحة':'';
 if(!$('winner').hidden&&s.stamp!==avatarKey){
  avatarKey=s.stamp;
  api('bank_photo').then(r=>r.ok?r.json():null).then(d=>{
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
   const row=document.createElement('li'), name=document.createElement('span'), score=document.createElement('small');
   name.textContent=p.name+(p.host?' · مدير اللعبة':'')+(p.left?' · غادر':'');
   score.textContent=fmt.format(p.score)+' صحيحة';row.append(name,score);people.append(row);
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
 sound=!sound;
 try{localStorage.bankSound=sound?'on':'off';}catch{}
 lastSoundKey='';soundLabel();
 if(sound)unlock();else stopSounds();
};
function soundLabel(){
 $('sound').textContent=sound?'🔊 الصوت':'🔇 الصوت';
 $('sound').setAttribute('aria-pressed',String(sound));
}
soundLabel();
$('join').onclick=()=>{unlock();request('join');};
$('start').onclick=()=>{unlock();request('bank_start');};
$('stop').onclick=()=>{if(window.confirm('إيقاف المسابقة لكل المتسابقين؟'))request('bank_stop');};
$('share').onclick=()=>{
 if(state?.share)tg.openTelegramLink('https://t.me/share/url?url='+encodeURIComponent(state.share)+'&text='+encodeURIComponent('🎙️ انضم إلى مسابقة بنك الأسئلة'));
};
$('copy').onclick=async()=>{
 try{await navigator.clipboard.writeText(state.share);$('notice').textContent='نُسخ رابط المسابقة.';}
 catch{$('link').hidden=false;$('link').select();}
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
window.addEventListener('pagehide',leaving);
$('exit').onclick=()=>{leaving();tg?.close();};
setInterval(tick,200);
if(room&&tg?.initData)request();else{
 running=false;$('status').textContent='افتح بنك الأسئلة من قائمة الألعاب في البوت أو من رابط المسابقة في تيليجرام.';
}
