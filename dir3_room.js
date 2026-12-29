const NS='http://www.w3.org/2000/svg';
const catalog={
  sofa:['كنبة',210,88,'#6e7b66','▰'],chair:['كرسي',62,62,'#ae8466','◈'],bed:['سرير',160,205,'#af9c80','▤'],
  desk:['مكتب',120,60,'#a77b54','▱'],wardrobe:['خزانة',110,60,'#b6a383','▥'],table:['طاولة',110,65,'#bb9e75','▱'],
  rug:['سجادة',200,155,'#bd866d','▧'],plant:['نبتة',42,42,'#688366','✿'],lamp:['مصباح',34,34,'#d6ae59','✦'],
  shelf:['رف',90,34,'#967151','▭'],door:['باب',90,16,'#76553d','↗'],window:['نافذة',120,14,'#78b0c0','≋'],
  night:['كومود',45,45,'#b39a84','▪'],tv:['طاولة شاشة',135,42,'#737b79','▬'],
  bench:['مقعد',130,42,'#a7786d','═'],book:['مكتبة',95,35,'#8f7463','▥']};
const palettes={
  sand:['رملي دافئ','#f0e2cb','#cba781','#b98466'],
  sage:['أخضر هادئ','#d9e2d6','#be9c78','#788b72'],
  blue:['أزرق هادئ','#dce8ed','#c5b8a8','#718a9c'],
  bright:['أبيض وخشب','#f8f2e8','#d8bb8e','#917758'],
  clay:['طيني','#edd9cd','#bda791','#a76852']};
const presets={
  living:['مجلس',460,375,'sand',[['rug',115,118],['sofa',100,38],['table',154,158],['chair',340,138],['tv',150,305],['plant',26,272],['door',365,351],['window',152,4]]],
  sleep:['نوم',405,365,'sage',[['rug',50,156],['bed',121,40],['night',67,43],['night',294,43],['wardrobe',18,275],['door',310,342],['window',135,4]]],
  study:['مكتب',365,305,'blue',[['rug',91,76],['desk',113,28],['chair',140,101],['shelf',252,25],['book',24,222],['lamp',199,38],['door',259,283],['window',110,4]]],
  empty:['فارغة',400,350,'bright',[]]};
