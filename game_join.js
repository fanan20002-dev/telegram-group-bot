'use strict';
(() => {
 const telegram=window.Telegram?.WebApp, status=document.getElementById('gameJoinStatus'), retry=document.getElementById('gameJoinRetry');
 const start=telegram?.initDataUnsafe?.start_param;
 const parts=typeof start==='string'?/^j_([23456789ABCDEFGHJKLMNPQRSTUVWXYZ]{8})$/.exec(start):null;
 const roomPath=/^\/(arena|pool|carrom|hockey|bank|colors)\/\?room=[A-Za-z0-9_-]{12,64}$/;
 let pending=false;
 try{telegram?.ready?.()}catch{}
 async function join(){
  if(pending)return;
  if(!parts||!telegram?.initData){
   status.textContent='الرابط غير صالح. افتح رابط المباراة من تيليجرام.';
   return;
  }
  pending=true;retry.hidden=true;status.textContent='جارٍ فتح المباراة…';
  try{
   const response=await fetch('/api/arena',{
    method:'POST',credentials:'omit',cache:'no-store',
    headers:{'Content-Type':'application/json','X-Telegram-Init-Data':telegram.initData},
    body:JSON.stringify({action:'invite_link',code:parts[1]}),
    signal:window.AbortSignal?.timeout?.(8000)
   });
   const result=await response.json();
   if(!response.ok){
    status.textContent=typeof result.error==='string'&&result.error.length<=300?result.error:'لا يمكن الانضمام بهذا الرابط.';
    retry.hidden=!(response.status===429||response.status>=500);
    return;
   }
   if(typeof result.path!=='string'||!roomPath.test(result.path)){
    status.textContent='تعذّر التحقق من وجهة المباراة.';
    return;
   }
   const hash=location.hash.startsWith('#tgWebApp')?location.hash:'';
   location.replace(result.path+hash);
  }catch{
   status.textContent='تعذّر الاتصال بالمباراة. جرّب مرة أخرى.';
   retry.hidden=false;
  }finally{pending=false}
 }
 retry.onclick=()=>void join();
 void join();
})();
