'use strict';
let navigationAction=null;
const tg = window.Telegram?.WebApp;
const pageId=window.crypto?.randomUUID?.()??(Date.now().toString(36)+Math.random().toString(36).slice(2)+Math.random().toString(36).slice(2));
const query=new URLSearchParams(location.search);
const telegramHash=()=>location.hash.startsWith('#tgWebApp')?location.hash:'';
const solo=query.get('mode')==='solo';
const group=solo?'private':query.get('group');
const $ = (id) => document.getElementById(id);
let game = null, screen = 'lobby', busy = false, denied = false, coverTimer;
let deadline = 0, displayed, displayUrgent, audio, enabled = true;
if(solo){
  $('soloCards').hidden=false;
  if($('groupHowTo'))$('groupHowTo').hidden=false;
  $('groupCards').hidden=true;
  $('joinCodeForm').hidden=true;
  document.querySelector('#lobby nav').hidden=true;
  document.querySelector('header .eyebrow').textContent='ألعابك في الخاص';
  document.querySelector('header p').textContent='من الخاص تلعب لحالك أو ضد الكمبيوتر، بدون ما تحتاج تضيف البوت لأي قروب.';
  $('status').textContent='جارٍ تجهيز ألعابك…';
  document.querySelectorAll('[data-group-help]').forEach(b=>b.onclick=()=>{
    const dlg=$('groupHelpDialog'), title=b.closest('article')?.querySelector('h2')?.textContent;
    const gameName=$('groupHelpGame');gameName.textContent=title||'';gameName.hidden=!title;
    if(!dlg.open)dlg.showModal();
  });
}
const lines=[[0,1,2],[3,4,5],[6,7,8],[0,3,6],[1,4,7],[2,5,8],[0,4,8],[2,4,6]];
let xoCells=[], xoLocked=false, xoTimer, xoRound=0, xoHeard=false, xoVoice=null, xoPending=null;
const xoHear=$('xoHear');
const xoOutcome=()=>xoWinner()==='X'?'win':xoWinner()==='O'?'loss':'draw';
xoHear.onclick=()=>void announceXO(xoOutcome(),xoRound,true);
const xoClips=new Map();
function stopXOAudio(){
  if(!xoVoice)return;
  try{xoVoice.stop();}catch{}
  xoVoice=null;
}
async function announceXO(outcome,round,manual=false){
  if((xoHeard&&!manual)||xoPending?.round===round||(!enabled&&!manual)||document.hidden||!tg?.initData)return;
  if(manual&&!enabled){enabled=true;try{localStorage.arenaAudio='on'}catch{}labelSound();}
  xoHeard=true;
  const job={round};xoPending=job;
  try{
    if(audio?.state!=='running')await unlock();
    if(audio?.state!=='running')return;
    let buffer=xoClips.get(outcome);
    if(!buffer){
      const response=await fetch('/api/lounge',{
        method:'POST',credentials:'omit',cache:'no-store',
        headers:{'Content-Type':'application/json','X-Telegram-Init-Data':tg.initData},
        body:JSON.stringify({group,action:'xo_practice_audio',page:pageId,outcome}),
        signal:AbortSignal.timeout?.(6500),
      });
      const data=response.ok?await response.json():null;
      if(!data?.wav)return;
      buffer=await audio.decodeAudioData(Uint8Array.from(atob(data.wav),v=>v.charCodeAt(0)).buffer);
      xoClips.set(outcome,buffer);
    }
    if(screen!=='xo'||round!==xoRound||!enabled||document.hidden||audio.state!=='running')return;
    stopXOAudio();
    const source=audio.createBufferSource();
    xoVoice=source;source.buffer=buffer;source.connect(audio.destination);
    source.onended=()=>{source.disconnect();if(xoVoice===source)xoVoice=null;};
    source.start();
  }catch{}finally{if(xoPending===job)xoPending=null;}
}
const xoWinner=()=>lines.map(l=>xoCells[l[0]]&&l.every(i=>xoCells[i]===xoCells[l[0]])?xoCells[l[0]]:'').find(Boolean)||'';
function drawXO(){
  $('soloXO').hidden=screen!=='xo';
  if(screen!=='xo')return;
  const won=xoWinner(),full=xoCells.every(Boolean);
  xoHear.hidden=!(won||full);
  if(won||full)void announceXO(xoOutcome(),xoRound);
  $('xoStatus').textContent=won==='X'?'فزت!':won==='O'?'فاز الكمبيوتر.':full?'تعادل.':xoLocked?'دور الكمبيوتر…':'دورك: اختر خانة.';
  $('xoBoard').replaceChildren(...xoCells.map((x,i)=>{
    const b=document.createElement('button');b.type='button';b.textContent=x||'·';
    b.setAttribute('aria-label','خانة '+num(i+1)+(x?' '+x:''));b.disabled=xoLocked||full||Boolean(won||x);
    b.onclick=()=>{unlock();xoCells[i]='X';xoLocked=true;drawXO();
      if(!xoWinner()&&!xoCells.every(Boolean))xoTimer=setTimeout(()=>{
        if(screen!=='xo')return;
        const free=xoCells.map((v,n)=>v?-1:n).filter(n=>n>=0);
        const step=(sign)=>free.find(n=>{xoCells[n]=sign;const hit=xoWinner()===sign;xoCells[n]='';return hit;});
        const move=step('O')??step('X')??(free.includes(4)?4:free[Math.floor(Math.random()*free.length)]);
        if(move!==undefined)xoCells[move]='O';xoLocked=false;drawXO();
      },400);
    };
    return b;
  }));
}
function startXO(){clearTimeout(xoTimer);stopXOAudio();xoRound++;xoHeard=false;screen='xo';xoCells=Array(9).fill('');xoLocked=false;notice('');render();}
$('xoAgain').onclick=startXO;
$('xoBack').onclick=()=>{clearTimeout(xoTimer);stopXOAudio();game=null;screen='lobby';render()};
try { enabled = localStorage.arenaAudio !== 'off'; } catch {}
const board = $('board');
const cells = Array.from({length:12}, (_, i) => {
  const button = document.createElement('button');
  button.type = 'button';
  button.onclick = () => { unlock(); if (game && !game.wait && remaining()>0) request('memory_flip', {cell:i, revision:game.revision, round:game.round}); };
  board.append(button);
  return button;
});
const format = new Intl.NumberFormat('ar-SA');
const clockDigits = '٠١٢٣٤٥٦٧٨٩';
const num = (n) => format.format(n);
if($('sealTier'))for(let i=2;i<=30;i++){
  const o=document.createElement('option');o.value=String(i);o.textContent=num(i);$('sealTier').append(o);
}
const written = value => String(value).replace(/\d/g,d=>clockDigits[Number(d)]);
const remaining = () => game?.complete ? game.left_ms : game?.expired ? 0 : Math.max(0, deadline-performance.now());
function labelSound() {
  $('sound').textContent = enabled ? '🔊 المؤثرات' : '🔇 المؤثرات';
  $('sound').setAttribute('aria-pressed',String(enabled));
}
function unlock() {
  if (!enabled) return;
  try {
    audio ??= new (window.AudioContext||window.webkitAudioContext)();
    if (audio.state!=='running') return audio.resume().catch(()=>{});
  } catch {}
}
$('sound').onclick=()=>{
  enabled=!enabled;
  try { localStorage.arenaAudio=enabled?'on':'off'; } catch {}
  if (enabled) unlock();
  else {stopXOAudio();audio?.suspend().catch(()=>{});}
  labelSound();
};
labelSound();
function effect(kind) {
  if (!enabled||document.hidden||audio?.state!=='running') return;
  const notes = {
    correct:[[750,.12,0],[1020,.19,.11]], wrong:[[240,.14,0],[165,.22,.12]],
    enter:[[580,.12,0],[820,.13,.08]], tick:[[1040,.065,0]], end:[[510,.19,0],[390,.29,.24]],
  }[kind]||[];
  for (const [hz,duration,offset] of notes) {
    const t=audio.currentTime+offset, source=audio.createOscillator(), gain=audio.createGain();
    source.frequency.value=hz;
    gain.gain.setValueAtTime(.0001,t);
    gain.gain.exponentialRampToValueAtTime(kind==='tick'?.075:.14,t+.008);
    gain.gain.exponentialRampToValueAtTime(.0001,t+duration);
    source.connect(gain); gain.connect(audio.destination); source.onended=()=>{source.disconnect();gain.disconnect();};
    source.start(t); source.stop(t+duration);
  }
}
function renderClock() {
  if (!game||denied||screen!=='memory'||document.hidden) return;
  const ms=remaining(), seconds=Math.ceil(ms/1000);
  const urgent=!game.complete&&seconds<=10;
  if (seconds===displayed&&urgent===displayUrgent) return;
  const old=displayed;
  if (!game.complete&&seconds===0&&busy) return;
  displayed=seconds;
  displayUrgent=urgent;
  $('clock').textContent=written(Math.floor(seconds/60)+':'+String(seconds%60).padStart(2,'0'));
  $('clock').classList.toggle('urgent',urgent);
  $('progress').classList.toggle('urgent',urgent);
  $('progress').value=ms/1000;
  if (!game.complete&&old!==undefined&&old>seconds&&urgent) effect(seconds===0?'end':'tick');
  if (!game.complete&&seconds===0) {
    $('result').textContent='⏰ انتهى الوقت. اضغط «جولة جديدة» للمحاولة مرة ثانية.';
    for(const cell of cells) cell.disabled=true;
  }
}
setInterval(renderClock,125);
tg?.ready?.();
tg?.expand?.();

