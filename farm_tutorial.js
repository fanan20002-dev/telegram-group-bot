'use strict';
window.FarmTutorial=(()=>{
 const $=id=>document.getElementById(id);
 const dialog=$('farmTutorial'),launcher=$('farmTutorialOpen');
 if(!dialog||!launcher)return {onState(){}};
 const title=$('farmTutorialTitle'),copy=$('farmTutorialText'),stepInfo=$('farmTutorialStep');
 const next=$('farmTutorialNext'),back=$('farmTutorialBack'),skip=$('farmTutorialSkip'),tryStep=$('farmTutorialTry');
 const guide=[
  ['ازرع واحصد','من تبويب «المزرعة»، اختر قطعة فاضية وازرع فيها قمح أو طماطم. إذا خلص العدّاد، اضغط «احصد» عشان يروح المحصول للمخزن.','world'],
  ['علف الحيوانات','من تبويب «الحيوانات»، اجمع الإنتاج إذا جهز، وقدّم العلف لبدء دفعة جديدة. خلّ مساحة في المخزن قبل التجميع.','animals'],
  ['أمّن القطيع قبل الليل','الليل من ٩ مساءً إلى ١ صباحًا بتوقيت السعودية. قبل الليل اضغط «إدخال القطيع» ثم «إغلاق باب الحظيرة». فوق الخريطة عدّاد يبيّن لك متى يتبدّل الوقت.','world'],
  ['بع المحصول وكبّر مزرعتك','من «السوق» تقدر تبيع الفائض وتشتري بذور وعلف. طوّر الأرض والمخزن والحظيرة من تبويب «البناء» إذا احتجت مساحة أكبر.','market'],
  ['هدية الحصاد الأول','احصد محصولًا فعليًا في مزرعتك، وبلّغ مرحلة «الحصاد الأول» عند وصول رصيدك إلى ١٬٥٠٠ عملة خلال أول ٣٠ يومًا من فتح أول مزرعة. هديتك ٦٬٠٠٠ عملة افتراضية، مرة واحدة للحساب. بعد هالخطوة ينتهي التوجيه، وتقدر تكمل اللعب بطريقتك.'],
 ];
 let serial=null,page=-1,priorFocus=null,resumePage=null;
 const seen=new Set();
 function key(){return 'farmTutorial:v1:'+serial;}
 function isSeen(){
  if(seen.has(serial))return true;
  try{return localStorage.getItem(key())==='seen'}catch{return false}
 }
 function remember(){
  if(!serial)return;
  seen.add(serial);
  try{localStorage.setItem(key(),'seen')}catch{}
 }
 function render(){
  const welcome=page<0;
  const [heading,body,tab]=welcome?['حيّاك في مزرعتك!','أنا مساعدك بالبداية. أوريك وش تسوّي في كل خطوة من المرحلة الأولى، وبعدها أوقف التوجيه. تبي أساعدك أو تفضّل تستكشف بنفسك؟']:guide[page];
  tryStep.hidden=!tab;
  title.textContent=heading;
  copy.textContent=body;
  stepInfo.textContent=welcome?'🌱 دليل البداية':'🌱 دليل البداية · '+(page+1).toLocaleString('ar-SA')+' من '+guide.length.toLocaleString('ar-SA');
  next.textContent=welcome?'ابدأ التوجيه':page===guide.length-1?'ابدأ اللعب':'التالي';
  back.hidden=page<=0;
  skip.textContent=welcome?'تخطّي':'إغلاق التوجيه';
 }
 function open(first){
  if(!serial||dialog.open||$('modal')?.open)return;
  priorFocus=document.activeElement;
  page=first?-1:resumePage??0;
  render();
  if(typeof dialog.showModal==='function')dialog.showModal();
  else dialog.setAttribute('open','');
  next.focus?.({preventScroll:true});
 }
 function close(){
  remember();
  if(typeof dialog.close==='function')dialog.close();
  else dialog.removeAttribute('open');
  (priorFocus&&priorFocus!==document.body?priorFocus:launcher)?.focus?.({preventScroll:true});
 }
 function finish(){
  resumePage=null;
  launcher.textContent='🌱 دليل البداية';
  close();
 }
 function onState(state){
  const id=String(state?.me?.serial??'');
  if(!/^\d{4}$/.test(id))return;
  if(serial!==id){
   serial=id;
   resumePage=null;
   launcher.textContent='🌱 دليل البداية';
  }
  launcher.hidden=false;
  if(!isSeen())open(true);
 }
 next.onclick=()=>{
  if(page>=guide.length-1){finish();return;}
  if(page<0)remember();
  page++;
  render();
 };
 tryStep.onclick=()=>{
  const tab=guide[page]?.[2];
  const target=tab&&document.querySelector('#tabs [data-tab="'+tab+'"]');
  if(!target)return;
  resumePage=page;
  launcher.textContent='🌱 كمّل التوجيه';
  close();
  target.click();
  target.focus?.({preventScroll:true});
 };
 back.onclick=()=>{if(page>0){page--;render();}};
 skip.onclick=finish;
 launcher.onclick=()=>open(false);
 dialog.addEventListener('cancel',event=>{event.preventDefault();finish();});
 return {onState};
})();
