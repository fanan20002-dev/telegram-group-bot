'use strict';
window.ArcadeInvite=(()=>{
 const panel=document.getElementById('roundInvite'),codePattern=/^[23456789ABCDEFGHJKLMNPQRSTUVWXYZ]{8}$/;
 const format=new Intl.NumberFormat('ar-SA',{useGrouping:false,minimumIntegerDigits:2});
 let shown='',deadline=null,timer=null,clock=null,label=null,link=null,buttons=[],detail=null;
 function make(tag,text){
  const node=document.createElement(tag);if(text!==undefined)node.textContent=text;return node;
 }
 function copy(text,button,status){
  if(navigator.clipboard?.writeText){
   navigator.clipboard.writeText(text).then(()=>{status.textContent='تم نسخ الرابط';}).catch(()=>manual(button,status));
  }else manual(button,status);
 }
 function manual(button,status){
  if(!link||expired())return;
  link.focus();link.select();link.setSelectionRange?.(0,link.value.length);
  try{if(document.execCommand('copy')){button.focus();status.textContent='تم نسخ الرابط';return}}catch{}
  status.textContent='الرابط محدد، انسخه من قائمة الجهاز.';
 }
 function trusted(invite){
  if(typeof invite?.code!=='string'||!codePattern.test(invite.code)||typeof invite.url!=='string')return '';
  const expected='?start=arena_j'+invite.code;
  try{
   const u=new URL(invite.url);
   const throughBot=/^\/[a-zA-Z0-9_]+$/.test(u.pathname)&&u.search===expected;
   const miniApp=/^\/[a-zA-Z0-9_]+\/[a-zA-Z0-9_]+$/.test(u.pathname)&&u.search==='?startapp=j_'+invite.code;
   return u.origin==='https://t.me'&&!u.username&&!u.password&&!u.hash&&(throughBot||miniApp)?u.href:'';
  }catch{return ''}
 }
 function duration(invite){
  if(invite.waiting!==true)return null;
  const raw=invite.left;
  return Number.isFinite(raw)?Math.max(0,Math.min(240,raw)):null;
 }
 function expired(){return deadline!==null&&deadline<=performance.now()}
 function tick(){
  const done=expired();
  if(clock){
   clock.hidden=deadline===null;
   if(deadline!==null){
    const left=Math.max(0,Math.ceil((deadline-performance.now())/1000));
    clock.textContent=format.format(Math.floor(left/60))+':'+format.format(left%60);
    clock.classList.toggle('invite-urgent',left<=15);
   }
  }
  if(link)link.disabled=done;
  for(const b of buttons)b.disabled=done;
  if(done&&label)label.textContent='انتهت مهلة الدعوة';
  else if(label)label.textContent=shown.startsWith('used')?'الدعوة قيد الاستخدام':'رابط الانضمام للمباراة';
  if(detail)detail.hidden=done;
  if(done&&timer!==null){clearInterval(timer);timer=null}
 }
 function share(url,button,status){
  if(expired())return;
  const tg=window.Telegram?.WebApp;
  if(tg?.openTelegramLink){
   try{tg.openTelegramLink('https://t.me/share/url?url='+encodeURIComponent(url)+'&text='+encodeURIComponent('انضم إلى المباراة من هذا الرابط'));return}catch{}
  }
  if(navigator.share){
   navigator.share({url}).catch(e=>{if(e?.name!=='AbortError'&&!expired())copy(url,button,status)});
  }else copy(url,button,status)
 }
 function show(invite){
  if(!panel)return false;
  const url=trusted(invite), used=invite?.used===true, waiting=invite?.waiting===true;
  const left=invite?duration(invite):null;
  const key=used?'used/'+waiting:url?url+'/'+waiting:'';
  if(key!==shown){
   shown=key;panel.hidden=!key;panel.replaceChildren();
   if(timer!==null)clearInterval(timer);
   timer=null;buttons=[];clock=null;label=null;link=null;detail=null;
   if(key){
    const header=make('div');header.className='invite-header';
    label=make('strong');header.append(label);
    clock=make('time');clock.setAttribute('role','timer');clock.setAttribute('aria-label','الوقت المتبقي للانضمام');clock.dir='ltr';header.append(clock);
    panel.append(header);
    if(used)panel.append(make('small','انتظر دخول اللاعب قبل مشاركة دعوة أخرى.'));
    else{
     link=make('input');link.type='url';link.value=url;link.readOnly=true;link.dir='ltr';link.setAttribute('aria-label','رابط الانضمام المباشر');panel.append(link);
     detail=make('small',waiting?'شارك الرابط مع اللاعبين للانضمام قبل انتهاء المهلة.':'شارك الرابط للانضمام إلى المباراة الجارية إذا كان الدخول متاحًا.');panel.append(detail);
     const row=make('div');row.className='invite-buttons';
     const status=make('small');status.setAttribute('role','status');
     const copyButton=make('button','نسخ رابط الانضمام');copyButton.type='button';copyButton.onclick=()=>{if(!expired())copy(url,copyButton,status)};
     const shareButton=make('button','مشاركة الرابط');shareButton.type='button';shareButton.onclick=()=>share(url,shareButton,status);
     buttons=[copyButton,shareButton];row.append(...buttons);panel.append(row,status);
    }
   }
  }
  deadline=key&&left!==null?performance.now()+left*1000:null;
  if(timer!==null&&deadline===null){clearInterval(timer);timer=null}
  if(!key)return false;
  tick();
  if(deadline!==null&&!expired()&&timer===null)timer=setInterval(tick,250);
  return true;
 }
 document.addEventListener?.('visibilitychange',()=>{if(!document.hidden&&shown)tick()});
 return {show};
})();