const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));
const copy=x=>JSON.parse(JSON.stringify(x));
const number=(x,min,max,base)=>Number.isFinite(Number(x))&&String(x).trim()!==''?clamp(Math.round(Number(x)),min,max):base;
const color=(x,f)=>typeof x==='string'&&/^#[0-9a-f]{6}$/i.test(x)?x:f;
const roomKey='dir3-room-v1';
const dimension=(o)=>o.rot%180===0?[o.w,o.h]:[o.h,o.w];
const fit=(o,s)=>{
  const [w,h]=dimension(o);
  o.x=clamp(o.x,0,Math.max(0,s.w-w));o.y=clamp(o.y,0,Math.max(0,s.h-h));
};
function ready(key){
  const [title,w,h,p,pieces]=presets[key], [,wall,floor]=palettes[p];
  return {title,w,h,wall,floor,light:'day',surface:'wood',grid:true,before:false,items:pieces.map(([kind,x,y],i)=>({kind,id:i+1,x,y,w:catalog[kind][1],h:catalog[kind][2],tone:catalog[kind][3],rot:0,price:0}))};
}
function normalize(s){
  if(!s||!Array.isArray(s.items))return ready('living');
  const w=number(s.w,200,1200,400),h=number(s.h,200,1200,350);
  const out={title:typeof s.title==='string'?s.title.trim().slice(0,50):'تصميم الغرفة',w,h,wall:color(s.wall,'#d9e2d6'),floor:color(s.floor,'#cba781'),light:s.light==='night'?'night':'day',surface:['wood','tile','plain'].includes(s.surface)?s.surface:'wood',grid:s.grid!==false,before:false,items:[]};
  s.items.slice(0,60).forEach((o,i)=>{
    if(!o||!Object.hasOwn(catalog,o.kind))return;
    const a=catalog[o.kind],rot=number(o.rot,0,270,0);
    const v={id:i+1,kind:o.kind,x:number(o.x,0,w,0),y:number(o.y,0,h,0),w:number(o.w,12,1200,a[1]),h:number(o.h,12,1200,a[2]),rot:Math.round(rot/90)*90,tone:color(o.tone,a[3]),price:number(o.price,0,1000000,0)};
    v.w=Math.min(v.w,v.rot%180?h:w);v.h=Math.min(v.h,v.rot%180?w:h);fit(v,out);out.items.push(v);
  });
  return out;
}
function saved(){try{return JSON.parse(localStorage.getItem(roomKey))||{}}catch{return {}}}
function html(tag,attrs={},txt){
  const e=document.createElement(tag);
  for(const [k,v] of Object.entries(attrs)){if(k==='class')e.className=v;else if(k==='value')e.value=v;else e.setAttribute(k,v);}
  if(txt!=null)e.textContent=txt;return e;
}
function svg(tag,attrs={},txt){
  const e=document.createElementNS(NS,tag);
  for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);
  if(txt!=null)e.textContent=txt;return e;
}
const titleOf=o=>catalog[o.kind][0];
const cm=n=>new Intl.NumberFormat('ar-SA').format(n);
export function mountRoom(root){
  if(root.dataset.ready)return;
  root.dataset.ready='1';
  const memory=saved();
  let s=normalize(memory.current), projects=Array.isArray(memory.projects)?memory.projects.slice(0,8).map(normalize):[];
  let selected=null, history=[], future=[], drag=null, svgWidth=0,svgHeight=0;
  const persist=()=>{try{localStorage.setItem(roomKey,JSON.stringify({current:s,projects}));return true}catch{return false}};
  const active=()=>s.items.find(o=>o.id===selected);
  const nextId=()=>1+Math.max(0,...s.items.map(o=>o.id));
  const snapshot=()=>{history.push(copy(s));if(history.length>40)history.shift();future=[]};
  const change=(fn)=>{snapshot();fn();persist();render();};
  const h=html('h3',{},'خطّط غرفتك'), intro=html('p',{},'ابدأ بقالب أو غرفة فارغة. غيّر الألوان، وحطّ الأثاث في مكانه، وشوف المقاسات والتكلفة التقريبية قبل الشراء.');
  const row=(cls='room-tools')=>html('div',{class:cls});
  const status=html('p',{class:'room-status',role:'status'});
  const say=t=>status.textContent=t;
  const btn=(label,fn,cls='')=>{const b=html('button',{type:'button',class:'room-btn '+cls},label);b.onclick=fn;return b};
  const field=(label,input)=>{const l=html('label',{class:'room-field'},label);l.append(input);return l};
  const input=(type,value,min,max,step)=>html('input',{type,...(min==null?{}:{min,max,step:step||1}),value});
  const select=(choices)=>{const e=html('select');choices.forEach(([v,t])=>e.append(html('option',{value:v},t)));return e};
  function tabs(label,text){const d=html('details',{class:'room-panel'});d.append(html('summary',{},label),html('p',{class:'room-hint'},text));return d;}
  const template=select(Object.entries(presets).map(([k,v])=>[k,v[0]]));template.value='living';
  const start=btn('طبّق القالب',()=>{if(s.items.length&& !window.confirm('استبدال المخطط الحالي؟ تقدر تتراجع بعد التطبيق.'))return;change(()=>{s=ready(template.value);selected=null});say('تم تطبيق القالب.')});
  const before=btn('قبل / بعد',()=>{s.before=!s.before;render();});
  const undo=btn('تراجع',()=>{if(!history.length)return;future.push(copy(s));s=history.pop();selected=null;persist();render();});
  const redo=btn('إعادة',()=>{if(!future.length)return;history.push(copy(s));s=future.pop();selected=null;persist();render();});
  const top=row();top.append(field('قالب البداية',template),start,before,undo,redo);
  const board=svg('svg',{class:'room-board',role:'group','aria-label':'مخطط الغرفة من الأعلى',direction:'ltr'});
  const caption=html('p',{class:'room-hint'});
  const settings=tabs('١. المقاسات والألوان','اكتب مقاسات الغرفة الحقيقية بالسنتيمتر. الباب والنافذة رموز داخل المخطط، وليسا قياسًا إنشائيًا.');
  settings.open=true;
  const size=row();
  const w=input('number',s.w,200,1200),d=input('number',s.h,200,1200),wall=input('color',s.wall),floor=input('color',s.floor);
  const light=select([['day','نهارية'],['night','دافئة']]),surface=select([['wood','خشب'],['tile','بلاط'],['plain','سادة']]);
  const pal=select(Object.entries(palettes).map(([k,[name]])=>[k,name]));
  const grid=btn('شبكة القياس',()=>change(()=>s.grid=!s.grid));
  const dims=btn('طبّق المقاسات',()=>change(()=>{
    s.w=number(w.value,200,1200,s.w);s.h=number(d.value,200,1200,s.h);
    for(const o of s.items){o.w=Math.min(o.w,o.rot%180?s.h:s.w);o.h=Math.min(o.h,o.rot%180?s.w:s.h);fit(o,s);}
  }));
  size.append(field('العرض (سم)',w),field('الطول (سم)',d),dims,field('الجدار',wall),field('الأرضية',floor),
    field('الخامة',surface),field('الإضاءة',light),field('لوحة ألوان',pal),btn('طبّق الألوان',()=>change(()=>{
      const [,a,b,c]=palettes[pal.value];s.wall=a;s.floor=b;if(active())active().tone=c;
    })),grid);
  wall.onchange=()=>change(()=>s.wall=color(wall.value,s.wall));
  floor.onchange=()=>change(()=>s.floor=color(floor.value,s.floor));
  surface.onchange=()=>change(()=>s.surface=surface.value);
  light.onchange=()=>change(()=>s.light=light.value);
  settings.append(size);
  const furniture=tabs('٢. الأثاث وتوزيعه','اضغط القطعة لإضافتها، واسحبها بالمخطط أو استخدم أزرار التحريك. تُعرض السجادة تحت الأثاث.');furniture.open=true;
  const add=row();
  for(const k of Object.keys(catalog)){
    const [name,w,h,tone,symbol]=catalog[k];
    add.append(btn(symbol+' '+name,()=>{
      if(s.items.length>=60){say('الحد ٦٠ قطعة للتصميم الواحد.');return;}
      change(()=>{const o={id:nextId(),kind:k,x:Math.round((s.w-w)/2),y:Math.round((s.h-h)/2),w:Math.min(w,s.w),h:Math.min(h,s.h),tone,rot:0,price:0};fit(o,s);selected=o.id;s.items.push(o);s.before=false;});say('أُضيف '+name+'.');
    }));
  }
  furniture.append(add);
  const editor=html('div',{class:'room-edit'}), editTitle=html('strong'), editFields=row(), move=row();
  const ow=input('number',0,12,1200),oh=input('number',0,12,1200),tone=input('color','#ffffff'),price=input('number',0,0,1000000);
  const savePiece=btn('احفظ تعديل القطعة',()=>{const o=active();if(!o)return;change(()=>{
    o.w=number(ow.value,12,o.rot%180?s.h:s.w,o.w);o.h=number(oh.value,12,o.rot%180?s.w:s.h,o.h);
    o.tone=color(tone.value,o.tone);o.price=number(price.value,0,1000000,o.price);fit(o,s);
  });});
  editFields.append(field('عرض القطعة (سم)',ow),field('عمق القطعة (سم)',oh),field('لون القطعة',tone),field('سعر تقديري (ر.س)',price),savePiece);
  const nudge=(x,y)=>{const o=active();if(!o)return;change(()=>{o.x+=x;o.y+=y;fit(o,s)})};
  move.append(btn('← يسار',()=>nudge(-10,0)),btn('يمين →',()=>nudge(10,0)),btn('↑ فوق',()=>nudge(0,-10)),btn('↓ تحت',()=>nudge(0,10)),
    btn('تدوير ٩٠°',()=>{const o=active();if(!o)return;change(()=>{o.rot=(o.rot+90)%360;o.w=Math.min(o.w,o.rot%180?s.h:s.w);o.h=Math.min(o.h,o.rot%180?s.w:s.h);fit(o,s);});}),
    btn('تكرار',()=>{const o=active();if(!o||s.items.length>=60)return;change(()=>{const v={...o,id:nextId(),x:o.x+20,y:o.y+20};fit(v,s);s.items.push(v);selected=v.id;});}),
    btn('حذف القطعة',()=>change(()=>{s.items=s.items.filter(o=>o.id!==selected);selected=null;}),'room-danger'));
  editor.append(editTitle,editFields,move);furniture.append(editor);
  const list=html('ul',{class:'room-list'}),total=html('strong');
  const inventory=tabs('٣. قائمة الأثاث والميزانية','الأسعار تدخلها بنفسك، وليست عروضًا من متاجر. تقدر تختار القطعة من القائمة لتعديلها.');
  inventory.append(list,total);
  const project=tabs('٤. حفظ وتصدير','المخططات تحفظ على هذا المتصفح فقط. الصورة وقائمة الأثاث قابلة للتنزيل بدون رفع بيانات.');
  const name=input('text',s.title);name.maxLength=50;
  const chooser=select([]), projectRow=row();
  const download=(blob,file)=>{const url=URL.createObjectURL(blob),a=html('a',{href:url,download:file});document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),60000);};
  const projectName=()=> (name.value.trim()||s.title||'تصميم الغرفة').slice(0,50);
  const exportImage=()=>{const view=board.cloneNode(true);renderBoard(view,true);view.setAttribute('width',svgWidth);view.setAttribute('height',svgHeight);
    const blob=new Blob([new XMLSerializer().serializeToString(view)],{type:'image/svg+xml;charset=utf-8'}),url=URL.createObjectURL(blob),img=new Image();
    img.onload=()=>{try{const canvas=document.createElement('canvas');canvas.width=svgWidth*2;canvas.height=svgHeight*2;canvas.getContext('2d').drawImage(img,0,0,canvas.width,canvas.height);canvas.toBlob(p=>{if(p)download(p,projectName()+'.png');else download(blob,projectName()+'.svg');});}catch{download(blob,projectName()+'.svg');}finally{URL.revokeObjectURL(url);}};
    img.onerror=()=>{URL.revokeObjectURL(url);download(blob,projectName()+'.svg');};img.src=url;
  };
  projectRow.append(field('اسم التصميم',name),btn('حفظ التصميم',()=>{
    s.title=projectName();const index=projects.findIndex(x=>x.title===s.title);
    if(index<0&&projects.length>=8){say('حفظت ٨ مخططات. احذف واحدًا أو اختر اسمًا موجودًا.');return;}
    if(index<0)projects.push(copy(s));else {if(!window.confirm('تحديث التصميم المحفوظ بهذا الاسم؟'))return;projects[index]=copy(s);}
    say(persist()?'تم الحفظ على هذا الجهاز.':'التخزين غير متاح؛ نزّل نسخة من التصميم.');renderProjects();chooser.value=String(index<0?projects.length-1:index);
  }),field('تصاميمك المحفوظة',chooser),btn('فتح',()=>{
    if(chooser.value===''||!projects[Number(chooser.value)])return;
    if(!window.confirm('فتح التصميم المحفوظ بدل الحالي؟ يمكنك التراجع.'))return;
    change(()=>{s=copy(projects[Number(chooser.value)]);selected=null;});say('فُتح التصميم.');}),btn('حذف المحفوظ',()=>{
    if(chooser.value===''||!projects[Number(chooser.value)]||!window.confirm('حذف النسخة المحفوظة المحددة؟ المخطط المفتوح يبقى.'))return;
    projects.splice(Number(chooser.value),1);persist();renderProjects();say('حُذفت النسخة المحفوظة.');}),btn('تنزيل صورة',exportImage),
    btn('تنزيل قائمة الأثاث',()=>download(new Blob([[projectName(),s.w+' × '+s.h+' سم',...s.items.map((o,i)=>(i+1)+'. '+titleOf(o)+' | '+o.w+' × '+o.h+' سم | '+o.price+' ر.س'),'المجموع التقريبي: '+s.items.reduce((a,o)=>a+o.price,0)+' ر.س'].join('\n')],{type:'text/plain;charset=utf-8'}),projectName()+'.txt')));
  project.append(projectRow);
  root.append(html('div',{class:'room-stamp'},'استوديو داخل الموسوعة'),h,intro,top,board,caption,status,settings,furniture,inventory,project);
  function renderProjects(){
    const v=chooser.value;chooser.replaceChildren(html('option',{value:''},'اختر تصميمًا'));
    projects.forEach((x,i)=>chooser.append(html('option',{value:i},x.title)));
    chooser.value=projects[Number(v)]&&v!==''?v:'';
  }
  const frame=27;
  function renderBoard(view,output=false){
    svgWidth=s.w+2*frame;svgHeight=s.h+2*frame+25;
    view.setAttribute('viewBox','0 0 '+svgWidth+' '+svgHeight);view.replaceChildren();
    const defs=svg('defs'), pattern=svg('pattern',{id:'room-surface',width:s.surface==='wood'?38:40,height:s.surface==='wood'?115:40,patternUnits:'userSpaceOnUse'});
    if(s.surface==='wood')pattern.append(svg('path',{d:'M0 0V115 M19 0v115 M0 46h19 M19 83h19',fill:'none',stroke:'#492e11','stroke-opacity':'.16','stroke-width':'1.5'}));
    if(s.surface==='tile')pattern.append(svg('path',{d:'M0 0V40H40',fill:'none',stroke:'#ffffff','stroke-opacity':'.57','stroke-width':'2'}));
    const mesh=svg('pattern',{id:'room-mesh',width:50,height:50,patternUnits:'userSpaceOnUse'});
    mesh.append(svg('path',{d:'M50 0H0V50',fill:'none',stroke:'#263e45','stroke-opacity':'.24','stroke-dasharray':'3 4'}));
    defs.append(pattern,mesh);view.append(defs,
      svg('rect',{width:'100%',height:'100%',fill:'#f8f4eb'}),
      svg('rect',{x:frame-5,y:frame-5,width:s.w+10,height:s.h+10,rx:6,fill:s.wall,stroke:'#46554c','stroke-width':5}));
    const layer=svg('g',{transform:'translate('+frame+' '+frame+')'});view.append(layer);
    layer.append(svg('rect',{width:s.w,height:s.h,fill:s.floor}),svg('rect',{width:s.w,height:s.h,fill:'url(#room-surface)'}));
    if(s.grid)layer.append(svg('rect',{width:s.w,height:s.h,fill:'url(#room-mesh)'}));
    const visible=s.before&&!output?s.items.filter(o=>o.kind==='door'||o.kind==='window'):s.items;
    const ordered=[...visible].sort((a,b)=>Number(b.kind==='rug')-Number(a.kind==='rug'));
    for(const o of ordered){
      const [bw,bh]=dimension(o),group=svg('g',{transform:'translate('+(o.x+bw/2)+' '+(o.y+bh/2)+') rotate('+o.rot+')'});
      const g=svg('g',{transform:'translate('+(-o.w/2)+' '+(-o.h/2)+')'});
      const edge=!output&&o.id===selected?'#126a51':'#3d3832';
      const shape=svg('rect',{width:o.w,height:o.h,rx:Math.min(o.kind==='rug'?4:9,o.w/3,o.h/3),fill:o.tone,stroke:edge,'stroke-width':!output&&o.id===selected?4:1.5});
      g.append(shape);
      if(o.kind==='bed'||o.kind==='sofa'||o.kind==='chair'){
        const b=o.kind==='bed'?17:9;
        g.append(svg('rect',{x:b,y:b,width:Math.max(1,o.w-2*b),height:Math.max(1,Math.min(25,o.h/4)),rx:5,fill:'#fff','fill-opacity':'.49'}));
        if(o.kind==='bed')g.append(svg('path',{d:'M0 '+Math.round(o.h*.35)+'h'+o.w,stroke:'#fff','stroke-opacity':'.6','stroke-width':'3'}));
      }else if(o.kind==='window')g.append(svg('path',{d:'M0 '+o.h/2+'H'+o.w,stroke:'#ecffff','stroke-width':'2'}));
      else if(o.kind==='door')g.append(svg('path',{d:'M0 '+o.h/2+'H'+o.w,stroke:'#fff','stroke-opacity':'.85','stroke-width':'2','stroke-dasharray':'4 3'}));
      else if(o.kind==='rug')g.append(svg('rect',{x:4,y:4,width:o.w-8,height:o.h-8,rx:3,fill:'none',stroke:'#fff','stroke-opacity':'.68','stroke-dasharray':'3 3'}));
      if(o.h>=27&&o.w>=32){
        const label=o.w<65?catalog[o.kind][4]:titleOf(o);
        g.append(svg('text',{x:o.w/2,y:o.h/2+5,fill:'#242923',stroke:'#ffffff','stroke-width':'2','stroke-opacity':'.75','paint-order':'stroke','text-anchor':'middle','font-family':'Arial, sans-serif','font-size':Math.min(16,o.h/2),direction:'rtl'},label));
      }
      group.append(g);layer.append(group);
      if(!output){group.setAttribute('data-room-piece',o.id);group.setAttribute('aria-label',titleOf(o));group.classList.add('room-piece');}
    }
    if(s.light==='night')layer.append(svg('rect',{width:s.w,height:s.h,fill:'#472811','fill-opacity':'.23','pointer-events':'none'}));
    view.append(svg('text',{x:svgWidth/2,y:svgHeight-12,'text-anchor':'middle','font-size':'13','font-family':'Arial, sans-serif',fill:'#31483d'},s.w+' × '+s.h+' cm'));
  }
  function point(event){
    const p=board.createSVGPoint();p.x=event.clientX;p.y=event.clientY;
    const matrix=board.getScreenCTM();return matrix?p.matrixTransform(matrix.inverse()):p;
  }
  board.addEventListener('pointerdown',ev=>{
    if(ev.button!==0||s.before||drag)return;
    const target=ev.target.closest('[data-room-piece]');if(!target)return;
    selected=Number(target.dataset.roomPiece);const o=active(),p=point(ev);if(!o)return;
    drag={id:ev.pointerId,x:p.x,y:p.y,startX:o.x,startY:o.y,moved:false};
    board.setPointerCapture(ev.pointerId);render();
  });
  board.addEventListener('pointermove',ev=>{
    const o=active();if(!drag||drag.id!==ev.pointerId||!o)return;
    const p=point(ev),dx=p.x-drag.x,dy=p.y-drag.y;
    if(!drag.moved){if(Math.abs(dx)+Math.abs(dy)<3)return;snapshot();drag.moved=true;}
    o.x=Math.round(drag.startX+dx);o.y=Math.round(drag.startY+dy);fit(o,s);renderBoard(board);
  });
  function end(ev){if(!drag||drag.id!==ev.pointerId)return;drag=null;persist();render();}
  board.addEventListener('pointerup',end);board.addEventListener('pointercancel',end);board.addEventListener('lostpointercapture',end);
  function render(){
    renderBoard(board);
    before.setAttribute('aria-pressed',String(s.before));grid.setAttribute('aria-pressed',String(s.grid));
    undo.disabled=!history.length;redo.disabled=!future.length;
    caption.textContent=(s.before?'قبل توزيع الأثاث · ':'')+'المساحة: '+(s.w*s.h/10000).toLocaleString('ar-SA',{maximumFractionDigits:2})+' م² · كل مربّع شبكة ٥٠ سم عند تفعيلها. هذا رسم تخطيطي، لا مخطط تنفيذ.';
    w.value=s.w;d.value=s.h;wall.value=s.wall;floor.value=s.floor;surface.value=s.surface;light.value=s.light;name.value=s.title;
    const o=active();editor.hidden=!o||s.before;
    if(o){editTitle.textContent='تعديل: '+titleOf(o);ow.value=o.w;oh.value=o.h;tone.value=o.tone;price.value=o.price;}
    list.replaceChildren();
    const sum=s.items.reduce((a,o)=>a+o.price,0);
    for(const v of s.items){const item=html('li');item.append(btn(titleOf(v)+' · '+cm(v.w)+' × '+cm(v.h)+' سم · '+(v.price?cm(v.price)+' ر.س':'بدون سعر'),()=>{selected=v.id;s.before=false;furniture.open=true;render();editTitle.scrollIntoView({block:'nearest'});}));list.append(item);}
    if(!s.items.length)list.append(html('li',{},'ما أضفت قطعًا بعد.'));
    total.textContent='المجموع التقريبي: '+cm(sum)+' ر.س';
  }
  renderProjects();render();
}
