'use strict';
const tg = window.Telegram?.WebApp;
const pageId=window.crypto?.randomUUID?.()??(Date.now().toString(36)+Math.random().toString(36).slice(2)+Math.random().toString(36).slice(2));
const group = new URLSearchParams(location.search).get('group');
const $ = (id) => document.getElementById(id);
let game = null, screen = 'lobby', busy = false, denied = false, coverTimer;
let deadline = 0, displayed, displayUrgent, audio, enabled = true;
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
  else audio?.suspend().catch(()=>{});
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
  if (busy || document.hidden || !tg?.initData || !group) return;
  busy = true;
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
    if(value.playerCounts){
      for(const kind of ['farm','xo','million','pool','carrom','memory','color_control','question_bank'])
        paintPlayerCount('count-'+kind,value.playerCounts[kind]);
    }
    if(value.farm){location.assign("/farm/?group="+encodeURIComponent(group));return;}
    if (value.arena) {
      notice(value.joinedByCode?'جارٍ فتح الجلسة…':value.practice?'بدأت الجولة الفردية.':value.game==='bank'?'جارٍ فتح بنك الأسئلة…':'أُرسلت الدعوة في القروب.');
      location.assign((value.game==='colors'?'/colors/':value.game==='pool'?'/pool/':value.game==='carrom'?'/carrom/':value.game==='bank'?'/bank/':'/arena/')+'?room='+encodeURIComponent(value.arena));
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
    busy = false;
    render();
  }
}
document.querySelectorAll('[data-game]').forEach(b => b.onclick = () => {
  if (busy||denied) return;
  Promise.resolve(unlock()).then(()=>effect('enter'));
  request(b.dataset.game,b.dataset.size?{size:Number(b.dataset.size)}:{});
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
  notice('افتح الصالة من /games داخل قروبك في تيليجرام.');
} else {
  denied = true;
  request();
  setInterval(() => { if (!denied) request(); }, 6500);
}
