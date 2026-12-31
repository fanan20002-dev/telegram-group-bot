'use strict';
const $=id=>document.getElementById(id),tg=window.Telegram?.WebApp,ns='http://www.w3.org/2000/svg';
let room=new URL(location.href).searchParams.get('room'),state=null,terminal=false,busy=false,reading=false,epoch=0,timer,clockTimer,lastSig='',lastSeq=-1,chatSig='',chatOpen=false,voiceOpen=false,expiry=0;
const page=crypto.randomUUID?.()??Date.now().toString(36)+Math.random().toString(36).slice(2)+'ludo';
const colors=['#d62c3e','#159c65','#edb52a','#2679d3'],dark=['#76101f','#075337','#99600c','#103f89'],light=['#ffd1d3','#c5f2db','#fff1a9','#c5e3ff'];
const path=[[1,6],[2,6],[3,6],[4,6],[5,6],[6,5],[6,4],[6,3],[6,2],[6,1],[6,0],[7,0],[8,0],[8,1],[8,2],[8,3],[8,4],[8,5],[9,6],[10,6],[11,6],[12,6],[13,6],[14,6],[14,7],[14,8],[13,8],[12,8],[11,8],[10,8],[9,8],[8,9],[8,10],[8,11],[8,12],[8,13],[8,14],[7,14],[6,14],[6,13],[6,12],[6,11],[6,10],[6,9],[5,8],[4,8],[3,8],[2,8],[1,8],[0,8],[0,7],[0,6]];
const safe=new Set([0,8,13,21,26,34,39,47]),bases=[[0,0],[9,0],[9,9],[0,9]],lanes=[[[1,7],[2,7],[3,7],[4,7],[5,7],[6,7]],[[7,1],[7,2],[7,3],[7,4],[7,5],[7,6]],[[13,7],[12,7],[11,7],[10,7],[9,7],[8,7]],[[7,13],[7,12],[7,11],[7,10],[7,9],[7,8]]];
const board=$('board'),num=n=>Number(n).toLocaleString('ar-SA');
function svg(tag,attrs,parent=board){let el=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))el.setAttribute(k,String(v));parent.append(el);return el}
function cell(x,y,fill='#faf6e8'){svg('rect',{x:x*50,y:y*50,width:50,height:50,fill,stroke:'#a9a48e','stroke-width':1.5})}
function staticBoard(){
 const defs=svg('defs',{});colors.forEach((c,i)=>{
  const g=svg('radialGradient',{id:'token'+i,cx:'28%',cy:'22%',r:'76%'},defs);
  [[0,'#fff'],[.27,c],[.8,c],[1,dark[i]]].forEach(([offset,colour])=>svg('stop',{offset,'stop-color':colour},g));
  const base=svg('linearGradient',{id:'base'+i,x1:'0%',y1:'0%',x2:'100%',y2:'100%'},defs);
  [[0,light[i]],[.45,c],[1,dark[i]]].forEach(([offset,colour])=>svg('stop',{offset,'stop-color':colour},base));
 });
 for(let i=0;i<15;i++)for(let j=0;j<15;j++)cell(i,j);
 for(let i=0;i<4;i++){const [x,y]=bases[i];svg('rect',{x:x*50,y:y*50,width:300,height:300,fill:'url(#base'+i+')',stroke:dark[i],'stroke-width':5});svg('rect',{x:x*50+48,y:y*50+48,width:204,height:204,rx:27,fill:'#fff9ea',stroke:dark[i],'stroke-width':4});
  for(let j=0;j<4;j++){let [a,b]=baseCoord(i,j);svg('ellipse',{cx:a,cy:b+3,rx:27,ry:24,fill:dark[i],opacity:.45});svg('circle',{cx:a,cy:b,r:22,fill:light[i],stroke:dark[i],'stroke-width':3})}
  lanes[i].slice(0,5).forEach(([a,b])=>cell(a,b,colors[i]));let [a,b]=path[i*13];cell(a,b,colors[i]);
 }
 let pts=['300,300 375,375 300,450','300,300 450,300 375,375','450,300 450,450 375,375','300,450 375,375 450,450'];pts.forEach((p,i)=>svg('polygon',{points:p,fill:colors[i],stroke:'#fff','stroke-width':2}));
 for(const i of safe){let [x,y]=path[i];const t=svg('text',{x:x*50+25,y:y*50+34,'text-anchor':'middle','font-size':29,fill:i%13===0?'white':'#596575','font-weight':700});t.textContent='★'}
}
function baseCoord(s,i){const [x,y]=bases[s];return [x*50+100+(i%2)*100,y*50+100+Math.floor(i/2)*100]}
function where(s,p,i){if(p<0)return baseCoord(s,i);let xy=p>=51?lanes[s][Math.min(5,p-51)]:path[(s*13+p)%52];return [xy[0]*50+25,xy[1]*50+25]}
staticBoard();const tokenLayer=svg('g',{id:'tokens'});
function draw(s){
 const pieces=s?.board?.pieces||{0:[-1,-1,-1,-1],1:[-1,-1,-1,-1],2:[-1,-1,-1,-1],3:[-1,-1,-1,-1]};
 const available=new Set(s?.legal||[]),sig=JSON.stringify([pieces,s?.mySeat,[...available],s?.board?.forfeits]);
 if(lastSig===sig)return;lastSig=sig;tokenLayer.replaceChildren();
 const marks=[];Object.entries(pieces).forEach(([k,ps])=>ps.forEach((p,i)=>{let seat=+k;if(s?.board?.forfeits?.includes(seat))return;let [x,y]=where(seat,p,i);marks.push({seat,i,p,x,y,legal:seat===s?.mySeat&&available.has(i)})}));
 const by=new Map();marks.forEach(m=>{let key=m.x+','+m.y;let arr=by.get(key)||[];arr.push(m);by.set(key,arr)});
 for(const group of by.values()){group.forEach((m,j)=>{
  const n=group.length,shift=n>1?(j-(n-1)/2)*Math.min(17,45/n):0,scale=n>1?.78:1;
  let g=svg('g',{transform:'translate('+(m.x+shift)+' '+m.y+') scale('+scale+')',class:'token'+(m.legal?' legal':''),role:m.legal?'button':'img','aria-label':'قطعة '+(m.i+1),tabindex:m.legal?'0':'-1'},tokenLayer);
  if(m.legal)svg('circle',{r:23,fill:'#ffe68a',opacity:.95},g);
  svg('ellipse',{cx:1,cy:12,rx:19,ry:9,fill:'#241d1a',opacity:.45},g);
  svg('ellipse',{cx:0,cy:7,rx:17,ry:13,fill:dark[m.seat],stroke:'#0006','stroke-width':1.6},g);
  svg('ellipse',{cx:0,cy:3,rx:16,ry:11,fill:colors[m.seat]},g);
  svg('path',{d:'M -13 2 Q -9 -6 -9 -13 L 9 -13 Q 9 -6 13 2 Z',fill:'url(#token'+m.seat+')',stroke:dark[m.seat],'stroke-width':1},g);
  svg('circle',{cy:-14,r:10,fill:'url(#token'+m.seat+')',stroke:dark[m.seat],'stroke-width':1.4},g);
  svg('ellipse',{cx:-3,cy:-17,rx:3.4,ry:2.2,fill:'white',opacity:.7},g);
  if(m.legal){const click=()=>act('move',{piece:m.i});g.onclick=click;g.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();click()}}}
 })} 
}
let ctx=null,soundEnabled=true;
try{soundEnabled=localStorage.getItem('ludoSound')!=='off'}catch{}
function unlock(){if(!soundEnabled)return;try{const C=window.AudioContext||window.webkitAudioContext;ctx=ctx||new C();if(ctx.state!=='running')ctx.resume().catch(()=>{})}catch{}}
function effect(e){if(!soundEnabled||!ctx||ctx.state!=='running')return;try{
 let now=ctx.currentTime;let duration=e==='win'?.65:e==='roll'?.22:.13;
 let b=ctx.createBuffer(1,Math.floor(ctx.sampleRate*duration),ctx.sampleRate),d=b.getChannelData(0);
 for(let i=0;i<d.length;i++){let t=i/ctx.sampleRate,env=Math.exp(-t*(e==='win'?4:22));let pulses=e==='roll'?(0.65+0.35*Math.sin(t*160)):1;d[i]=(Math.random()*2-1)*env*pulses*.22}
 const src=ctx.createBufferSource(),filter=ctx.createBiquadFilter();filter.type='lowpass';filter.frequency.value=e==='win'?3500:1300;src.buffer=b;src.connect(filter);filter.connect(ctx.destination);src.start(now);
 }catch{}}
