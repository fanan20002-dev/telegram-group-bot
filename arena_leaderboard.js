(function(){
 'use strict';
 const button=document.querySelector('[data-group-leaderboard]');
 if(!button)return;
 const dialog=document.createElement('dialog');
 dialog.className='game-leaderboard';
 dialog.setAttribute('aria-labelledby','game-leaderboard-title');
 const el=(tag,text)=>{const item=document.createElement(tag);if(text!==undefined)item.textContent=text;return item};
 const header=el('header'), title=el('h2','ترتيب اللعبة'), close=el('button','إغلاق');
 title.id='game-leaderboard-title';close.type='button';close.autofocus=true;
 const help=el('p','الفوز: +٣ نقاط · الخسارة أو الانسحاب: −١ نقطة');
 const own=el('p'),status=el('p'),list=el('ol');
 status.setAttribute('role','status');own.className='leaderboard-mine';
 header.append(title,close);dialog.append(header,help,own,status,list);document.body.append(dialog);
 const format=new Intl.NumberFormat('ar-SA'), num=n=>format.format(Number.isFinite(n)?n:0);
 let room=null, request=null;
 function show(state,id){
  const next=state?.groupLeaderboard===true&&!state.privateSolo&&typeof id==='string'&&/^[A-Za-z0-9_-]{12,64}$/.test(id)?id:null;
  if(next!==room&&dialog.open)dialog.close();
  room=next;button.hidden=!next;
 }
 close.onclick=()=>dialog.close();
 dialog.addEventListener('close',()=>{
  request?.abort();request=null;
  if(room&&!button.hidden)button.focus();
 });
 button.onclick=async()=>{
  const initData=window.Telegram?.WebApp?.initData;
  if(!room||!initData||dialog.open)return;
  own.textContent='';list.replaceChildren();status.textContent='جارٍ تحميل الترتيب…';
  dialog.showModal();
  request?.abort();
  const controller=new AbortController(), current=room;
  request=controller;
  const timeout=setTimeout(()=>controller.abort(),9000);
  try{
   const response=await fetch('/api/arena',{method:'POST',credentials:'omit',cache:'no-store',signal:controller.signal,
    headers:{'Content-Type':'application/json','X-Telegram-Init-Data':initData},body:JSON.stringify({room:current,action:'leaderboard'})});
   if(!response.ok)throw Error();
   const board=await response.json();
   if(!dialog.open||current!==room||controller!==request)return;
   if(board.mine)own.textContent='رصيدك: '+num(board.mine.points)+' نقطة'+(board.mine.title?' · '+board.mine.title:'');
   const rows=Array.isArray(board.rows)?board.rows.slice(0,100):[];
   status.textContent=rows.length?'':'لا يوجد ترتيب لهذه اللعبة حتى الآن.';
   for(const row of rows){
    const entry=el('li'), identity=el('div'), name=el('strong',String(row.name||'لاعب'));
    identity.append(name);
    if(row.title)identity.append(el('small',String(row.title)));
    const stats=el('div'); stats.append(el('strong',num(row.points)+' نقطة'),el('small',num(row.wins)+' فوز'));
    entry.append(identity,stats);list.append(entry);
   }
  }catch{
   if(dialog.open&&room===current&&request===controller)status.textContent='تعذّر تحميل الترتيب. أغلق النافذة وحاول مرة ثانية.';
  }finally{clearTimeout(timeout);if(request===controller)request=null;}
 };
 window.GameLeaderboard={show};
})();
