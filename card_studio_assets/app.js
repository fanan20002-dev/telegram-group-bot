'use strict';
const $=id=>document.getElementById(id);
const groups=[
 ['دعوات',['ضيافة نجد','ليلة عاجية','مائدة الورد','مذاق القهوة','ورق مطوي','موعد بسيط']],
 ['أفراح',['زهرة الفرح','وشاح حريري','وعد ذهبي','تحت الأقواس','ليل الزفاف','حكاية ورد']],
 ['تهاني',['حروف مبروك','تصفيق ورقي','بهجة عتيقة','بطاقة صور','فرحة بهدوء','لون الاحتفال']],
 ['شكر',['امتنان','ورقة مختومة','رسالة بنفسجية','أثر طيّب','شكر من القلب','طابع يدوي']],
 ['إعلانات المحلات',['افتتاح','ملصق حديث','منتج في الواجهة','عرض مميّز','هوية المحل','إصدار جديد']],
 ['إعلانات القروبات',['لوحة القروب','إشعار بسيط','خبر مميّز','ملتقى الأصدقاء','لوحة ورقية','رسالة للأعضاء']],
 ['فعاليات',['ليلة العرض','موعد المعرض','تجربة جديدة','انضمّ إلينا','المسرح المفتوح','برنامج اللقاء']],
 ['بطاقات عامة',['رسالة نظيفة','دفتر الصور','نافذة السماء','أثر القلم','إطار نجد','تحية صباح']]
];
const templates=groups.flatMap(([group,names],g)=>names.map((name,j)=>({id:g*6+j,group,name,layout:(j+g)%6,palette:(g*3+j*5)%24,bg:(g*19+j*13)%200})));
const formats={square:[1080,1080,'مربّع'],story:[1080,1920,'ستوري'],print:[1240,1754,'طباعة']};
const num=new Intl.NumberFormat('ar-SA');
const art=window.CardArt;
const defaultState={template:0,bg:0,palette:0,format:'square',font:'sans',headline:'دعوة للعشاء',subline:'يسعدنا حضوركم',detail:'يوم الجمعة\nالساعة ٨ مساءً',signature:'',url:'',photo:'',logo:'',fg:'',accent:''};
let state={...defaultState}, bgPage=0, draftId='', qrCache=['',null], decoded={photo:null,logo:null}, assetsGeneration=0;
const isBot=/^\/cards(?:\/|$)/.test(location.pathname)&&location.hostname.endsWith('onrender.com');
if(isBot)$('environment').textContent='التطبيقات التفاعلية';
const element=(tag,text,cls)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e};
function btn(text,fn,cls){const b=element('button',text,cls);b.type='button';b.onclick=fn;return b}
const report=t=>{$('status').textContent=t};
function colors(p,s){return {...p,fg:s.fg||p.fg,accent:s.accent||p.accent}}
function round(c,x,y,w,h,r){c.beginPath();c.roundRect(x,y,w,h,Math.min(r,w/2,h/2))}
function ink(c,col){c.fillStyle=col}
function rect(c,x,y,w,h,fill,r=0){round(c,x,y,w,h,r);ink(c,fill);c.fill()}
function line(c,x1,y1,x2,y2,col,w=1){c.strokeStyle=col;c.lineWidth=w;c.beginPath();c.moveTo(x1,y1);c.lineTo(x2,y2);c.stroke()}
function outline(c,x,y,w,h,col,l=2,r=0){round(c,x,y,w,h,r);c.strokeStyle=col;c.lineWidth=l;c.stroke()}
function luminance(hex){
 if(!/^#[0-9a-f]{6}$/i.test(hex||''))return 0;
 const v=[1,3,5].map(i=>parseInt(hex.slice(i,i+2),16)/255).map(n=>n<=.04045?n/12.92:((n+.055)/1.055)**2.4);
 return v[0]*.2126+v[1]*.7152+v[2]*.0722;
}
function panel(p,light=false){return light||luminance(p.bg)>.32?'#fffdf5':'#142820'}
function textInk(color,bg){const a=luminance(color),b=luminance(bg);return (Math.max(a,b)+.05)/(Math.min(a,b)+.05)>=4?color:b>.37?'#182e23':'#fff6e1'}
function font(s,weight,size){
 const name=weight>=700?(s.font==='serif'?'CardNaskh':s.font==='bold'?'CardKufi':'CardSans'):'CardSans';
 return weight+' '+Math.round(size)+'px '+name+', "Geeza Pro", "Noto Sans Arabic", Tahoma, sans-serif';
}
function wrapping(c,text,width){
 const out=[];
 for(const para of text.split('\n')){
  let line='';
  for(const word of para.trim().split(/\s+/)){
   if(!word)continue;
   const trial=line?line+' '+word:word;
   if(line&&c.measureText(trial).width>width){out.push(line);line=word}
   else line=trial;
   if(c.measureText(line).width>width){
    let part='';for(const char of line){if(part&&c.measureText(part+char).width>width){out.push(part);part=char}else part+=char;}line=part
   }
  }
  out.push(line);
 }
 return out;
}
function textblock(c,s,text,x,y,w,base,min,limit,weight,center,col,measure=false){
 if(!text.trim())return y;
 let size=base,lines;
 do {c.font=font(s,weight,size);lines=wrapping(c,text,w);if(lines.length<=limit||size<=min)break;size*=.88}while(true);
 if(lines.length>limit){lines=lines.slice(0,limit);let end=lines[limit-1];while(end&&c.measureText(end+'…').width>w)end=end.slice(0,-1);lines[limit-1]=end+'…'}
 c.textAlign=center?'center':'right';c.direction='rtl';c.textBaseline='middle';c.fillStyle=col;
 const leading=size*(weight>=700&&s.font==='serif'?1.30:1.40);
 for(const l of lines){if(!measure)c.fillText(l,x,y+leading/2,w);y+=leading}
 return y;
}
function cover(c,img,x,y,w,h,r){
 if(!img?.naturalWidth)return;
 const a=Math.max(w/img.naturalWidth,h/img.naturalHeight),dw=img.naturalWidth*a,dh=img.naturalHeight*a;
 c.save();round(c,x,y,w,h,r);c.clip();c.drawImage(img,x+(w-dw)/2,y+(h-dh)/2,dw,dh);c.restore();
}
function qrFor(url){
 if(qrCache[0]===url)return qrCache[1];
 let result=null;
 if(url&&typeof qrcode==='function'){
   try{qrcode.stringToBytes=qrcode.stringToBytesFuncs['UTF-8'];result=qrcode(0,'M');result.addData(new URL(url).href,'Byte');result.make()}catch{result=null}
 }
 qrCache=[url,result];return result;
}
function paintQR(c,qr,x,y,size){
 const mod=qr.getModuleCount(),px=Math.max(1,Math.floor(size/(mod+8))),d=(mod+8)*px;
 rect(c,x,y,d,d,'#fff');
 c.fillStyle='#121915';
 for(let row=0;row<mod;row++)for(let col=0;col<mod;col++)if(qr.isDark(row,col))c.fillRect(x+(col+4)*px,y+(row+4)*px,px,px);
}
function render(canvas,s,{photo=null,logo=null}={}){
 const [w,h]=formats[s.format]||formats.square, c=canvas.getContext('2d');
 if(canvas.width!==w)canvas.width=w;if(canvas.height!==h)canvas.height=h;
 const t=templates[s.template]||templates[0],p=colors(art.draw(c,w,h,s.bg,s.palette)||art.palettes[s.palette]||art.palettes[0],s);
 const variant=t.layout, center=variant!==2&&variant!==4, u=w/1080;
 const pad=w*.11, gap=16*u, qr=qrFor(s.url);
 let x=pad,y=h*.16,boxW=w-pad*2, boxH=h*.68,bg=panel(p), topH=0;
 if(variant===1){x=w*.12;y=h*.19;boxW=w*.76;boxH=h*.69}
 if(variant===2){x=w*.115;y=h*.18;boxW=w*.79;boxH=h*.68}
 if(variant===3){x=w*.075;y=h*.27;boxW=w*.85;boxH=h*.60}
 if(variant===4){x=w*.105;y=h*.14;boxW=w*.82;boxH=h*.72}
 if(variant===5){x=w*.135;y=h*.12;boxW=w*.73;boxH=h*.76}
 if(variant===3||variant===5)bg=panel(p,true);
 if(variant===1){
  c.beginPath();c.moveTo(x,y+boxH);c.lineTo(x,y+boxW*.31);
  c.quadraticCurveTo(x+boxW*.07,y+boxW*.03,x+boxW*.5,y-boxW*.14);
  c.quadraticCurveTo(x+boxW*.93,y+boxW*.03,x+boxW,y+boxW*.31);
  c.lineTo(x+boxW,y+boxH);c.closePath();ink(c,bg);c.fill();c.strokeStyle=p.accent;c.lineWidth=4*u;c.stroke();
 }else{
  rect(c,x,y,boxW,boxH,bg,(variant===4?8:18)*u);
  if(variant===0||variant===5)outline(c,x+12*u,y+12*u,boxW-24*u,boxH-24*u,p.accent,(variant===5?4:2)*u,10*u);
  if(variant===2)rect(c,x+boxW-12*u,y,12*u,boxH,p.accent);
  if(variant===3)rect(c,x,y,boxW,12*u,p.accent);
  if(variant===4){rect(c,x,y,boxW,18*u,p.accent);rect(c,x+boxW-90*u,y+24*u,68*u,21*u,p.accent,5*u)}
 }
 const inkColor=textInk(p.fg,bg), accentInk=textInk(p.accent,bg);
 const inner = Math.round(48*u), width = boxW - inner*2;
 const tx=center?x+boxW/2:x+boxW-inner;
 let ty=y+(variant===4?52:34)*u;
 if(photo){
  topH=Math.min(boxH*.24,w*.205);
  cover(c,photo,x+inner,ty,width,topH,12*u);ty+=topH+gap;
 }
 if(logo){
  const lw=Math.min(96*u,boxH*.13),lh=lw;
  const lx=center?x+boxW/2-lw/2:x+boxW-inner-lw;
  const a=Math.min(lw/logo.naturalWidth,lh/logo.naturalHeight);
  c.drawImage(logo,lx+(lw-logo.naturalWidth*a)/2,ty,lw===0?0:logo.naturalWidth*a,logo.naturalHeight*a);
  ty+=lh+gap;
 }
 if(!photo&&!logo)ty+=Math.min((h-w)*.08+18*u,80*u);
 const yEnd=y+boxH-32*u;
 let sz=Math.min(105*u,Math.max(35*u,(yEnd-ty)*.19));
 let small=Math.min(52*u,Math.max(21*u,(yEnd-ty)*.095));
 const lx=center?x+boxW/2-32*u:x+boxW-inner-64*u;
 function typography(from,measure){
  let yy=textblock(c,s,s.headline,tx,from,width,sz,29*u,2,variant===4?800:700,center,inkColor,measure);
  if(!measure)line(c,lx,yy+8*u,lx+64*u,yy+8*u,p.accent,3*u);
  yy+=22*u;
  if(s.subline.trim())yy=textblock(c,s,s.subline,tx,yy,width,small,16*u,2,700,center,accentInk,measure)+gap*.7;
  if(s.detail.trim())yy=textblock(c,s,s.detail,tx,yy,width,small*.98,19*u,5,400,center,inkColor,measure)+gap*.45;
  return textblock(c,s,s.signature,tx,yy,width,small*.79,15*u,1,500,center,accentInk,measure);
 }
 for(let i=0;i<7&&typography(ty,true)>yEnd;i++){sz*=.88;small*=.88;}
 const availableGap=Math.max(0,yEnd-typography(ty,true));
 typography(ty+availableGap*((photo||logo)?0.12:variant===4?0.38:0.46),false);
 if(qr){
  const qSize=Math.floor(Math.max(128*u,w*.145));
  paintQR(c,qr,Math.round((w-qSize)*.5),Math.round(Math.min(h-qSize-28*u,y+boxH+17*u)),qSize);
 }
}
function thumb(w,h){const c=element('canvas');c.width=w;c.height=h;return c}
function drawBackground(c,id,p){art.draw(c.getContext('2d'),c.width,c.height,id,p)}
function opts(node,opts){node.replaceChildren(...opts.map(([value,text])=>{const o=element('option',text);o.value=value;return o}))}
function applyTemplate(id){
 const t=templates[id];if(!t)return;
 state.template=id;state.bg=t.bg;state.palette=t.palette;state.fg='';state.accent='';
 $('category').value=t.group;paletteFields();refresh();drawChoices();
}
function paletteFields(){
 const p=art.palettes[state.palette]||art.palettes[0];
 $('custom-fg').value=state.fg||p.fg;$('custom-accent').value=state.accent||p.accent;
}
function refresh(){
 render($('card'),state,decoded);$('preview-title').textContent=state.headline||'بطاقة بلا عنوان';
 $('stage').dataset.format=state.format;$('size-label').textContent=formats[state.format][2];
 document.querySelectorAll('[data-format][role], .formats button').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.format===state.format)));
}
function mark(b,selected){b.setAttribute('aria-pressed',String(selected));return b}
function drawChoices(){
 const category=$('category').value;
 $('templates').replaceChildren(...templates.filter(t=>t.group===category).map(t=>{
  const c=thumb(135,94);drawBackground(c,t.bg,t.palette);
  const ctx=c.getContext('2d'), p=art.palettes[t.palette];
  ctx.fillStyle=panel(p,true);
  const part=[[29,16,77,62],[42,12,52,70],[17,22,86,55],[15,44,105,35],[50,16,68,57],[34,20,67,56]][t.layout];
  ctx.fillRect(...part);ctx.fillStyle=p.accent;ctx.fillRect(part[0]+12,part[1]+14,part[2]-24,3);ctx.fillRect(part[0]+17,part[1]+23,part[2]-34,2);
  const b=mark(btn(t.name,()=>applyTemplate(t.id),'choice'),state.template===t.id);b.prepend(c);return b;
 }));
 const filter=$('back-filter').value;
 const available=art.backgrounds.filter(b=>!filter||b.tag===filter);
 const pages=Math.ceil(available.length/12);bgPage=Math.max(0,Math.min(bgPage,pages-1));
 $('backgrounds').replaceChildren(...available.slice(bgPage*12,bgPage*12+12).map(a=>{
  const c=thumb(132,80);drawBackground(c,a.id,state.palette);
  const b=mark(btn(a.name,()=>{state.bg=a.id;refresh();drawChoices()},'choice'),state.bg===a.id);b.prepend(c);return b;
 }));
 $('prev-bg').disabled=bgPage<=0;$('next-bg').disabled=bgPage>=pages-1;
 $('pages-bg').textContent=num.format(bgPage+1)+' / '+num.format(pages);
 $('palettes').replaceChildren(...art.palettes.map(p=>{
  const b=mark(btn(undefined,()=>{state.palette=p.id;state.fg='';state.accent='';paletteFields();refresh();drawChoices()}),state.palette===p.id);
  b.title=p.name;b.setAttribute('aria-label',p.name);for(const col of [p.bg,p.accent,p.fg]){const sw=element('span');sw.style.backgroundColor=col;b.append(sw)}
  return b;
 }));
}
const draftKey='bitaqatak.drafts.v1';
function drafts(){try{const d=JSON.parse(localStorage.getItem(draftKey)||'[]');return Array.isArray(d)?d:[]}catch{return[]}}
function putDrafts(d){try{localStorage.setItem(draftKey,JSON.stringify(d));return true}catch{report('التخزين ممتلئ أو غير متاح. نزّل الصورة أو احذف مسودة قديمة.');return false}}
function saveDraft(copy=false){
 const all=drafts();
 if((copy||!draftId)&&all.length>=10){report('عندك ١٠ مسودات. احذف واحدة قبل حفظ مسودة جديدة.');return}
 const id=!copy&&draftId?draftId:crypto.randomUUID?.()||String(Date.now())+Math.random();
 if(!putDrafts([{id,state:{...state},when:Date.now()},...all.filter(d=>d.id!==id)]))return;
 draftId=id;report(copy?'حُفظت نسخة جديدة من المسودة.':'حُفظت المسودة على هذا الجهاز.');
 drawDrafts();
}
function safeDraft(d){
 const s={...defaultState};
 for(const k of ['headline','subline','detail','signature'])if(typeof d[k]==='string')s[k]=d[k].slice(0,$(k).maxLength);
 for(const k of ['photo','logo'])if(typeof d[k]==='string'&&/^data:image\/(?:jpeg|png|webp);base64,[a-z0-9+/=]+$/i.test(d[k])&&d[k].length<900000)s[k]=d[k];
 for(const k of ['fg','accent'])if(/^#[a-f0-9]{6}$/i.test(d[k]))s[k]=d[k];
 for(const [k,max] of [['template',48],['bg',200],['palette',24]])if(Number.isInteger(d[k])&&d[k]>=0&&d[k]<max)s[k]=d[k];
 if(Object.hasOwn(formats,d.format))s.format=d.format;if(['serif','sans','bold'].includes(d.font))s.font=d.font;
 if(validURL(d.url||''))s.url=d.url;return s;
}
function drawDrafts(){
 const all=drafts();
 $('drafts').replaceChildren(...(all.length?all.map(d=>{
  const row=element('div',undefined,'draft'), acts=element('div');
  acts.append(btn('افتح',()=>{loadDraft(d);tabs('text')}),btn('نسخ',()=>{loadDraft(d);saveDraft(true);tabs('text')}),btn('حذف',e=>{
    const b=btn('تأكيد الحذف',()=>{if(putDrafts(drafts().filter(o=>o.id!==d.id))){if(draftId===d.id)draftId='';drawDrafts();report('حُذفت المسودة.')}},'secondary');e.currentTarget.replaceWith(b)
  }));
  row.append(element('strong',d.state?.headline||'بطاقة بلا عنوان'),acts);return row;
 }):[element('p','ما عندك مسودات للحين.','hint')]));
}
function decode(src){return new Promise((resolve,reject)=>{const img=new Image();img.onload=()=>resolve(img);img.onerror=reject;img.src=src})}
async function loadDraft(d){
 const ver=++assetsGeneration, s=safeDraft(d.state||{});
 draftId=d.id||'';state=s;decoded={logo:null,photo:null};syncFields();refresh();drawChoices();
 for(const k of ['photo','logo'])if(s[k])try{const img=await decode(s[k]);if(ver===assetsGeneration&&state[k]===s[k])decoded[k]=img}catch{}
 if(ver===assetsGeneration)refresh();
}
function syncFields(){
 for(const k of ['headline','subline','detail','signature','font','url'])$(k).value=state[k]??'';
 $('category').value=templates[state.template].group;
 for(const k of ['photo','logo','url'])$('clear-'+k).hidden=!state[k];
 $('approved-url').textContent=state.url?'الرابط المعتمد: '+state.url:'';
 paletteFields();
}
async function attachPhoto(k,file){
 if(!file)return;
 if(!['image/png','image/jpeg','image/webp'].includes(file.type)||file.size>12e6){report('اختر صورة JPG أو PNG أو WebP بحجم لا يتجاوز ١٢ ميغابايت.');return}
 const scope=state, src=URL.createObjectURL(file);
 try{
  const img=await decode(src), max=k==='logo'?330:850, scale=Math.min(1,max/Math.max(img.width,img.height));
  if(img.width*img.height>48000000)throw Error();
  const tmp=thumb(Math.max(1,Math.round(img.width*scale)),Math.max(1,Math.round(img.height*scale)));
  tmp.getContext('2d').drawImage(img,0,0,tmp.width,tmp.height);
  let contents=tmp.toDataURL(k==='logo'?'image/png':'image/jpeg',0.78);
  if(contents.length>850000)throw Error();
  const outImage=await decode(contents);
  if(scope!==state)return;
  state[k]=contents;decoded[k]=outImage;$('clear-'+k).hidden=false;refresh();report('أُضيفت '+(k==='logo'?'صورة الشعار.':'الصورة.'));
 }catch{report('تعذّر فتح الصورة. جرّب صورة أصغر.')}finally{URL.revokeObjectURL(src);$(k).value=''}
}
function validURL(raw){
 if(typeof raw!=='string'||!raw||raw.length>250)return false;
 try{const u=new URL(raw);return u.protocol==='https:'&&!!u.hostname&&!u.username&&!u.password}catch{return false}
}
function tabs(t){
 document.querySelectorAll('.tab').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.tab===t)));
 for(const id of ['text','style','drafts'])$('view-'+id).hidden=id!==t;
 if(t==='style')drawChoices();if(t==='drafts')drawDrafts();
}
const toneNames=['رسمي','ودّي','مختصر'];
const copyLines=[
 ['يسرّنا دعوتكم، ونتطلّع إلى لقائكم.','حضوركم يسعدنا.','أهلًا وسهلًا بكم.'],
 ['يسرّنا أن تشاركونا فرحتنا.','فرحتنا تكمل بحضوركم.','نسعد بمشاركتكم فرحتنا.'],
 ['أصدق التهاني وأطيب التمنّيات.','ألف مبروك، ومن فرحة لفرحة.','كل التهاني لك.'],
 ['لكم منّا خالص الشكر والتقدير.','شكرًا لكم على ما قدّمتم.','شكرًا من القلب.'],
 ['','نرحّب بكم.',''],
 ['','',''],
 ['يسرّنا حضوركم ومشاركتكم.','بانتظاركم.','أهلًا بكم.'],
 ['','','']
];
function copyFromBrief(raw){
 const idea=raw.trim(), flat=idea.replace(/[\s،:]+/g,' ');
 const type=/زواج|عرس|زفاف|عروس/.test(flat)?1:/تهنئة|مبروك|تخرّ?ج|ترقية|عيد/.test(flat)?2:/شكر|امتنان/.test(flat)?3:/متجر|محل|خصم|افتتاح|عرض/.test(flat)?4:/قروب|مجموعة/.test(flat)?5:/فعالية|حفل|معرض|مهرجان|ورشة/.test(flat)?6:/دعوة|عشاء|غداء|عزيمة/.test(flat)?0:7;
 const firstLine=idea.split('\n')[0];
 const division=firstLine.search(/\s(?=(?:يوم|الموافق|بتاريخ|الساعة|الساعه|في تمام|المكان|الموقع)\s)/u);
 const originalHead=(division>=0?firstLine.slice(0,division):firstLine).replace(/[،،:؛، ]+$/u,'').trim();
 const titleRules=[
  [/^دعوة\s+(?:(?:إلى|الى)\s+)?(?:عشاء|للعشاء|العشاء)$/u,'دعوة للعشاء'],
  [/^دعوة\s+(?:(?:إلى|الى)\s+)?(?:غداء|للغداء|الغداء)$/u,'دعوة للغداء'],
  [/^عيد سعيد[.!]?$/u,'عيد سعيد'],
  [/^شكر وتقدير[.!]?$/u,'شكر وتقدير']
 ];
 const refined=titleRules.find(([rule])=>rule.test(originalHead))?.[1]||originalHead;
 const head=refined.length>65?refined.slice(0,62).split(/\s/).slice(0,-1).join(' ')||refined.slice(0,65):refined;
 let remaining=idea.slice(originalHead.length).replace(/^[،:؛\s]+/u,'');
 if(refined.length>65)remaining=idea.slice(head.length).replace(/^[،:؛\s]+/u,'');
 const details=remaining.replace(/[ 	،]+(?=(?:الساعة|الساعه|في تمام|المكان[:：]?|الموقع[:：]?)\s)/gu,'\n')
  .split(/\n+/u).map(v=>v.trim().replace(/^الساعه(?=\s)/u,'الساعة')).filter(Boolean).join('\n');
 const variants=copyLines[type].map((line,n)=>({title:head,detail:details,subline:line&&line!==head?line:'',tone:toneNames[n]}));
 return {type,variants};
}
function chooseBrief(){
 const idea=$('brief').value.trim();if(!idea){report('اكتب فكرة البطاقة أولًا.');return}
 const copy=copyFromBrief(idea);
 $('suggestions').hidden=false;
 const ids=[0,2,4].map(i=>copy.type*6+i);
 $('suggestions').replaceChildren(...ids.map((id,i)=>{
  const t=templates[id], v=copy.variants[i], c=thumb(156,108);drawBackground(c,t.bg,t.palette);
  const ctx=c.getContext('2d'),pal=art.palettes[t.palette],bg=panel(pal,true);
  rect(ctx,8,25,140,59,bg,5);ctx.font='700 14px CardSans, sans-serif';ctx.textAlign='center';ctx.textBaseline='middle';ctx.direction='rtl';ctx.fillStyle='#20382d';ctx.fillText(v.title,78,46,126);
  if(v.detail){ctx.font='400 9px CardSans, sans-serif';ctx.fillText(v.detail.split('\n')[0],78,66,125)}
  const b=btn(v.tone+' · '+t.name,()=>{
   state.headline=v.title;state.detail=v.detail;state.subline=v.subline;state.signature='';
   applyTemplate(id);syncFields();report('هذا النص المقترح. تقدر تعدّل أي سطر قبل التنزيل.');
  },'choice');b.prepend(c);return b;
 }));
 report('٣ تصاميم بصياغة رسمية أو ودّية أو مختصرة. الأسماء والمواعيد ما تتغيّر.');
}
function blobOf(c,mime,quality){return new Promise((resolve,reject)=>c.toBlob(b=>b?resolve(b):reject(Error('export')),mime,quality))}
function download(blob,name){
 const src=URL.createObjectURL(blob),a=element('a');a.href=src;a.download=name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(src),30000);
}
const ascii=s=>new TextEncoder().encode(s);
async function makePDF(canvas){
 const image=new Uint8Array(await (await blobOf(canvas,'image/jpeg',.96)).arrayBuffer());
 const pb=[ascii('%PDF-1.4\n% Bitaqatak\n')], offsets=[0];
 let size=pb[0].length;function push(part){const x=typeof part==='string'?ascii(part):part;pb.push(x);size+=x.length}
 function obj(n,parts){offsets[n]=size;push(n+' 0 obj\n');for(const p of parts)push(p);push('\nendobj\n')}
 const w=595.28,h=841.89,pad=30,scale=Math.min((w-2*pad)/canvas.width,(h-2*pad)/canvas.height),dw=canvas.width*scale,dh=canvas.height*scale;
 const stream='q\n'+dw.toFixed(3)+' 0 0 '+dh.toFixed(3)+' '+((w-dw)/2).toFixed(3)+' '+((h-dh)/2).toFixed(3)+' cm\n/Img Do\nQ\n';
 obj(1,['<< /Type /Catalog /Pages 2 0 R >>']);obj(2,['<< /Type /Pages /Kids [3 0 R] /Count 1 >>']);
 obj(3,['<< /Type /Page /Parent 2 0 R /MediaBox [0 0 '+w+' '+h+'] /Resources << /XObject << /Img 4 0 R >> >> /Contents 5 0 R >>']);
 obj(4,['<< /Type /XObject /Subtype /Image /Width '+canvas.width+' /Height '+canvas.height+' /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length '+image.byteLength+' >>\nstream\n',image,'\nendstream']);
 obj(5,['<< /Length '+ascii(stream).length+' >>\nstream\n'+stream+'endstream']);
 const start=size;push('xref\n0 6\n0000000000 65535 f \n'+offsets.slice(1).map(n=>String(n).padStart(10,'0')+' 00000 n \n').join('')+'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n'+start+'\n%%EOF');
 return new Blob(pb,{type:'application/pdf'});
}
async function exportCard(kind){
 try{
  if(document.fonts?.status==='loading')await document.fonts.ready;refresh();
  const c=$('card');const name=(state.headline.replace(/[\\/:*?"<>|]/g,'').trim()||'بطاقتك').slice(0,55);
  if(kind==='pdf'){download(await makePDF(c),name+'.pdf');report('مُلَف PDF بمقاس A4 جاهز.');return}
  const blob=await blobOf(c,'image/png');
  if(kind==='share'){
   const file=new File([blob],name+'.png',{type:'image/png'});
   if(navigator.share&&navigator.canShare?.({files:[file]})) {
    try{await navigator.share({files:[file],title:name});report('البطاقة جاهزة للمشاركة.');return}catch(e){if(e.name==='AbortError')return}
   }
   report('نزّلنا الصورة، وتقدر تشاركها من تطبيق الصور أو الملفات.');
  }else report('جُهّز تنزيل الصورة.');
  download(blob,name+'.png');
 }catch{report('تعذّر التصدير. جرّب مرة ثانية.')}
}
function start(){
 if(!art||art.backgrounds.length!==200||art.palettes.length!==24){report('تعذّر تحميل مكتبة التصاميم. حدّث الصفحة.');return}
 opts($('category'),groups.map(([g])=>[g,g]));
 opts($('back-filter'),[['','كل الخلفيات'],...Array.from(new Set(art.backgrounds.map(b=>b.tag))).map(t=>[t,t])]);
 document.querySelectorAll('.tab').forEach(b=>b.onclick=()=>tabs(b.dataset.tab));
 document.querySelectorAll('.formats button').forEach(b=>b.onclick=()=>{state.format=b.dataset.format;refresh();report('تغيّر المقاس وأُعيد ترتيب البطاقة.')});
 for(const k of ['headline','subline','detail','signature','font'])$(k).oninput=e=>{state[k]=e.target.value;refresh()};
 for(const k of ['photo','logo']){
  $(k).onchange=e=>attachPhoto(k,e.target.files[0]);
  $('clear-'+k).onclick=()=>{state[k]='';decoded[k]=null;$('clear-'+k).hidden=true;refresh()};
 }
 $('apply-url').onclick=()=>{
  const url=$('url').value.trim();
  if(!validURL(url)||!qrFor(url)){report('أدخل رابط HTTPS صحيحًا لا يتجاوز ٢٥٠ حرفًا.');return}
  state.url=url;$('approved-url').textContent='الرابط المعتمد: '+url;$('clear-url').hidden=false;refresh();report('أصبح رمز QR ظاهرًا في البطاقة.');
 };
 $('clear-url').onclick=()=>{state.url='';$('url').value='';$('approved-url').textContent='';$('clear-url').hidden=true;refresh()};
 $('suggest').onclick=chooseBrief;$('category').onchange=drawChoices;
 $('back-filter').onchange=()=>{bgPage=0;drawChoices()};
 $('next-bg').onclick=()=>{bgPage++;drawChoices()};$('prev-bg').onclick=()=>{bgPage--;drawChoices()};
 $('custom-fg').oninput=e=>{state.fg=e.target.value;refresh()};$('custom-accent').oninput=e=>{state.accent=e.target.value;refresh()};
 $('reset-colors').onclick=()=>{state.fg=state.accent='';paletteFields();refresh()};
 $('save').onclick=()=>saveDraft();$('new').onclick=()=>{loadDraft({state:defaultState});$('brief').value='';$('suggestions').hidden=true;report('بطاقة جديدة.');tabs('text')};
 for(const kind of ['png','pdf','share'])$(kind).onclick=()=>exportCard(kind);
 const dialog=$('large-preview');
 $('expand-preview').onclick=()=>{render($('large-card'),state,decoded);dialog.showModal()};
 $('close-preview').onclick=()=>dialog.close();
 const markTyping=()=>document.documentElement.classList.toggle('typing',document.activeElement?.matches('textarea,input:not([type=color]):not([type=file])')===true);
 document.addEventListener('focusin',markTyping);
 document.addEventListener('focusout',()=>requestAnimationFrame(markTyping));
 applyTemplate(0);syncFields();
 document.fonts?.load('700 26px CardNaskh','دعوة').then(refresh).catch(()=>{});
 document.fonts?.load('700 26px CardSans','دعوة').then(refresh).catch(()=>{});
 document.fonts?.load('700 26px CardKufi','دعوة').then(refresh).catch(()=>{});
}
start();