function soundButton(){$('sound').textContent=soundEnabled?'🔊 الصوت':'🔇 صامت';$('sound').setAttribute('aria-pressed',String(soundEnabled))}
$('sound').onclick=()=>{soundEnabled=!soundEnabled;try{localStorage.setItem('ludoSound',soundEnabled?'on':'off')}catch{}soundButton();if(soundEnabled)unlock();else ctx?.suspend().catch(()=>{})};soundButton();
function notice(t){$('notice').textContent=t||''}
function showRules(){try{$('rules').showModal()}catch{$('rules').setAttribute('open','')}}
$('rulesOpen').onclick=showRules;$('rulesClose').onclick=()=>$('rules').close();
function render(s){
 if(!s||!s.phase)return;state=s;draw(s);expiry=performance.now()+1000*(s.phase==='lobby'?s.left:s.turnLeft||0);
 $('lobby').hidden=s.phase!=='lobby';$('turnbar').hidden=s.phase!=='playing';$('playbar').hidden=s.phase!=='playing';$('result').hidden=s.phase!=='finished';
 $('modes').hidden=!s.host||s.privateSolo||s.count>1;$('computer').hidden=!s.host||s.count>1;$('cpuSize').parentElement.hidden=$('computer').hidden;$('cancel').hidden=!s.host;$('join').hidden=s.phase!=='lobby'||s.member||!s.entryOpen;
 $('seatCount').textContent=num(s.count)+' من '+num(s.capacity)+' لاعبين · '+num(s.left)+' ث';
 for(const b of $('modes').querySelectorAll('button'))b.setAttribute('aria-pressed',String(s.capacity===+b.dataset.size&&s.mode==='human'));
 window.ArcadeInvite?.show(s.invite);
 const rows=$('roster'),rs=JSON.stringify([s.roster,s.board?.turn]);if(rows.dataset.sig!==rs){rows.dataset.sig=rs;rows.replaceChildren();
 for(const r of s.roster||[]){const d=document.createElement('div');d.className='player'+(s.board?.turn===r.seat&&!r.forfeit?' current':'');const c=document.createElement('i');c.style.backgroundColor=colors[r.seat];const t=document.createElement('span');t.textContent=r.name+(r.mine?' · أنت':'');const k=document.createElement('small');k.textContent=r.forfeit?'منسحب':s.board?(s.board.pieces[r.seat]?.filter(x=>x===56).length||0)+'/4':'';d.append(c,t,k);rows.append(d)}}
 if(s.board){let w=s.board,my=s.mySeat===w.turn&&s.member&&!w.forfeits.includes(s.mySeat)&&s.phase==='playing',owner=s.roster.find(r=>r.seat===w.turn);
 $('turnName').textContent=my?'دورك الآن':('دور '+(owner?.name||'اللاعب'));$('roll').disabled=!my||w.die!==null||busy;$('rollText').textContent=w.die?'النرد: '+num(w.die):'ارم النرد';$('die').textContent='⚀⚁⚂⚃⚄⚅'[(w.die||w.lastDie||1)-1];
 const ps=$('pieceChoices');const ls=JSON.stringify(s.legal||[]);if(ps.dataset.sig!==ls){ps.dataset.sig=ls;ps.replaceChildren();for(const i of s.legal||[]){let b=document.createElement('button');b.textContent='قطعة '+num(i+1);b.onclick=()=>act('move',{piece:i});ps.append(b)}}
 if(lastSeq>=0&&w.seq>lastSeq){effect(w.event);if(w.event==='roll'||w.event==='no_move'||w.event==='three_sixes'){$('die').classList.remove('shake');void $('die').offsetWidth;$('die').classList.add('shake')}}
 lastSeq=w.seq;
 }
 const canChat=s.canChat===true&&s.phase==='playing';$('chatToggle').hidden=!canChat;$('chat').hidden=!canChat||!chatOpen;
 if(canChat&&Array.isArray(s.chat)){const j=JSON.stringify(s.chat);if(chatSig!==j){chatSig=j;const l=$('messages');l.replaceChildren();for(const m of s.chat){const d=document.createElement('div'),t=document.createElement('strong'),p=document.createElement('span');d.className='message'+(m.mine?' mine':'');t.textContent=m.name+(m.spectator?' · متفرج':'');p.textContent=m.text;d.append(t,p);l.append(d)}l.scrollTop=l.scrollHeight}}
 const hasVoice=!!s.voice&&s.member&&!s.spectator&&s.phase==='playing';$('voiceToggle').hidden=!hasVoice;$('voicePanel').hidden=!hasVoice||!voiceOpen;
 if(hasVoice&&s.voice.phase==='ring'&&!s.voice.outgoing){voiceOpen=true;$('voicePanel').hidden=false}
 window.CarromVoice?.render(hasVoice?s.voice:null);
 $('share').hidden=!s.shareUrl;$('entryToggle').hidden=!s.host||s.privateSolo;$('entryToggle').textContent=s.entryOpen?'قفل الدخول':'فتح الدخول';$('resign').hidden=!s.member||s.phase!=='playing'||s.board?.forfeits?.includes(s.mySeat);$('watchStatus').textContent=s.spectator?'👁️ مشاهدة فقط · '+num(s.spectatorCount)+' متفرج':'👥 '+num(s.spectatorCount)+' متفرج';
 if(s.result){$('resultTitle').textContent=s.result.won?'🏆 مبروك الفوز':s.result.name?'🏆 الفائز: '+s.result.name:'انتهت الجولة';$('resultBody').textContent=s.result.reason;$('replay').hidden=!s.canReplay}
 window.GameLeaderboard?.show(s,room);
 notice(s.note||'');
}
async function send(action,extra={},keepalive=false){
 if(!room||!tg?.initData)throw Error('افتح اللعبة من زر البوت.');
 const controller=new AbortController(),t=setTimeout(()=>controller.abort(),8000);
 try{const r=await fetch('/api/arena',{method:'POST',cache:'no-store',credentials:'omit',keepalive,signal:controller.signal,headers:{'Content-Type':'application/json','X-Telegram-Init-Data':tg.initData},body:JSON.stringify({room,action,page,rev:state?.rev,device:window.CarromVoice?.device,chatSeen:state?.chatVersion,...extra})});const v=await r.json();if(!r.ok){if(action==='state'&&[401,403,410].includes(r.status)){terminal=true;window.CarromVoice?.reset()}throw Error(v.error||'لم يتم التحديث.')}return v}finally{clearTimeout(t)}
}
function accept(v){if(v.phase&&state&&v.room===state.room&&v.rev<state.rev)return;if(v.go){room=v.go;lastSeq=-1;lastSig='';history.replaceState(null,'','?room='+encodeURIComponent(room)+location.hash);window.CarromVoice?.reset();render(v.state)}else if(v.phase)render(v)}
async function request(action,extra={},keepalive=false){const stamp=++epoch;const v=await send(action,extra,keepalive);if(stamp===epoch)accept(v);return v}
function schedule(ms=1100){clearTimeout(timer);if(!terminal&&!document.hidden)timer=setTimeout(read,ms)}
async function read(){if(busy||reading)return schedule();reading=true;let stamp=epoch;try{let v=await send('state');if(stamp===epoch&&!busy)accept(v)}catch(e){if(stamp===epoch)notice(e.message)}finally{reading=false;schedule(state?.spectator?1800:state?.phase==='lobby'?1500:1000)}}
async function act(action,extra={}){
 unlock();if(busy||terminal)return;if(action==='resign'&&!await window.AppsNavigation.confirm('هل تريد الانسحاب من لودو؟'))return;
 busy=true;clearTimeout(timer);try{await request(action,extra);return true}catch(e){notice(e.message);return false}finally{busy=false;if(state)$('roll').disabled=!(state.member&&state.mySeat===state.board?.turn&&state.board?.die===null&&state.phase==='playing');schedule()}
}
window.CarromVoice?.configure((a,b,k)=>request(a,b,k));
document.querySelectorAll('[data-action]').forEach(b=>b.onclick=()=>act(b.dataset.action,b.dataset.action==='computer'?{size:+$('cpuSize').value}:b.dataset.action==='human'?{size:+b.dataset.size}:{}));$('roll').onclick=()=>act('roll');
$('share').onclick=()=>{if(state?.shareUrl){let url='https://t.me/share/url?url='+encodeURIComponent(state.shareUrl);tg?.openTelegramLink?.(url)}};$('entryToggle').onclick=()=>act('set_entry',{open:!state.entryOpen});
$('chatToggle').onclick=()=>{chatOpen=!chatOpen;$('chat').hidden=!chatOpen;$('chatToggle').setAttribute('aria-expanded',String(chatOpen))};$('voiceToggle').onclick=()=>{voiceOpen=!voiceOpen;$('voicePanel').hidden=!voiceOpen;$('voiceToggle').setAttribute('aria-expanded',String(voiceOpen))};
$('messageForm').onsubmit=async e=>{e.preventDefault();let t=$('message').value.trim();if(t&&!busy){if(await act('chat',{text:t})&&$('message').value.trim()===t)$('message').value=''}};
clockTimer=setInterval(()=>{$('turnTime').textContent=num(Math.max(0,Math.ceil((expiry-performance.now())/1000)))+' ث'},500);
try{tg?.ready();tg?.expand();tg?.disableVerticalSwipes?.();tg?.requestFullscreen?.()}catch{}
document.addEventListener('pointerdown',()=>{if(ctx?.state!=='running')unlock()});document.addEventListener('visibilitychange',()=>{if(document.hidden){clearTimeout(timer);ctx?.suspend().catch(()=>{});window.CarromVoice?.leave()}else{schedule(0);if(ctx)unlock()}});
window.addEventListener('pagehide',()=>{clearTimeout(timer);window.CarromVoice?.leave()});
window.AppsNavigation?.beforeLeave(async()=>{if(busy){notice('لحظة، انتظر اكتمال الطلب قبل الرجوع.');return false}if(!state?.member||state.phase==='finished')return true;if(!await window.AppsNavigation.confirm('هل تريد مغادرة مباراة لودو؟'))return false;try{await request('close_page',{closeMatch:room},true);return true}catch{return false}});
draw(null);if(!tg?.initData||!room){terminal=true;notice('افتح اللعبة من زر البوت.')}else{read();let seen=false;try{seen=sessionStorage.getItem('ludoRulesSeen')==='1';sessionStorage.setItem('ludoRulesSeen','1')}catch{}if(!seen)showRules()}
