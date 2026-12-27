'use strict';
let navigationAction=null;
const $ = id => document.getElementById(id)
const tg = window.Telegram?.WebApp
const pageId=window.crypto?.randomUUID?.()??(Date.now().toString(36)+Math.random().toString(36).slice(2)+Math.random().toString(36).slice(2));
let room = new URLSearchParams(location.search).get('room')
const esc = value => String(value??'').replace(/[&<>"']/g, c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const num = n => n.toLocaleString('ar-SA')
let sound=true, audio, lastTick, previous, deadline=0, pollTimer, viewKey='', chatKey='', busy=false, running=true
const queued=[]
let quizSource, quizGain, quizMusic, quizLoading=false, quizRetryAfter=0
const QUIZ_VOLUME=.67
function quizPlaying(){
 return !!(sound&&audio?.state==='running'&&!document.hidden&&previous?.kind==='million'&&
           previous.phase==='open'&&!previous.reveal&&performance.now()<deadline)
}
function stopQuizMusic(immediate=false){
 if(!quizSource)return
 const source=quizSource, gain=quizGain, t=audio.currentTime
 quizSource=null;quizGain=null
 try{
  if(immediate){source.stop();source.disconnect();gain.disconnect();return}
  gain.gain.cancelScheduledValues(t)
  gain.gain.setTargetAtTime(0,t,.035)
  source.stop(t+.16)
 }catch{}
}
function syncQuizMusic(){
 if(!quizPlaying()){stopQuizMusic();return}
 if(quizSource)return
 if(!quizMusic){
  if(quizLoading||performance.now()<quizRetryAfter)return
  quizLoading=true
  fetch('/arena/quiz-score-v2.mp3?v=lahzat-alhasm1',{credentials:'omit',signal:AbortSignal.timeout?.(6500)})
   .then(res=>{if(!res.ok)throw Error('quiz music unavailable');return res.arrayBuffer()})
   .then(bytes=>audio.decodeAudioData(bytes))
   .then(buffer=>{quizMusic=buffer})
   .catch(()=>{quizRetryAfter=performance.now()+12000})
   .finally(()=>{quizLoading=false;if(quizMusic)syncQuizMusic()})
  return
 }
 const player=audio.createBufferSource(), gain=audio.createGain(), t=audio.currentTime
 player.buffer=quizMusic;player.loop=true
 gain.gain.setValueAtTime(0,t);gain.gain.setTargetAtTime(QUIZ_VOLUME,t,.13)
 player.connect(gain);gain.connect(audio.destination)
 player.onended=()=>{player.disconnect();gain.disconnect()}
 quizSource=player;quizGain=gain;player.start(t)
}
try{tg?.ready();tg?.expand();tg?.setHeaderColor?.('#092b32');tg?.setBackgroundColor?.('#092b32')}catch{}
try{sound=localStorage.arenaAudio!=='off'}catch{}
const questionSources=new Set()
let questionRequest, questionHeard=''
function stopQuestionVoice(retry=false){
 questionRequest=null
 if(retry)questionHeard=''
 for(const source of questionSources){try{source.stop();source.disconnect()}catch{}}
 questionSources.clear()
}
function syncQuestionVoice(){
 const s=previous
 if(!sound||audio?.state!=='running'||document.hidden||s?.kind!=='million'||s.phase!=='reading'){
  stopQuestionVoice();return
 }
 if(questionRequest||questionSources.size||questionHeard===s.stamp)return
 const job={stamp:s.stamp}, requested=performance.now()
 questionRequest=job
 postArena('quiz_prompt_audio',{stamp:job.stamp})
  .then(r=>r.ok?r.json():null)
  .then(async data=>{
   if(!data?.audio||questionRequest!==job)return
   const arrived=performance.now()
   const decode=b=>audio.decodeAudioData(Uint8Array.from(atob(b),c=>c.charCodeAt(0)).buffer)
   const [clip,stake]=await Promise.all([decode(data.audio),data.stakeAudio?decode(data.stakeAudio).catch(()=>null):null])
   if(questionRequest!==job||previous?.stamp!==job.stamp||previous.phase!=='reading'||!sound||document.hidden)return
   const lag=Math.min(.28,(arrived-requested)/2000)+(performance.now()-arrived)/1000
   const enqueue=(buffer,relative,latest=Infinity)=>{
    if(!buffer||!Number.isFinite(relative))return false
    const starts=relative-lag,offset=Math.max(0,-starts)
    const length=Math.min(buffer.duration-offset,latest-Math.max(0,starts))
    if(length<=0)return false
    const source=audio.createBufferSource(),gain=audio.createGain()
    gain.gain.value=.95;source.buffer=buffer;source.connect(gain);gain.connect(audio.destination)
    questionSources.add(source)
    source.onended=()=>{source.disconnect();gain.disconnect();questionSources.delete(source)}
    source.start(audio.currentTime+Math.max(0,starts),offset,length)
    return true
   }
   const stakePlayed=enqueue(stake,data.stakeStartsIn,data.startsIn-lag-.05)
   if(enqueue(clip,data.startsIn)||stakePlayed)questionHeard=job.stamp
  })
  .catch(()=>{})
  .finally(()=>{if(questionRequest===job)questionRequest=null})
}
function labelSound(){
 $('audio').textContent=sound?'🔊 المؤثرات':'🔇 المؤثرات'
 $('audio').setAttribute('aria-pressed',String(sound))
}
labelSound()
// Synthesize short acoustic effects locally: impacts, a clock escapement,
// metallic resonance and a crowd of asynchronous handclaps. No sound assets.
function unlock(){
 if(!sound)return
 try{
  audio??=new (window.AudioContext||window.webkitAudioContext)()
  if(audio.state!=='running')audio.resume().then(()=>{syncQuestionVoice();syncQuizMusic()}).catch(()=>{})
  else{syncQuestionVoice();syncQuizMusic()}
 }catch{}
}
function effect(type){
 if(!sound||!audio)return
 if(audio.state!=='running'){
  if(type==='tap')audio.resume().then(()=>{if(audio.state==='running')effect(type)}).catch(()=>{})
  return
 }
 const now=audio.currentTime, sources=[]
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
   src.buffer=buffer;src.connect(filter);filter.connect(g);src.start(t);sources.push(src)
  }else{
   const osc=audio.createOscillator()
   osc.frequency.setValueAtTime(freq,t);osc.frequency.exponentialRampToValueAtTime(freq*.93,t+decay)
   osc.connect(g);osc.start(t);osc.stop(t+decay);sources.push(osc)
  }
 }
 if(type==='bell'||type==='win'||type==='correct'){
  strike(1820,.45,.075);strike(2835,.34,.036);strike(3770,.23,.022)
  if(type==='win')for(let i=0;i<76;i++)strike(740+Math.random()*2400,.09,.09*(1-i/85),Math.random()*.05+i*.018,true)
 }else if(type==='applause'){
  for(let i=0;i<54;i++)strike(740+Math.random()*2400,.075,.085*(1-i/62),Math.random()*.04+i*.019,true)
 }else if(type==='wrong'){
  strike(116,.32,.14);strike(127,.28,.07);strike(480,.19,.18,0,true)
 }else if(type==='quiz_tick'){
  strike(950,.059,.097);strike(2230,.04,.071,0,true)
 }else if(type==='quiz_lock'){
  strike(365,.105,.13);strike(1090,.075,.086,.04);strike(2100,.038,.075,0,true)
 }else if(type==='quiz_urgent'){
  strike(1110,.085,.145);strike(2680,.047,.115,0,true);strike(1570,.057,.077,.105)
 }else if(type==='quiz_time'){
  strike(650,.26,.095);strike(1053,.21,.041,.015)
 }else if(type==='tick'){
  strike(2550,.033,.11,0,true);strike(930,.035,.045,.009)
 }else if(type==='chat'){
  strike(610,.10,.065);strike(1730,.08,.02)
 }else{
  const f=type==='X'?345:type==='O'?230:495
  strike(f,.12,.13);strike(f*2.76,.075,.035);strike(1850,.057,.19,0,true)
 }
 return sources
}
// Announce a scored result once per round. Replay is an explicit player action.
let finishPlayback=null, heardStamp='', finishFx=[]
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms))
function stopFinish(){
 const playing=finishPlayback
 finishPlayback=null
 for(const source of finishFx.splice(0)){try{source.stop()}catch{}}
 if(!playing)return
 try{playing.source?.stop()}catch{}
 if(playing.speech)window.speechSynthesis?.cancel()
}
async function playFinish(s, manual=false){
 if(!s?.announcement||!s.stamp||!sound||document.hidden||finishPlayback)return
 if(!manual&&heardStamp===s.stamp)return
 unlock()
 if(!audio)return
 if(audio.state!=='running'){
  try{await Promise.race([audio.resume(),pause(420)])}catch{}
 }
 if(audio.state!=='running'||!sound||document.hidden||previous?.stamp!==s.stamp||finishPlayback)return
 stopFinish()
 heardStamp=s.stamp
 const job={stamp:s.stamp}
 finishPlayback=job
 const active=()=>finishPlayback===job&&sound&&!document.hidden&&previous?.stamp===s.stamp
 const track=postArena('finish_audio',{stamp:s.stamp}).then(res=>res.ok?res.json():null)
  .then(data=>data?.wav?audio.decodeAudioData(Uint8Array.from(atob(data.wav),c=>c.charCodeAt(0)).buffer):null)
  .catch(()=>null)
 try{
  finishFx=effect('bell')||[]
  const [buffer]=await Promise.all([Promise.race([track,pause(3200).then(()=>null)]),pause(540)])
  if(!active())return
  if(buffer){
   const source=audio.createBufferSource()
   job.source=source
   source.buffer=buffer;source.connect(audio.destination)
   await new Promise(resolve=>{
    source.onended=resolve
    source.start()
    setTimeout(resolve,Math.ceil(buffer.duration*1000)+400)
   })
  }else{
   // Never send a player's name to a network voice provider.
   const synth=window.speechSynthesis
   const voice=synth?.getVoices().find(v=>v.localService&&/^ar(?:-|$)/i.test(v.lang))
   if(voice&&window.SpeechSynthesisUtterance){
    const utterance=new window.SpeechSynthesisUtterance(s.announcement.speech)
    utterance.voice=voice;utterance.lang=voice.lang;job.speech=utterance
    await new Promise(resolve=>{
     utterance.onend=utterance.onerror=resolve
     synth.speak(utterance)
     setTimeout(()=>{if(active()&&job.speech){synth.cancel();resolve()}},7200)
    })
    job.speech=null
   }else if(manual)notice('الصوت العربي غير متاح الآن، والنتيجة ظاهرة على الشاشة.')
  }
  if(active()&&s.announcement.outcome==='win')finishFx=effect('applause')||[]
 }catch{
  if(active()&&s.announcement.outcome==='win')finishFx=effect('applause')||[]
 }finally{
  if(finishPlayback===job)finishPlayback=null
 }
}
$('audio').onclick=()=>{
 sound=!sound
 try{localStorage.arenaAudio=sound?'on':'off'}catch{}
 if(!sound){stopQuizResult();stopFinish();stopQuestionVoice(true);stopQuizMusic(true);audio?.suspend().catch(()=>{})}
 unlock();labelSound();effect('tap')
}
const mark=k=>'<svg class="mark '+k+'" viewBox="0 0 100 100" aria-hidden="true">'+(k==='X'?'<path d="M19 19L81 81M81 19L19 81"/>':'<circle cx="50" cy="50" r="34"/>')+'</svg>'
const clock='<span class="clock" id="clock"></span>'
function button(action,label,cls='primary',disabled=false){
 return '<button class="'+cls+'" data-act="'+action+'" '+(disabled?'disabled':'')+'>'+label+'</button>'
}
let quizClockStamp,quizLastTick
function tick(){
 if(!$('clock'))return
 const left=Math.max(0,Math.ceil((deadline-performance.now())/1000))
 $('clock').textContent=left>59?Math.floor(left/60)+':'+String(left%60).padStart(2,'0'):num(left)+' ث'
 $('clock').classList.toggle('urgent',left<=5)
 if(previous?.kind==='million'&&previous.phase==='open'){
  if(quizClockStamp===previous.stamp&&quizLastTick>left)effect(left===0?'quiz_time':left<=5?'quiz_urgent':'quiz_tick')
  quizClockStamp=previous.stamp;quizLastTick=left
 }else if(left>0&&left<=5&&left!==lastTick&&['open','board','invite','lobby'].includes(previous?.phase))effect('tick')
 if(left===0&&quizSource)stopQuizMusic()
 lastTick=left
}
setInterval(tick,200)
const replayIcon='<svg aria-hidden="true" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"><path d="M3 4v6h6M3.5 10A9 9 0 1 1 5 18"/></svg>'
function rematch(s){
 if(!s.rematch)return ''
 if(s.rematch==='expired')return '<div class="replay"><small>انتهت مهلة الإعادة. لبدء مواجهة جديدة اكتب <bdi>/games</bdi> في القروب.</small></div>'
 const incoming=s.rematch==='incoming',waiting=s.rematch==='waiting'
 const notes={
  incoming:'منافسك يطلب جولة جديدة',waiting:'بانتظار موافقة المنافس…',
  busy:'هناك تحدٍّ آخر جارٍ في القروب',declined:'رُفض طلب الإعادة',cancelled:'أُلغي طلب الإعادة',
  missed:'انتهت مهلة الرد',available:'إعادة اللعب مع نفس المنافس'
 }
 let actions
 if(incoming)actions=button('rematch_accept',replayIcon+'قبول')+button('rematch_decline','رفض','secondary')
 else if(waiting)actions=button('rematch_cancel','إلغاء الطلب','secondary')
 else actions=button('rematch',replayIcon+'العب مرة ثانية','primary',s.rematch==='busy')
 return '<section class="replay" aria-label="إعادة اللعب"><div class="row"><span role="status">'+notes[s.rematch]+'</span>'+clock+
  '</div><div class="replayActions">'+actions+'</div></section>'
}
function xo(s){
 if(s.phase==='invite'){
  return '<div class="panel"><div class="art">'+mark('X')+mark('O')+'</div><h2>'+esc(s.x)+' · صاحب التحدّي</h2>'+
   '<p>تبدأ المواجهة بين صاحب الدعوة وأول منافس يوافق، بعد موافقة الطرفين. لكل دور ٣ دقائق، والفوز بـ٣ نقاط والتعادل بنقطتين والخسارة بنقطة.</p>'+
   '<small>الشات الكتابي خاص باللاعبين. المكالمة الصوتية اختيارية وتتطلب موافقة منفصلة.</small><div class="row status"><span>الموافقات · '+num(s.count)+' من ٢</span>'+clock+'</div>'+
   '<div class="stack">'+(s.ready?'<strong>بانتظار موافقة الطرف الآخر…</strong>'+button('withdraw','سحب موافقتي','secondary'):button('accept','أوافق على اللعب'))+
   (s.host?button('cancel','إلغاء الدعوة','secondary'):'')+'</div></div>'
 }
 const end=s.phase==='finished'
 let html=end?'<div class="result">'+esc(s.result)+'</div>'+rematch(s):''
 if(end&&s.announcement)html+='<div class="stack">'+button('hear_result','🔊 سماع النتيجة','secondary')+'</div>'
 if(!s.cells)return html
 const player=(symbol,name)=>'<div class="player '+(!end&&symbol===s.turn?'turn':'')+'">'+mark(symbol)+'<span><b>'+esc(name)+'</b><small>'+(symbol===s.me?'أنت':'المنافس')+'</small></span></div>'
 html+='<div class="players">'+player('X',s.x)+player('O',s.o)+'</div>'
 html+=end?'<div class="feedback">نقاطك في الجولة · '+num(s.points)+'</div>':'<div class="row status"><span>'+(s.turn===s.me?'دورك الآن':'بانتظار المنافس')+'</span>'+clock+'</div>'
 html+='<div class="board">'+s.cells.map((v,i)=>'<button aria-label="الخانة '+(i+1)+' '+v+'" data-cell="'+i+'" class="cell '+(s.line.includes(i)?'win':'')+'" '+(end||v||s.turn!==s.me?'disabled':'')+'>'+(v?mark(v):'')+'</button>').join('')+'</div>'
 return html+(end?'':'<button id="resign" class="secondary" data-act="resign">انسحاب من المباراة</button>')
}
function walletChange(delta,tip='تغيّر الرصيد'){
 if(!delta)return ''
 return '<span class="wallet-change '+(delta>0?'up':'down')+'" aria-label="'+tip+'"><bdi>'+(delta>0?'+':'−')+num(Math.abs(delta))+'</bdi></span>'
}
function walletHUD(s){
 if(s.status==='audience')return ''
 const label=s.phase==='finished'||s.status==='cashed'?'رصيدك النهائي':'رصيدك الحالي'
 const change=walletChange(s.delta)
 return '<div class="million-wallet" aria-label="'+label+'"><div><small>'+label+' · افتراضي</small><strong>'+num(s.prize||0)+' <small>ريال</small></strong></div>'+change+'</div>'
}
function questionHUD(s,reading=false){
 const hasValue=Number.isFinite(s.questionValue)
 const secs=reading?'<b class="clock">٣٠ ث</b>':clock
 return '<div class="question-hud">'+(hasValue?'<div class="question-value"><small>مبلغ السؤال · افتراضي</small><strong>'+num(s.questionValue)+' <small>ريال</small></strong></div>':'')+
  '<div class="question-time"><small>'+ (reading?'وقت الإجابة':'الوقت المتبقي')+'</small>'+secs+'</div></div>'
}
function duelBalances(s){
 if(!s.rival)return ''
 return '<div class="duel-rival"><span>المنافس: <bdi>'+esc(s.rival.name)+'</bdi></span><strong>'+num(s.rival.balance)+' ريال '+walletChange(s.rival.delta)+'</strong></div>'
}
function duelFinal(s){
 if(!s.results?.length)return ''
 return '<ul class="duel-final">'+s.results.map(p=>'<li><bdi>'+(p.won?'🏆 ':'')+esc(p.name)+'</bdi><strong>'+num(p.balance)+' ريال افتراضي '+walletChange(p.delta)+'</strong></li>').join('')+'</ul>'
}
function million(s){
 const stop=s.host?button('stop','إيقاف المسابقة','secondary action'):''
 const controls=stop+(s.player&&s.status==='active'&&s.phase!=='lobby'?button('resign',s.privateSolo?'انسحاب':'انسحاب · خصم ٥ نقاط','secondary action'):'')
 if(s.phase==='lobby'){
  const joined=s.status==='active'
  return walletHUD(s)+'<div class="panel"><div class="beams"><small>الجائزة الكبرى · ريال افتراضي</small><b class="prize">١٬٠٠٠٬٠٠٠</b></div>'+
   '<div class="row status"><span>المتسابقون · '+num(s.count)+' / '+num(s.seats||2)+'</span>'+clock+'</div>'+
   '<div class="rules">'+esc(s.rules.split('\n').slice(2).join('\n'))+'</div><div class="stack">'+
   (s.replayLobby&&joined?'<strong>بانتظار قبول المنافس أو الانضمام بالدعوة الجديدة</strong>':joined?'<strong>'+(s.canChooseComputer&&!s.mode?'اختر الخصم':'بانتظار المتسابق الثاني')+'</strong>'+(s.privateSolo?'':button('decline','انسحاب من التسجيل','secondary')):!s.host&&!s.mode?'<strong>بانتظار اختيار منشئ المباراة</strong>':s.count<(s.seats||2)?button('join','أوافق على القسم والشروط'):'<strong>المقعدان ممتلئان</strong>')+
   (s.canChooseComputer?'<div class="help">'+(s.privateSolo?'':button('human','👥 ضد لاعب من القروب','secondary'))+button('computer','💻 ضد الكمبيوتر')+'</div>':'')+
   (s.host&&!s.privateSolo?button('begin','بدء المسابقة','primary',s.count<(s.seats||2)):'')+stop+'</div></div>'
 }
 if(s.phase==='reading'||s.phase==='publishing'){
  const reading=s.phase==='reading'
  return walletHUD(s)+duelBalances(s)+questionHUD(s,true)+'<div class="panel presenter"><small>استوديو المليون · السؤال '+num(s.stage)+' من '+num(s.rounds||25)+'</small><h2>'+
   (reading?'🎙️ المقدّم يقرأ السؤال':'جارٍ تجهيز السؤال…')+'</h2>'+
   '<p>يظهر السؤال والخيارات بعد القراءة، ثم يبدأ وقت الإجابة للجميع.</p></div>'+controls
 }
 const end=s.phase==='finished',aud=s.status==='audience',done=s.choice!=null
 const leave=button('exit','خروج','secondary')
 if(end)return walletHUD(s)+'<div class="result"><h2>'+(s.status==='winner'?'🏆 فزت بالمليون!':s.duelWon?'🏆 فزت بالمواجهة!':s.duelTie?'🤝 تعادل في الرصيد':s.status==='cashed'?'💰 حفظت رصيدك':'انتهت المسابقة')+'</h2>'+esc(s.result)+duelFinal(s)+
  (aud?'':'<p>'+num(s.solved)+' إجابة صحيحة</p>')+(s.rankDelta?'<p>نقاط التصنيف: '+walletChange(s.rankDelta,'تغيّر نقاط التصنيف')+'</p>':'')+'<small>الجوائز افتراضية فقط</small><div class="stack">'+
  (s.canReplay?button('million_replay','🔄 إعادة اللعبة'):'')+leave+'</div></div>'
 if(s.status==='cashed')return walletHUD(s)+'<div class="result"><h2>💰 حفظت رصيدك الافتراضي</h2><div class="stack">'+leave+'</div></div>'
 if(s.phase==='decision'){
  return walletHUD(s)+duelBalances(s)+'<div class="panel presenter"><div class="row"><h2>'+ (s.cashout?'وصلت إلى خيار حفظ الرصيد':'بانتظار قرار اللاعبين')+'</h2>'+clock+'</div>'+
   (s.cashout?'<p>تحفظ رصيدك الافتراضي الآن أو تكمل نحو المليون. إذا انتهت المهلة يُحفظ رصيدك.</p><div class="stack">'+
    button('cashout','💰 إنهاء عند ٥٠٠ ألف وحفظ رصيدي')+button('keep_playing','أكمل اللعب','secondary')+'</div>':'')+'</div>'+controls
 }
 let html=walletHUD(s)+duelBalances(s)
 if(!s.options)return html
 const locked=end||s.phase!=='open'||done||s.status==='eliminated'
 html+='<div class="row"><strong>'+esc(s.title)+' · '+num(s.stage)+' / '+num(s.rounds||25)+'</strong></div>'+(s.phase==='open'?questionHUD(s):s.phase==='preview'?questionHUD(s,true):'')+
  '<div class="steps">'+Array.from({length:s.rounds||25},(_,i)=>'<i class="'+(i+1===s.stage?'current':i<s.stage?'past':'')+'"></i>').join('')+'</div>'+
  '<div class="question"><h2>'+esc(s.prompt)+'</h2>'+
  '<small>'+(aud?'تصويت الجمهور':s.status==='eliminated'?'خرجت من المنافسة':num(s.points)+' نقطة')+'</small></div>'
 html+='<div class="answers">'+s.options.map((v,i)=>{
  const style=s.reveal?.answer===i?'correct':s.choice===i?(s.reveal?'wrong':'selected'):''
  const removed=s.keep&&!s.keep.includes(i)&&!s.reveal
  return button(i,'<b>'+'أبجد'[i]+'</b>'+(removed?'مستبعد':esc(v))+(s.votes?'<small>'+num(s.votes[i])+'٪</small>':''),'choice '+style,locked||removed)
 }).join('')+'</div>'
 if(s.reveal){
  const status=aud?'الإجابة الصحيحة':s.duelSkipped?'سبقك المنافس · رصيدك ما تغيّر':s.choice===s.reveal.answer?'إجابة صحيحة':s.choice==null?'انتهى الوقت':'إجابة خاطئة'
  html+='<div class="feedback">'+status+' · '+esc(s.options[s.reveal.answer])+
   (s.reveal.first?'<br>الأسرع · '+esc(s.reveal.first):'')+'</div>'
 }else if(s.phase==='preview')html+='<div class="feedback">يبدأ العدّاد للجميع عند جاهزية الشاشتين.</div>'
 else if(done)html+='<div class="feedback">'+(aud?'تم تسجيل تصويتك':'تم تثبيت إجابتك · بانتظار النتيجة')+'</div>'
 else if(!locked&&!aud)html+='<div class="help">'+button('half','استبعاد خيارين','',s.half)+button('audience','رأي الجمهور','',s.audience)+'</div>'
 return html+(end?'':controls)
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
const QUIZ_APPLAUSE={
 correct:'/arena/applause-correct-v1.mp3',
 final:'/arena/applause-win-v1.mp3'
}
const quizApplauseBuffers={}
function preloadQuizApplause(type){
 if(!audio)return Promise.resolve(null)
 return quizApplauseBuffers[type]??=(fetch(QUIZ_APPLAUSE[type],{credentials:'omit',signal:AbortSignal.timeout?.(6000)})
  .then(r=>{if(!r.ok)throw Error('applause unavailable');return r.arrayBuffer()})
  .then(bytes=>audio.decodeAudioData(bytes))
  .catch(()=>{delete quizApplauseBuffers[type];return null}))
}
async function playQuizApplause(type,stamp,delay=0){
 if(!sound||!audio||document.hidden)return
 const context=audio, at=context.currentTime+delay
 const buffer=await preloadQuizApplause(type)
 if(!buffer||!sound||document.hidden||previous?.stamp!==stamp||context.state!=='running')return
 const src=context.createBufferSource(),gain=context.createGain()
 const t=Math.max(at,context.currentTime)
 src.buffer=buffer;src.connect(gain);gain.connect(context.destination)
 if(type==='correct'){
  // Keep the first claps clear, then lower them under the presenter.
  gain.gain.setValueAtTime(.78,t)
  gain.gain.setTargetAtTime(.38,t+.19,.14)
  gain.gain.setTargetAtTime(.55,t+3.8,.22)
 }else gain.gain.setValueAtTime(.78,t)
 src.onended=()=>{src.disconnect();gain.disconnect();quizResultSources=quizResultSources.filter(s=>s!==src)}
 quizResultSources.push(src)
 src.start(t)
 return t+buffer.duration
}
let quizResultJob,quizResultSources=[],quizResultSpeech,quizFeedbackStamp
function stopQuizResult(){
 quizResultJob=null
 for(const src of quizResultSources.splice(0)){try{src.stop()}catch{}}
 if(quizResultSpeech){try{window.speechSynthesis?.cancel()}catch{};quizResultSpeech=null}
}
function quizResultEffect(s,before){
 if(s.kind!=='million'||(!s.answerOutcome&&!s.roundHasCorrect)||quizFeedbackStamp===s.stamp)return false
 if(!sound||!audio||document.hidden)return true
 quizFeedbackStamp=s.stamp
 // Both seats hear the real five-second applause when either answers correctly.
 const correct=s.roundHasCorrect||s.answerOutcome==='correct'
 const minStart=audio.currentTime+(correct?5.08:.38)
 const applause=correct?playQuizApplause('correct',s.stamp):Promise.resolve()
 if(!correct)quizResultSources=effect('wrong')||[]
 const job={stamp:s.stamp,minStart}
 quizResultJob=job
 const active=()=>quizResultJob===job&&sound&&!document.hidden&&previous?.stamp===job.stamp
 const speakLocally=text=>{
  const synth=window.speechSynthesis
  const voices=synth?.getVoices().filter(v=>v.localService&&/^ar(?:-|$)/i.test(v.lang))||[]
  const voice=voices.find(v=>/^ar-(SA|AE|KW|QA|BH|OM)$/i.test(v.lang))||voices[0]
  if(!voice||!window.SpeechSynthesisUtterance||!text||!active())return
  const say=new window.SpeechSynthesisUtterance(text)
  say.voice=voice;say.lang=voice.lang;say.rate=.93;quizResultSpeech=say
  say.onend=say.onerror=()=>{if(quizResultSpeech===say)quizResultSpeech=null}
  synth.speak(say)
 }
 job.finished=Promise.all([postArena('quiz_result_audio',{stamp:s.stamp}).then(r=>r.ok?r.json():null),applause])
  .then(async ([data,clapEnd])=>{
   const after=Math.max(minStart,clapEnd?clapEnd+.08:0)
   if(!data||!active())return after
   if(!data.audio){
    setTimeout(()=>speakLocally(data.speech),Math.max(0,(after-audio.currentTime)*1000))
    return after+5.5
   }
   const bytes=Uint8Array.from(atob(data.audio),c=>c.charCodeAt(0))
   const buffer=await audio.decodeAudioData(bytes.buffer)
   if(!active())return after
   const src=audio.createBufferSource(),gain=audio.createGain()
   src.buffer=buffer;gain.gain.value=.97;src.connect(gain);gain.connect(audio.destination)
   src.onended=()=>{src.disconnect();gain.disconnect()}
   quizResultSources.push(src)
   const t=Math.max(audio.currentTime,after)
   src.start(t)
   return t+buffer.duration
  }).catch(()=>minStart)
 return true
}
let quizCelebrated=false
function celebrateQuiz(s,answerJustScored=false){
 if(quizCelebrated||s.kind!=='million'||!(s.phase==='finished'&&s.hasWinner||s.status==='cashed')||document.hidden)return
 quizCelebrated=true
 const resultJob=quizResultJob
 if(answerJustScored&&resultJob?.finished)resultJob.finished.then(t=>{
  if(quizResultJob===resultJob)void playQuizApplause('final',s.stamp,Math.max(0,t+.16-audio.currentTime))
 })
 else void playQuizApplause('final',s.stamp)
 const shower=document.createElement('div')
 shower.className='quiz-banknote-shower';shower.setAttribute('aria-hidden','true')
 for(let i=0;i<14;i++){
  const note=document.createElement('span');note.className='quiz-banknote';shower.append(note)
 }
 document.body.append(shower)
 setTimeout(()=>shower.remove(),4700)
}
let quizReadyStamp,quizReadyAttempt=0
function render(s){
 window.GameLeaderboard?.show(s,s.room||room);
 const usageBadge=$('gamePlayerCount'),usageCount=s.playerCount;
 if(usageBadge&&Number.isInteger(usageCount)&&usageCount>=0){
   usageBadge.hidden=false;
   usageBadge.textContent='عدد اللاعبين: '+usageCount.toLocaleString('ar-SA');
 }
 const {left,chat,note,voice,...state}=s
 const key=JSON.stringify(state)
 deadline=performance.now()+left*1000
 const isXO=s.kind==='xo',end=s.phase==='finished'
 const announce=isXO&&end&&previous?.stamp===s.stamp&&previous.phase!=='finished'&&s.announcement
 if(previous&&previous.stamp!==s.stamp)stopQuizResult()
 const answered=quizResultEffect(s,previous)
 if(previous){
  if(s.rematch==='incoming'&&s.offer!==previous.offer)effect('chat')
  else if(isXO&&s.seq>previous.seq)effect(previous.turn)
 }
 const changedRound=previous?.phase!==s.phase||previous?.stage!==s.stage
 if(previous&&previous.stamp!==s.stamp)stopFinish()
 previous=state
 window.ArcadeInvite?.show(s.invite);
 if(sound&&audio&&s.kind==='million'&&s.phase==='reading'){
  void preloadQuizApplause('correct');void preloadQuizApplause('final')
 }
 syncQuestionVoice()
 syncQuizMusic()
 celebrateQuiz(s,answered)
 if(announce)void playFinish(s)
 if(key!==viewKey){
  viewKey=key
  document.body.classList.toggle('million',!isXO)
  $('title').textContent=isXO?'إكس أو':'مسابقة المليون'
  $('stage').innerHTML=isXO?xo(s):million(s)
  if(changedRound)window.scrollTo(0,0)
  else if(s.rematch==='incoming')$('stage').querySelector('.replay').scrollIntoView({block:'nearest'})
 }
 Voice.render(voice)
 if(chat)showChat(chat);else clearChat()
 if(s.kind==='million'&&s.phase==='preview'&&s.needsReady&&(quizReadyStamp!==s.stamp||performance.now()-quizReadyAttempt>850)){
  quizReadyStamp=s.stamp;quizReadyAttempt=performance.now()
  // Acknowledge after painting the question and all four choices.
  requestAnimationFrame(()=>requestAnimationFrame(()=>{
   if(previous?.phase==='preview'&&previous.stamp===s.stamp&&!document.hidden)
    void request('quiz_ready',{stamp:s.stamp})
  }))
 }
 if(note)notice(note)
 tick()
 if(end&&(!s.rematch||s.rematch==='expired'))running=false
}
let noteTimer
function notice(text){
 clearTimeout(noteTimer);$('notice').textContent=text
 noteTimer=setTimeout(()=>{$('notice').textContent=''},3500)
}
function fail(message,terminal=false){
 window.ArcadeInvite?.show(null);window.GameLeaderboard?.show(null);running=false;stopQuizResult();stopFinish();stopQuestionVoice(true);stopQuizMusic(true);clearChat();Voice.leave();previous=null;viewKey='';queued.length=0
 const action=terminal?button('exit','العودة إلى تيليجرام'):button('retry','إعادة المحاولة')
 $('stage').innerHTML='<div class="panel">'+esc(message)+'<div class="stack">'+action+'</div></div>'
}
function postArena(action,extra,keepalive=false){
 return fetch('/api/arena',{method:'POST',cache:'no-store',credentials:'omit',keepalive,
  headers:{'Content-Type':'application/json','X-Telegram-Init-Data':tg.initData},
  body:JSON.stringify({room,action,page:pageId,device:Voice.device,stamp:previous?.stamp,...extra}),
  signal:AbortSignal.timeout?.(action==='state'?5500:9000)})
}
async function request(action='state',extra={}){
 if(!running||!tg?.initData||!room)return
 if(action!=='state'&&previous?.kind==='xo')extra={stamp:previous.stamp,...extra}
 if(busy){
  if(action!=='state'&&!queued.some(q=>q[0]===action))queued.push([action,extra])
  return
 }
 busy=true;clearTimeout(pollTimer);navigationAction=action
 let ok=false
 try{
  const res=await postArena(action,extra)
  const data=await res.json()
  if(!res.ok){
   if([401,410].includes(res.status)||res.status===403&&action==='state')return fail(data.error,true)
   if(!previous&&action==='state')return fail(data.error)
   notice(data.error);return
  }
  ok=true
  if(data.go&&data.state){
   room=data.go
   try{const url=new URL(location.href);url.searchParams.set('room',room);history.replaceState(null,'',url)}catch{}
   stopQuizResult();previous=null;viewKey='';quizCelebrated=false;quizFeedbackStamp=undefined;quizReadyStamp=undefined;quizClockStamp=undefined;stopQuestionVoice(true)
   running=true
   if(!document.hidden)render(data.state)
   return
  }
  Voice.settled(action,true)
  if(action==='chat'&&$('message').value===extra.text)$('message').value=''
  if(!document.hidden)render(data)
  else if(data.rematch==='waiting')postArena('rematch_cancel',{offer:data.offer,stamp:data.stamp},true).catch(()=>{})
  else if(data.voice?.outgoing||data.voice?.phase==='talk')postArena('voice_end',{callId:data.voice.id},true).catch(()=>{})
 }catch{
  if(!previous)return fail('تعذّر الاتصال بالغرفة. تحقّق من الشبكة ثم حاول مجددًا.')
  notice('الاتصال متقطّع، نعيد المحاولة…')
 }
 finally{
  if(!ok)Voice.settled(action,false)
  if(action.startsWith('rematch')){
   const panel=$('stage').querySelector('.replay[aria-busy]')
   if(panel){
    panel.removeAttribute('aria-busy')
    for(const btn of panel.querySelectorAll('button'))btn.disabled=false
   }
  }
  if(action==='million_replay'){const retry=$('stage').querySelector('[data-act=million_replay]');if(retry)retry.disabled=false}
  busy=false;navigationAction=null
  const next=queued.shift()
  if(next&&running)request(...next)
  else if(running&&!document.hidden)pollTimer=setTimeout(()=>request(),previous?.phase==='preview'?330:previous?.phase==='reading'?420:previous?.phase==='open'?650:1200)
 }
}
$('stage').addEventListener('click',unlock,{capture:true,once:true})
$('stage').onclick=e=>{
 const b=e.target.closest('button')
 if(!b||b.disabled)return
 unlock()
 const action=b.dataset.act
 if(action==='million_replay'){
  running=true;b.disabled=true
  return void request(action)
 }
 if(action==='hear_result'){
  if(!sound)return notice('شغّل المؤثرات أولًا لسماع النتيجة.')
  return void playFinish(previous,true)
 }
 if(action==='exit'){tg.close();return}
 if(action?.startsWith('rematch')){
  const panel=b.closest('.replay')
  panel.setAttribute('aria-busy','true')
  for(const btn of panel.querySelectorAll('button'))btn.disabled=true
  effect('tap')
  return request(action,{offer:previous.offer})
 }
 if(action==='retry'){
  b.disabled=true;b.textContent='جارٍ إعادة الاتصال…'
  effect('tap');running=true;previous=null;return request()
 }
 if(b.dataset.cell!==undefined)return request('move',{cell:Number(b.dataset.cell),seq:previous.seq})
 if(['stop','cancel','resign'].includes(action)){
  const stamp=previous.controlStamp||previous.stamp
  const prompt=action==='resign'&&previous.kind==='million'?'الانسحاب ينهي المباراة للطرفين ويخصم ٥ نقاط من تصنيفك. تأكيد؟':action==='resign'?'تأكيد الانسحاب؟ ستنتهي المباراة والمحادثة ويُحتسب الفوز للمنافس.':'هل تريد إنهاء الجولة؟'
  const confirmExit=()=>{if(action==='resign')Voice.leave();request(action,{stamp})}
  if(tg?.isVersionAtLeast?.('6.2')&&tg.showConfirm){
   tg.showConfirm(prompt,yes=>{if(yes)confirmExit()})
   return
  }
  if(confirm(prompt))confirmExit()
  return
 }
 if(action){effect(previous?.kind==='million'&&/^[0-3]$/.test(action)?'quiz_lock':'tap');request(action,{stamp:previous.stamp})}
}
$('send').onclick=()=>{
 unlock()
 const text=$('message').value
 if(text.trim())request('chat',{text,stamp:previous?.chatStamp||previous?.stamp})
}
$('message').onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing)$('send').click()}
function leavePage(){
 quizClockStamp=undefined;quizLastTick=undefined
 stopQuizResult()
 stopFinish()
 stopQuestionVoice(true)
 stopQuizMusic(true)
 if(previous?.rematch==='waiting')postArena('rematch_cancel',{offer:previous.offer},true).catch(()=>{})
 clearTimeout(pollTimer);clearChat();Voice.leave();audio?.suspend().catch(()=>{})
 for(let i=queued.length-1;i>=0;i--)if(/^(voice_|rematch)/.test(queued[i][0]))queued.splice(i,1)
 if($('stage').querySelector('.replay[aria-busy]'))viewKey=''
}
document.addEventListener('visibilitychange',()=>{
 if(document.hidden)leavePage()
 else{unlock();request()}
})
window.addEventListener('pagehide',event=>{
 if(!event.persisted&&room&&tg?.initData&&previous&&previous.phase!=='finished'){
  const closeMatch=previous.kind==='million'?previous.controlStamp:previous.stamp
  if(closeMatch)postArena('close_page',{closeMatch},true).catch(()=>{})
 }
 leavePage()
})
try{
 tg?.onEvent?.('deactivated',leavePage)
 tg?.onEvent?.('activated',()=>{if(!document.hidden)request()})
}catch{}
if(!tg?.initData||!room)$('stage').innerHTML='<div class="panel">افتح دعوة اللعبة من مركز الألعاب في القروب ثم من زر البوت في الخاص.</div>'
else request()

// Going back from the hub must not silently retire a live seat.
window.AppsNavigation?.beforeLeave(()=>{
 const game=previous;
 if(!tg?.initData||!room)return true;
 if((busy&&(!game||navigationAction!=='state'))||queued.some(([action])=>!action.startsWith('voice_'))){
  notice('لحظة، انتظر اكتمال الطلب قبل الرجوع.');return false;
 }
 if(!game||game.phase==='finished')return true;
 const seated=game.kind==='million'?Boolean(game.controlStamp):Boolean(game.host||game.ready||game.me);
 if(!seated)return true;
 const warning=game.phase==='lobby'?'الرجوع للتطبيقات يلغي دعوتك أو يزيلك من قائمة الانتظار. تريد المتابعة؟':
  game.kind==='million'?(game.privateSolo?'الرجوع الآن يغادر صفحة المسابقة الحالية. تريد المتابعة؟':'الرجوع الآن يُعد انسحابًا وقد تُخصم منك ٥ نقاط. تريد المتابعة؟'):'الرجوع الآن يُعد انسحابًا ويُنهي المواجهة. تريد المتابعة؟';
 return window.AppsNavigation.confirm(warning);
});
