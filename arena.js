'use strict'
const $ = id => document.getElementById(id)
const tg = window.Telegram?.WebApp
const room = new URLSearchParams(location.search).get('room')
const esc = value => String(value??'').replace(/[&<>"']/g, c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const num = n => n.toLocaleString('ar-SA')
let sound=true, audio, lastTick, previous, deadline=0, pollTimer, viewKey='', chatKey='', busy=false, queued, running=true
try{tg?.ready();tg?.expand();tg?.setHeaderColor?.('#092b32');tg?.setBackgroundColor?.('#092b32')}catch{}
try{sound=localStorage.arenaAudio!=='off'}catch{}
function labelSound(){
 $('audio').textContent=sound?'🔊 الصوت':'🔇 مكتوم'
 $('audio').setAttribute('aria-pressed',String(sound))
}
labelSound()
// Synthesize short acoustic effects locally: impacts, a clock escapement,
// metallic resonance and a crowd of asynchronous handclaps. No sound assets.
function unlock(){
 if(!sound)return
 try{
  audio??=new (window.AudioContext||window.webkitAudioContext)()
  if(audio.state==='suspended')audio.resume().catch(()=>{})
 }catch{}
}
function effect(type){
 if(!sound||!audio||audio.state!=='running')return
 const now=audio.currentTime
 function strike(freq,decay,volume,delay=0,noise=false){
  const t=now+delay, g=audio.createGain()
  g.gain.setValueAtTime(.0001,t)
  g.gain.exponentialRampToValueAtTime(volume,t+.003)
  g.gain.exponentialRampToValueAtTime(.0001,t+decay)
  g.connect(audio.destination)
  if(noise){
   const src=audio.createBufferSource(), filter=audio.createBiquadFilter()
   const buffer=audio.createBuffer(1,Math.ceil(audio.sampleRate*decay),audio.sampleRate)
   const data=buffer.getChannelData(0)
   for(let i=0;i<data.length;i++)data[i]=Math.random()*2-1
   filter.type='bandpass';filter.frequency.value=freq
   src.buffer=buffer;src.connect(filter);filter.connect(g);src.start(t)
  }else{
   const osc=audio.createOscillator()
   osc.frequency.setValueAtTime(freq,t);osc.frequency.exponentialRampToValueAtTime(freq*.93,t+decay)
   osc.connect(g);osc.start(t);osc.stop(t+decay)
  }
 }
 if(type==='win'||type==='correct'){
  strike(1820,.45,.075);strike(2835,.34,.036);strike(3770,.23,.022)
  if(type==='win')for(let i=0;i<76;i++)strike(740+Math.random()*2400,.09,.09*(1-i/85),Math.random()*.05+i*.018,true)
 }else if(type==='wrong'){
  strike(116,.32,.14);strike(127,.28,.07);strike(480,.19,.18,0,true)
 }else if(type==='tick'){
  strike(2550,.033,.11,0,true);strike(930,.035,.045,.009)
 }else if(type==='chat'){
  strike(610,.10,.065);strike(1730,.08,.02)
 }else{
  const f=type==='X'?345:type==='O'?230:495
  strike(f,.12,.13);strike(f*2.76,.075,.035);strike(1850,.057,.19,0,true)
 }
}
$('audio').onclick=()=>{
 sound=!sound
 try{localStorage.arenaAudio=sound?'on':'off'}catch{}
 unlock();labelSound();effect('tap')
}
const mark=k=>'<svg class="mark '+k+'" viewBox="0 0 100 100" aria-hidden="true">'+(k==='X'?'<path d="M19 19L81 81M81 19L19 81"/>':'<circle cx="50" cy="50" r="34"/>')+'</svg>'
const clock='<span class="clock" id="clock"></span>'
function button(action,label,cls='primary',disabled=false){
 return '<button class="'+cls+'" data-act="'+action+'" '+(disabled?'disabled':'')+'>'+label+'</button>'
}
function tick(){
 if(!$('clock'))return
 const left=Math.max(0,Math.ceil((deadline-performance.now())/1000))
 $('clock').textContent=left>59?Math.floor(left/60)+':'+String(left%60).padStart(2,'0'):num(left)+' ث'
 $('clock').classList.toggle('urgent',left<=5)
 if(left>0&&left<=5&&left!==lastTick)effect('tick')
 lastTick=left
}
setInterval(tick,200)
function xo(s){
 if(s.phase==='invite'){
  return '<div class="panel"><div class="art">'+mark('X')+mark('O')+'</div><h2>'+esc(s.x)+' · صاحب التحدّي</h2>'+
   '<p>تبدأ المواجهة بين صاحب الدعوة وأول منافس يوافق، بعد موافقة الطرفين. لكل دور ٣ دقائق، والفوز بـ٣ نقاط والتعادل بنقطتين والخسارة بنقطة.</p>'+
   '<small>المحادثة متاحة للاعبين أثناء المباراة فقط.</small><div class="row status"><span>الموافقات · '+num(s.count)+' من ٢</span>'+clock+'</div>'+
   '<div class="stack">'+(s.ready?'<strong>بانتظار موافقة الطرف الآخر…</strong>'+button('withdraw','سحب موافقتي','secondary'):button('accept','أوافق على اللعب'))+
   (s.host?button('cancel','إلغاء الدعوة','secondary'):'')+'</div></div>'
 }
 const end=s.phase==='finished'
 let html=end?'<div class="result">'+esc(s.result)+'</div>':''
 if(!s.cells)return html
 const player=(symbol,name)=>'<div class="player '+(!end&&symbol===s.turn?'turn':'')+'">'+mark(symbol)+'<span><b>'+esc(name)+'</b><small>'+(symbol===s.me?'أنت':'المنافس')+'</small></span></div>'
 html+='<div class="players">'+player('X',s.x)+player('O',s.o)+'</div>'
 html+=end?'<div class="feedback">نقاطك في الجولة · '+num(s.points)+'</div>':'<div class="row status"><span>'+(s.turn===s.me?'دورك الآن':'بانتظار المنافس')+'</span>'+clock+'</div>'
 html+='<div class="board">'+s.cells.map((v,i)=>'<button aria-label="الخانة '+(i+1)+' '+v+'" data-cell="'+i+'" class="cell '+(s.line.includes(i)?'win':'')+'" '+(end||v||s.turn!==s.me?'disabled':'')+'>'+(v?mark(v):'')+'</button>').join('')+'</div>'
 return html+(end?'':'<button id="resign" class="secondary" data-act="resign">استسلام</button>')
}
function million(s){
 const stop=s.host?button('stop','إيقاف المسابقة','secondary action'):''
 if(s.phase==='lobby'){
  const joined=s.status==='active'
  return '<div class="panel"><div class="beams"><small>الجائزة الكبرى · ريال افتراضي</small><b class="prize">١٬٠٠٠٬٠٠٠</b></div>'+
   '<div class="row status"><span>المتسابقون · '+num(s.count)+'</span>'+clock+'</div>'+
   '<div class="rules">'+esc(s.rules.split('\n').slice(2).join('\n'))+'</div><div class="stack">'+
   (joined?'<strong>تم تسجيل موافقتك</strong>'+button('decline','انسحاب من التسجيل','secondary'):button('join','أوافق على القسم والشروط'))+
   (s.host?button('begin','بدء المسابقة','primary',!s.count):'')+stop+'</div></div>'
 }
 const end=s.phase==='finished',aud=s.status==='audience',done=s.choice!=null
 let html=end?'<div class="result"><h2>'+(s.status==='winner'?'🏆 فزت بالمليون!':'انتهت المسابقة')+'</h2>'+esc(s.result)+
  (aud?'':'<p>'+num(s.solved)+' إجابة صحيحة · '+num(s.points)+' نقطة</p>')+'<small>الجوائز افتراضية فقط</small></div>':''
 if(!s.options)return html
 const locked=end||s.phase!=='open'||done||s.status==='eliminated'
 html+='<div class="row"><strong>'+esc(s.title)+' · '+num(s.stage)+' / ١٥</strong>'+(end?'':clock)+'</div>'+
  '<div class="steps">'+Array.from({length:15},(_,i)=>'<i class="'+(i+1===s.stage?'current':i<s.stage?'past':'')+'"></i>').join('')+'</div>'+
  '<div class="question"><small>هدف المرحلة · '+num(s.goal)+' ريال افتراضي</small><h2>'+esc(s.prompt)+'</h2>'+
  '<small>'+(aud?'تصويت الجمهور':s.status==='eliminated'?'خرجت من المنافسة':num(s.points)+' نقطة · الرصيد '+num(s.prize))+'</small></div>'
 html+='<div class="answers">'+s.options.map((v,i)=>{
  const style=s.reveal?.answer===i?'correct':s.choice===i?(s.reveal?'wrong':'selected'):''
  const removed=s.keep&&!s.keep.includes(i)&&!s.reveal
  return button(i,'<b>'+'أبجد'[i]+'</b>'+(removed?'مستبعد':esc(v))+(s.votes?'<small>'+num(s.votes[i])+'٪</small>':''),'choice '+style,locked||removed)
 }).join('')+'</div>'
 if(s.reveal){
  const status=aud?'الإجابة الصحيحة':s.choice===s.reveal.answer?'إجابة صحيحة':s.choice==null?'انتهى الوقت':'الإجابة الصحيحة'
  html+='<div class="feedback">'+status+' · '+esc(s.options[s.reveal.answer])+
   (s.reveal.first?'<br>الأسرع · '+esc(s.reveal.first):'')+'</div>'
 }else if(done)html+='<div class="feedback">'+(aud?'تم تسجيل تصويتك':'تم تثبيت إجابتك · بانتظار النتيجة')+'</div>'
 else if(!locked&&!aud)html+='<div class="help">'+button('half','استبعاد خيارين','',s.half)+button('audience','رأي الجمهور','',s.audience)+'</div>'
 return html+(end?'':stop)
}
function clearChat(){
 $('chat').hidden=true;$('messages').replaceChildren();$('message').value='';chatKey=''
}
function showChat(items){
 $('chat').hidden=false
 const key=JSON.stringify(items)
 if(chatKey===key)return
 if(chatKey&&items.length&&!items.at(-1).mine)effect('chat')
 chatKey=key
 const log=$('messages')
 log.replaceChildren(...items.map(({mine,text})=>{
  const el=document.createElement('div')
  el.className=mine?'bubble mine':'bubble';el.dir='auto';el.textContent=text
  return el
 }))
 log.scrollTop=log.scrollHeight
}
function render(s){
 const {left,chat,note,...state}=s
 const key=JSON.stringify(state)
 deadline=performance.now()+left*1000
 const isXO=s.kind==='xo',end=s.phase==='finished'
 if(previous){
  if(end&&previous.phase!=='finished'){
   if(isXO&&s.points)effect(s.points===3?'win':s.points===1?'wrong':'tap')
   if(!isXO&&s.status!=='audience')effect(s.status==='winner'?'win':'wrong')
  }else if(isXO&&s.seq>previous.seq)effect(previous.turn)
  else if(!isXO&&s.reveal&&!previous.reveal&&s.status!=='audience')effect(s.choice===s.reveal.answer?'correct':'wrong')
 }
 const changedRound=previous?.phase!==s.phase||previous?.stage!==s.stage
 previous=state
 if(key!==viewKey){
  viewKey=key
  document.body.classList.toggle('million',!isXO)
  $('title').textContent=isXO?'إكس أو':'مسابقة المليون'
  $('stage').innerHTML=isXO?xo(s):million(s)
  if(changedRound)window.scrollTo(0,0)
 }
 if(chat)showChat(chat);else clearChat()
 if(note)notice(note)
 tick()
 if(end)running=false
}
let noteTimer
function notice(text){
 clearTimeout(noteTimer);$('notice').textContent=text
 noteTimer=setTimeout(()=>{$('notice').textContent=''},3500)
}
function fail(message){
 running=false;clearChat();previous=null;viewKey=''
 $('stage').innerHTML='<div class="panel">'+esc(message)+'<div class="stack">'+button('retry','إعادة المحاولة')+'</div></div>'
}
async function request(action='state',extra={}){
 if(!running||!tg?.initData||!room)return
 if(busy){if(action!=='state'&&!queued)queued=[action,extra];return}
 busy=true;clearTimeout(pollTimer)
 try{
  const res=await fetch('/api/arena',{method:'POST',cache:'no-store',credentials:'omit',
   headers:{'Content-Type':'application/json','X-Telegram-Init-Data':tg.initData},
   body:JSON.stringify({room,action,...extra}),signal:AbortSignal.timeout?.(14000)})
  const data=await res.json()
  if(!res.ok){
   if(res.status===401||res.status===403&&action==='state')return fail(data.error)
   notice(data.error);return
  }
  if(action==='chat'&&$('message').value===extra.text)$('message').value=''
  if(!document.hidden)render(data)
 }catch{notice('الاتصال متقطّع، نعيد المحاولة…')}
 finally{
  busy=false
  const next=queued;queued=null
  if(next&&running)request(...next)
  else if(running&&!document.hidden)pollTimer=setTimeout(()=>request(),previous?.phase==='open'?850:1200)
 }
}
$('stage').onclick=e=>{
 const b=e.target.closest('button')
 if(!b||b.disabled)return
 unlock()
 const action=b.dataset.act
 if(action==='retry'){running=true;previous=null;return request()}
 if(b.dataset.cell!==undefined)return request('move',{cell:Number(b.dataset.cell),seq:previous.seq})
 if(['stop','cancel','resign'].includes(action)){
  const stamp=previous.stamp
  const prompt=action==='resign'?'تأكيد الاستسلام؟ سيُحتسب الفوز للمنافس.':'هل تريد إنهاء الجولة؟'
  if(tg?.isVersionAtLeast?.('6.2')&&tg.showConfirm){
   tg.showConfirm(prompt,yes=>{if(yes)request(action,{stamp})})
   return
  }
  if(!confirm(prompt))return
 }
 if(action){effect('tap');request(action,{stamp:previous.stamp})}
}
$('send').onclick=()=>{
 unlock()
 const text=$('message').value
 if(text.trim())request('chat',{text})
}
$('message').onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing)$('send').click()}
document.addEventListener('visibilitychange',()=>{
 if(document.hidden){clearTimeout(pollTimer);clearChat();audio?.suspend().catch(()=>{})}
 else{unlock();request()}
})
window.addEventListener('pagehide',clearChat)
if(!tg?.initData||!room)$('stage').innerHTML='<div class="panel">افتح دعوة اللعبة من مركز الألعاب في القروب ثم من زر البوت في الخاص.</div>'
else request()
