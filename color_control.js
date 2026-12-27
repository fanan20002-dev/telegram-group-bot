'use strict';
let navigationAction=null;
const $=id=>document.getElementById(id);
const tg=window.Telegram?.WebApp;
const pageId=window.crypto?.randomUUID?.()??(Date.now().toString(36)+Math.random().toString(36).slice(2)+Math.random().toString(36).slice(2));
const room=new URLSearchParams(location.search).get('room');
const format=new Intl.NumberFormat('ar-SA');
const num=n=>format.format(n);
const palette=['محايد','أزرق','وردي','أصفر'];
const borders=Array.from({length:64},(_,i)=>[-8,8,-1,1].map(d=>i+d).filter(j=>j>=0&&j<64&&(Math.floor(j/8)===Math.floor(i/8)||Math.abs(j-i)===8)));
const queue=[];
let state=null, busy=false, active=true, deadline=0, timer, noticeTimer, lastTick, chatKey='';
let sound=true, audio;
try{sound=localStorage.arenaAudio!=='off';tg?.ready();tg?.expand();}catch{}
function unlock(){
 if(!sound)return;
 try{audio??=new (window.AudioContext||window.webkitAudioContext)();if(audio.state!=='running')audio.resume().catch(()=>{});}catch{}
}
function labelSound(){$('audio').textContent=sound?'🔊 المؤثرات':'🔇 المؤثرات';$('audio').setAttribute('aria-pressed',String(sound));}
labelSound();
$('audio').onclick=()=>{sound=!sound;try{localStorage.arenaAudio=sound?'on':'off';}catch{}if(sound)unlock();else audio?.suspend().catch(()=>{});labelSound();};
function effect(kind){
 if(!sound||!audio||audio.state!=='running'||document.hidden)return;
 const tones={tap:[[480,.09,0]],claim:[[640,.09,0]],chat:[[900,.10,0]],tick:[[1420,.06,0]],
  near:[[540,.14,0],[700,.15,.16]],win:[[740,.17,0],[980,.19,.17],[1340,.24,.35]],end:[[430,.22,0],[330,.22,.25]],tie:[[520,.14,0],[620,.18,.14]]}[kind]||[];
 for(const [f,len,offset] of tones){
  const t=audio.currentTime+offset,o=audio.createOscillator(),g=audio.createGain();
  o.frequency.value=f;g.gain.setValueAtTime(.0001,t);g.gain.exponentialRampToValueAtTime(kind==='tick'?.065:.125,t+.006);g.gain.exponentialRampToValueAtTime(.0001,t+len);
  o.connect(g);g.connect(audio.destination);o.onended=()=>{o.disconnect();g.disconnect();};o.start(t);o.stop(t+len);
 }
}
function notice(msg){clearTimeout(noticeTimer);$('notice').textContent=msg;if(msg)noticeTimer=setTimeout(()=>{$('notice').textContent='';},4200);}
function card(text,tag='span'){const el=document.createElement(tag);el.textContent=text;return el;}
const cells=Array.from({length:64},(_,i)=>{
 const button=card('','button');button.type='button';
 button.onclick=()=>{if(!button.disabled){unlock();request('claim',{cell:i});}};
 $('grid').append(button);return button;
});
for(const action of ['join','start','leave','share'])$(action).onclick=()=>{unlock();effect('tap');request(action);};
$('retry').onclick=()=>{active=true;request();};
$('send').onclick=()=>{
 unlock();const text=$('message').value.trim();if(text)request('chat',{text});
};
$('message').onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing)$('send').click();};
function clock(){
 if(!state||document.hidden)return;
 const sec=state.phase==='finished'?0:Math.max(0,Math.ceil((deadline-performance.now())/1000));
 $('time').textContent=num(sec)+' ث';
 $('time').classList.toggle('urgent',state.phase==='playing'&&sec<=7);
 if(state.phase==='playing'&&sec>0&&sec<=5&&sec!==lastTick)effect('tick');
 if(state.phase==='playing'&&sec===0&&lastTick!==0)for(const b of cells)b.disabled=true;
 lastTick=sec;
}
setInterval(clock,140);
function render(s,action){
 window.GameLeaderboard?.show(s,s.room||room);
 const usageBadge=$('gamePlayerCount'),usageCount=s.playerCount;
 if(usageBadge&&Number.isInteger(usageCount)&&usageCount>=0){
   usageBadge.hidden=false;
   usageBadge.textContent='عدد اللاعبين: '+usageCount.toLocaleString('ar-SA');
 }
 const prev=state;
 state=s;deadline=performance.now()+s.left*1000;window.ArcadeInvite?.show(s.invite);
 $('stage').hidden=false;
 const play=s.phase==='playing', lobby=s.phase==='lobby', finish=s.phase==='finished';
 if(prev?.phase!==s.phase)lastTick=undefined;
 if(action==='claim'&&s.seq!==prev?.seq)effect('claim');
 if(s.near&&s.near!==prev?.near&&play){
  const leader=s.players.find(p=>p.color===s.near);
  if(leader){effect('near');notice('⚡ '+leader.name+' يقترب من الفوز!');}
 }
 let title=lobby?'انتظار اللاعبين · '+num(s.players.length)+' / '+num(s.size):'لوّن المربعات المجاورة للونك';
 if(finish){
  const names=s.players.filter(p=>s.winners.includes(p.color)).map(p=>p.name);
  title=names.length===1?'🏆 الفائز: '+names[0]:names.length>1?'🤝 تعادل: '+names.join('، '):s.result||'انتهت الجولة';
  if(prev?.phase==='playing')effect(s.winners.length===1?(s.winners.includes(s.mine)?'win':'end'):s.winners.length?'tie':'end');
 }
 $('phase').textContent=title;
 $('join').hidden=!lobby||!!s.mine;
 $('start').hidden=!lobby||!s.host;
 $('start').disabled=s.players.length!==s.size;
 $('leave').hidden=!lobby||!s.mine;
 $('share').hidden=!s.canShare;
 $('leave').textContent=s.host?'إلغاء الدعوة':'مغادرة الدعوة';
 $('close').hidden=!finish;
 $('grid').hidden=!s.board||lobby||(finish&&!s.board.some(Boolean));
 $('players').replaceChildren(...s.players.map(p=>{
  const el=card((p.color===s.mine?'أنت · ':'')+p.name+(p.left?' (غادر)':'')+' · '+num(p.score));
  el.className='score c'+p.color+(play&&p.color===s.near?' near':'');return el;
 }));
 if(s.board&&!lobby)for(let i=0;i<64;i++){
  const button=cells[i], owner=s.board[i], fixed=s.bases.includes(i);
  const usable=play&&s.left>0&&s.mine&&!fixed&&owner!==s.mine&&borders[i].some(j=>s.board[j]===s.mine);
  button.className='c'+owner+(usable?' available':'');
  button.textContent=fixed?'◆':owner?['','●','▲','■'][owner]:'';
  button.disabled=!usable;
  button.setAttribute('aria-label','المربع '+num(i+1)+' · '+palette[owner]+(fixed?' · بداية محمية':''));
 }
 const chat=s.chat||[];
 $('chat').hidden=!s.mine||!s.chat;
 const identity=JSON.stringify(chat);
 if(identity!==chatKey){
  chatKey=identity;
  const log=$('messages');
  log.replaceChildren(...chat.map(m=>{
   const line=card('','div');if(m.mine)line.className='mine';
   const label=card(m.mine?'أنت':m.name);label.className='speaker';line.append(label,card(m.text));return line;
  }));
  log.scrollTop=log.scrollHeight;
 }
 Voice.render(s.voice);
 clock();
 if(finish)active=false;
}
function postArena(action,extra={},keepalive=false){
 return fetch('/api/arena',{method:'POST',cache:'no-store',credentials:'omit',keepalive,
  headers:{'Content-Type':'application/json','X-Telegram-Init-Data':tg.initData},
  body:JSON.stringify({room,action,page:pageId,device:Voice.device,...extra}),
  signal:AbortSignal.timeout?.(6500)});
}
async function request(action='state',extra={}){
 if(!active||!tg?.initData||!room||document.hidden)return;
 if(busy){
  if(action!=='state'&&action!=='claim'&&!queue.some(p=>p[0]===action))queue.push([action,extra]);
  return;
 }
 busy=true;clearTimeout(timer);navigationAction=action;let ok=false;
 try{
  const response=await postArena(action,extra),body=await response.json();
  if(!response.ok){
   if([401,410].includes(response.status)||action==='state'&&response.status===403){
    active=false;Voice.leave();window.ArcadeInvite?.show(null);window.GameLeaderboard?.show(null);$('stage').hidden=true;$('chat').hidden=true;$('messages').replaceChildren();
   }
   notice(body.error||'تعذّر تحديث الجولة.');
   return;
  }
  ok=true;$('retry').hidden=true;
  if(!state)notice('');
  if(action==='chat'&&$('message').value.trim()===extra.text)$('message').value='';
  if(!document.hidden){render(body,action);if(body.shared)notice('أُعيدت مشاركة الدعوة في القروب.');}
  else if(body.voice?.outgoing||body.voice?.phase==='talk')postArena('voice_end',{callId:body.voice.id},true).catch(()=>{});
 }catch{
  notice('الاتصال متقطّع. جرّب مرة ثانية.');$('retry').hidden=false;
 }finally{
  Voice.settled(action,ok);busy=false;navigationAction=null;
  const next=queue.shift();
  if(active&&!document.hidden)next?request(...next):timer=setTimeout(()=>request(),state?.phase==='playing'?720:1100);
 }
}
function leavePage(){
 clearTimeout(timer);Voice.leave();$('chat').hidden=true;$('messages').replaceChildren();chatKey='';
 lastTick=undefined;audio?.suspend().catch(()=>{});
 for(let i=queue.length-1;i>=0;i--)if(queue[i][0].startsWith('voice_'))queue.splice(i,1);
}
document.addEventListener('visibilitychange',()=>{if(document.hidden)leavePage();else{unlock();request();}});
window.addEventListener('pagehide',event=>{
 if(!event.persisted&&room&&tg?.initData&&state?.mine&&state.phase==='playing')
  postArena('close_page',{closeMatch:room},true).catch(()=>{});
 leavePage();
});
try{tg?.onEvent?.('deactivated',leavePage);tg?.onEvent?.('activated',()=>{if(!document.hidden)request();});}catch{}
if(tg?.initData&&room)request();else notice('افتح الدعوة من القروب ثم من زر البوت داخل تيليجرام.');

window.AppsNavigation?.beforeLeave(async()=>{
 if(!active||!tg?.initData||!room)return true;
 if((busy&&(!state||navigationAction!=='state'))||queue.some(([action])=>!action.startsWith('voice_'))){
  notice('لحظة، انتظر اكتمال الطلب قبل الرجوع.');return false;
 }
 if(!state?.mine||state.phase==='finished')return true;
 const lobby=state.phase==='lobby';
 if(!await window.AppsNavigation.confirm(lobby?'الرجوع يخرجك من انتظار الجولة. تريد المتابعة؟':'الرجوع الآن يُعد مغادرة لهذه الجولة. تريد المتابعة؟'))return false;
 if(!lobby)return true;
 try{
  const response=await postArena('leave',{},true);
  if(response.ok||response.status===410)return true;
  const body=await response.json();
  notice(body.error||'تعذّرت مغادرة الدعوة. حاول مرة ثانية.');
 }catch{notice('الاتصال متقطّع. تعذّرت مغادرة الدعوة.');}
 return false;
});