function paintPlayerCount(id,count){
  const badge=$(id);
  if(!badge||!Number.isInteger(count)||count<0)return;
  badge.hidden=false;
  badge.textContent='عدد اللاعبين: '+num(count);
}
function paintFarmShare(url){
  const link=$('shareFarmFromLobby');
  if(!link)return;
  if(typeof url!=='string'||!/^https:\/\/t\.me\/[A-Za-z0-9_]+(?:\?start=lounge_f_|\/[A-Za-z0-9_]+\?startapp=f_)[0-9]+_[a-f0-9]{32}$/.test(url)){
    link.hidden=true;link.removeAttribute('href');return;
  }
  link.href='https://t.me/share/url?url='+encodeURIComponent(url)+'&text='+encodeURIComponent('🌾 افتح مزرعتك بحسابك في تيليجرام.');
  link.hidden=false;
}
function notice(s) { $('status').textContent = s; }
function render() {
  $('lobby').hidden = denied || screen !== 'lobby';
  $('memory').hidden = denied || screen !== 'memory' || !game;
  drawXO();
  document.querySelectorAll('[data-game]').forEach(b => { b.disabled = busy; });
  if (!game) return;
  paintPlayerCount('gamePlayerCount',game.playerCount);
  $('stats').textContent = 'المحاولات: ' + num(game.moves) + (game.best ? ' · أفضل نتيجة: ' + num(game.best) : '');
  const expired=!game.complete&&remaining()<=0;
  $('result').textContent = game.complete ? '🎉 طابقت كل البطاقات!' : expired ? '⏰ انتهى الوقت. اضغط «جولة جديدة» للمحاولة مرة ثانية.' : game.wait ? 'البطاقتان غير متطابقتين.' : '';
  cells.forEach((b, i) => {
    const label = game.cells[i];
    b.textContent = label || '؟';
    b.setAttribute('aria-label', 'بطاقة ' + num(i+1) + (label ? ': ' + label : ' مخفية'));
    b.disabled = busy || denied || expired || game.complete || !!label || !!game.wait;
    b.classList.toggle('solved', game.solved.includes(i));
    b.classList.toggle('mismatch', !!label&&!!game.wait&&!game.solved.includes(i));
  });
  renderClock();
}
async function request(action='state', data={}) {
  if (busy || document.hidden || !tg?.initData || !group || screen==='xo') return;
  busy = true; navigationAction=action;
  render();
  clearTimeout(coverTimer);
  try {
    const response = await fetch('/api/lounge', {
      method:'POST', credentials:'omit', cache:'no-store',
      headers:{'Content-Type':'application/json','X-Telegram-Init-Data':tg.initData},
      body:JSON.stringify({group,action,page:pageId,...data}),
      signal:AbortSignal.timeout?.(8000),
    });
    const value = await response.json();
    if (!response.ok) {
      if(action==="join_code"){notice(value.error||"انتهت الدعوة.");return;}
      denied = true; game = null; screen = 'lobby';
      $('retry').hidden = false;
      notice(value.error || 'الصالة غير متاحة الآن.');
      return;
    }
    denied = false; $('retry').hidden = true;
    if(action==='state')paintFarmShare(value.farmShare);
    const users=$('uniqueGameUsers');
    if(users&&Number.isInteger(value.uniqueGameUsers)&&value.uniqueGameUsers>=0){
      users.hidden=false;
      users.textContent='إجمالي مستخدمي الألعاب: '+num(value.uniqueGameUsers);
    }
    if(typeof value.hazzerInvite==="string"&&/^https:\/\/t\.me\/[A-Za-z0-9_]+\?start=hz_[a-f0-9]{20}$/.test(value.hazzerInvite)){
      notice('أُرسلت دعوة حزّر مع شرح اللعبة إلى القروب. افتحها للانضمام.');
      const link=document.createElement('a');link.href=value.hazzerInvite;link.textContent=' فتح اللعبة في تيليجرام';link.target='_blank';link.rel='noopener noreferrer';
      $('status').append(link);
      return;
    }
    if(value.xoPractice&&solo){startXO();return;}
    if(value.sealLeaderboard){
      const b=$('sealStandings'), data=value.sealLeaderboard;
      b.replaceChildren(); b.hidden=false;
      const title=document.createElement('p');title.textContent='ترتيب هروب الفقمة'+(data.mine?' · رصيدك '+num(data.mine.points):'');b.append(title);
      if(data.rows?.length){
        const list=document.createElement('ol');
        for(const row of data.rows){
          const item=document.createElement('li');item.textContent=row.name+' · '+num(row.points)+' نقطة · '+row.title;list.append(item);
        }
        b.append(list);
      }else {const empty=document.createElement('p');empty.textContent='ما فيه نتائج مسجلة للحين.';b.append(empty)}
      notice('');return;
    }
    if(value.sealRoom&&/^[a-f0-9]{24}$/.test(value.sealRoom)){location.assign('/seal/?group='+encodeURIComponent(group)+'&room='+value.sealRoom+telegramHash());return;}
    if(value.farm){location.assign("/farm/?group="+encodeURIComponent(group));return;}
    if (value.arena) {
      notice(value.joinedByCode?'جارٍ فتح الجلسة…':value.practice?'بدأت الجولة الفردية.':value.game==='bank'?'جارٍ فتح بنك الأسئلة…':'أُرسلت الدعوة في القروب.');
      location.assign((value.game==='colors'?'/colors/':value.game==='pool'?'/pool/':value.game==='carrom'?'/carrom/':value.game==='ludo'?'/ludo/':value.game==='bank'?'/bank/':'/arena/')+'?room='+encodeURIComponent(value.arena)+(value.game==='ludo'?telegramHash():''));
      return;
    }
    if (action === 'memory_flip'&&screen!=='memory')return;
    if (action === 'memory_start') screen = 'memory';
    const lastRound=game?.round;
    game = value.memory;
    if (game) {
      const stamp=performance.now()+game.left_ms;
      if (lastRound!==game.round) { deadline=stamp; displayed=undefined; }
      else deadline=Math.min(deadline,stamp);
      if (action==='memory_flip'&&screen==='memory'&&!game.expired&&value.feedback) effect(value.feedback);
    }
    if (!game) screen = 'lobby';
    notice('');
    if (game?.wait && screen === 'memory') coverTimer = setTimeout(() => request(), game.wait+40);
  } catch {
    denied = true; $('retry').hidden = false;
    notice('تعذّر تحديث صالة الألعاب. جرّب مرة ثانية.');
  } finally {
    busy = false; navigationAction=null;
    render();
  }
}
document.querySelectorAll('[data-game]').forEach(b => b.onclick = () => {
  if (busy||denied) return;
  if(b.dataset.game==='seal_open'&&solo){location.assign('/seal/'+telegramHash());return;}
  Promise.resolve(unlock()).then(()=>effect('enter'));
  request(b.dataset.game,b.dataset.game==='seal_create'?{stage:Number($('sealTier')?.value)||1}:b.dataset.size?{size:Number(b.dataset.size)}:{});
});
document.querySelectorAll('[data-filter]').forEach(b => b.onclick = () => {
  document.querySelectorAll('[data-filter]').forEach(f => f.setAttribute('aria-pressed', String(f === b)));
  document.querySelectorAll('[data-kind]').forEach(c => { c.hidden = b.dataset.filter !== 'all' && c.dataset.kind !== b.dataset.filter; });
});
function closeMemory(){
 const round=game?.round;
 game=null;screen='lobby';clearTimeout(coverTimer);
 if(round&&tg?.initData&&group)fetch('/api/lounge',{
  method:'POST',keepalive:true,credentials:'omit',cache:'no-store',
  headers:{'Content-Type':'application/json','X-Telegram-Init-Data':tg.initData},
  body:JSON.stringify({group,action:'memory_close',page:pageId,round})
 }).catch(()=>{});
}
$('back').onclick = () => { closeMemory(); render(); };
window.addEventListener('pagehide',event=>{if(!event.persisted&&screen==='memory')closeMemory();});
$('retry').onclick = () => request();
$('joinCodeForm').onsubmit=e=>{
 e.preventDefault();
 const code=$('joinCode').value.trim().toUpperCase();
 if(!/^[23456789ABCDEFGHJKLMNPQRSTUVWXYZ]{8}$/.test(code)){notice('أدخل كود الجلسة من ٨ رموز.');return}
 void request('join_code',{code});
};
document.addEventListener('visibilitychange', () => {
  if (document.hidden) { displayed=undefined; audio?.suspend().catch(()=>{}); }
  else { if(screen==='memory')unlock(); request(); }
});
if (!tg?.initData || !group) {
  notice(solo?'افتح الألعاب التفاعلية من خاص البوت في تيليجرام.':'افتح الصالة من /games داخل قروبك في تيليجرام.');
} else {
  denied = true;
  request();
  setInterval(() => { if (!denied) request(); }, 6500);
}

window.AppsNavigation?.beforeLeave(()=>{
 if(busy&&navigationAction!=='state'){notice('لحظة، انتظر اكتمال الطلب قبل الرجوع.');return false}
 if(screen==='xo'&&!xoWinner()&&!xoCells.every(Boolean))
  return window.AppsNavigation.confirm('الرجوع الآن يُنهي جولة إكس أو الحالية. تريد المتابعة؟');
 if(screen==='memory'&&game&&!game.complete&&!game.expired&&remaining()>0)
  return window.AppsNavigation.confirm('الرجوع الآن يُنهي جولة الذاكرة الحالية. تريد المتابعة؟');
 return true;
});
