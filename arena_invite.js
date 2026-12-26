'use strict';
window.ArcadeInvite=(()=>{
 const panel=document.getElementById('roundInvite');
 let shown='';
 function make(tag,text){
  const node=document.createElement(tag);if(text!==undefined)node.textContent=text;return node;
 }
 function copy(text,button,status){
  if(navigator.clipboard?.writeText){
   navigator.clipboard.writeText(text).then(()=>{status.textContent='تم النسخ';}).catch(()=>manual(text,button,status));
  }else manual(text,button,status);
 }
 function manual(text,button,status){
  const input=make('input');input.value=text;input.readOnly=true;input.dir='ltr';
  panel.append(input);input.focus();input.select();input.setSelectionRange(0,text.length);
  try{if(document.execCommand('copy')){input.remove();button.focus();status.textContent='تم النسخ';return}}catch{}
  status.textContent='حدّد النص المنسوخ يدويًا.';
 }
 return {show(invite){
  if(!panel)return;
  const q=invite?.used?'used':invite?.code||'';
  if(q===shown)return;
  shown=q;panel.hidden=!q;panel.replaceChildren();
  if(!q)return;
  panel.append(make('strong',invite.used?'استُخدمت دعوة الجلسة':'دعوة خاصة للاعب واحد'));
  if(invite.used)return;
  if(!/^[23456789ABCDEFGHJKLMNPQRSTUVWXYZ]{8}$/.test(invite.code)||!/^https:\/\/t\.me\/[a-zA-Z0-9_]+\?start=arena_j[23456789ABCDEFGHJKLMNPQRSTUVWXYZ]{8}$/.test(invite.url)){panel.hidden=true;return}
  const code=make('output',invite.code);code.dir='ltr';code.className='invite-code';
  const btns=make('div');btns.className='invite-buttons';
  const status=make('small');status.setAttribute('role','status');
  for(const [label,value] of [['نسخ الكود',invite.code],['نسخ الرابط',invite.url]]){
   const button=make('button',label);button.type='button';button.onclick=()=>copy(value,button,status);btns.append(button);
  }
  const share=make('button','مشاركة الدعوة');share.type='button';
  share.onclick=()=>{const text='كود الجلسة: '+invite.code+'\n'+invite.url;
   if(navigator.share)navigator.share({text}).catch(()=>copy(text,share,status));else copy(text,share,status);
  };btns.append(share);
  panel.append(code,btns,make('small','شاركها مع من تريد. تُحجز لأول لاعب وتنتهي عند نهاية الجولة.'),status);
 }};
})();
