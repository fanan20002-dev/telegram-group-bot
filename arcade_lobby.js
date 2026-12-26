'use strict';
const tg = window.Telegram?.WebApp;
const group = new URLSearchParams(location.search).get('group');
const $ = (id) => document.getElementById(id);
let game = null, screen = 'lobby', busy = false, denied = false, coverTimer;
const board = $('board');
const cells = Array.from({length:12}, (_, i) => {
  const button = document.createElement('button');
  button.type = 'button';
  button.onclick = () => { if (game && !game.wait) request('memory_flip', {cell:i, revision:game.revision}); };
  board.append(button);
  return button;
});
const num = (n) => new Intl.NumberFormat('ar-SA').format(n);
tg?.ready?.();
tg?.expand?.();

function notice(s) { $('status').textContent = s; }
function render() {
  $('lobby').hidden = denied || screen !== 'lobby';
  $('memory').hidden = denied || screen !== 'memory' || !game;
  document.querySelectorAll('[data-game]').forEach(b => { b.disabled = busy; });
  if (!game) return;
  $('stats').textContent = 'المحاولات: ' + num(game.moves) + (game.best ? ' · أفضل نتيجة: ' + num(game.best) : '');
  $('result').textContent = game.complete ? '🎉 طابقت كل البطاقات!' : '';
  cells.forEach((b, i) => {
    const label = game.cells[i];
    b.textContent = label || '؟';
    b.setAttribute('aria-label', 'بطاقة ' + num(i+1) + (label ? ': ' + label : ' مخفية'));
    b.disabled = busy || denied || !!label || !!game.wait;
    b.classList.toggle('solved', game.solved.includes(i));
  });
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
      body:JSON.stringify({group,action,...data}),
    });
    const value = await response.json();
    if (!response.ok) {
      denied = true; game = null; screen = 'lobby';
      $('retry').hidden = false;
      notice(value.error || 'الصالة غير متاحة الآن.');
      return;
    }
    denied = false; $('retry').hidden = true;
    if (value.arena) {
      notice('أُرسلت الدعوة في القروب.');
      location.assign('/arena/?room='+encodeURIComponent(value.arena));
      return;
    }
    if (action === 'memory_start') screen = 'memory';
    game = value.memory;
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
document.querySelectorAll('[data-game]').forEach(b => b.onclick = () => request(b.dataset.game));
document.querySelectorAll('[data-filter]').forEach(b => b.onclick = () => {
  document.querySelectorAll('[data-filter]').forEach(f => f.setAttribute('aria-pressed', String(f === b)));
  document.querySelectorAll('[data-kind]').forEach(c => { c.hidden = b.dataset.filter !== 'all' && c.dataset.kind !== b.dataset.filter; });
});
$('back').onclick = () => { screen = 'lobby'; render(); };
$('retry').onclick = () => request();
document.addEventListener('visibilitychange', () => { if (!document.hidden) request(); });
if (!tg?.initData || !group) {
  notice('افتح الصالة من /games داخل قروبك في تيليجرام.');
} else {
  denied = true;
  request();
  setInterval(() => { if (!denied) request(); }, 6500);
}
