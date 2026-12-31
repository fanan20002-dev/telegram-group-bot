;(() => {
  const library=$('novelLibrary');
  if(!library||C.length!==19)return;
  const id=C.length,title='الروايات';
  C.push([title,'🌙']);
  const oldCats=cats, oldRender=render;
  cats=function(){
    oldCats();
    const label=$('cats').children[id]?.querySelector('.category-count');
    if(label)label.textContent='مكتبة الروايات';
  };
  render=function(){
    const active=category===id;
    library.hidden=!active;
    if(!active){oldRender();return;}
    $('roomStudio').hidden=true;$('random').hidden=true;$('queryWrap').hidden=true;
    $('listTitle').textContent=title;$('regionLabel').hidden=true;$('balanceNote').hidden=true;$('more').hidden=true;
    $('cards').replaceChildren();
    if(!library.dataset.ready&&!library.dataset.loading)load();
  };
  const PAGE_STORAGE='dir3-novel-page-v1', CHAPTER_STORAGE='dir3-novel-chapter-v1', SIZE_STORAGE='dir3-novel-text-size-v1', MODE_STORAGE='dir3-novel-mode-v1';
  let books=[],opened=null,index=1,zoom=false,viewToken=0;
  const partCache=new Map();
  async function readPart(url,valid){
    if(partCache.has(url)){const item=partCache.get(url);partCache.delete(url);partCache.set(url,item);return item;}
    const response=await fetch(url,{cache:"no-cache"});if(!response.ok)throw Error("Part unavailable");
    const item=await response.json();if(!valid(item))throw Error("Incomplete part");
    partCache.set(url,item);if(partCache.size>32)partCache.delete(partCache.keys().next().value);return item;
  }
  const textArray=(item,min=1)=>Array.isArray(item)&&item.length>=min&&item.every(t=>typeof t==="string"&&t.trim());
  // The server exposes only published, allowlisted files. Validate each record
  // independently so one new or malformed entry cannot hide the whole library.
  function validBook(b){
    if(!b||typeof b.id!=='string'||!(/^[a-z][a-z0-9-]{0,39}$/).test(b.id)
      ||typeof b.title!=='string'||!b.title.trim()||typeof b.summary!=='string'
      ||!Number.isSafeInteger(b.pages)||b.pages<30||b.pages>10000
      ||!Number.isSafeInteger(b.chapters)||b.chapters<1||b.chapters>10000
      ||!Number.isFinite(b.score)||b.score<0||b.score>5||!Number.isSafeInteger(b.votes)||b.votes<0
      ||typeof b.source!=='string')return false;
    if(b.pageLayout==='typeset-text'){
      return b.textAvailable===true&&/^https:\/\/www\.gutenberg\.org\/ebooks\/[1-9]\d*$/.test(b.source)
        &&['author','authorLife','sourceTitle'].every(k=>typeof b[k]==='string'&&b[k].trim());
    }
    return !b.pageLayout&&/^https:\/\/downloads\.hindawi\.org\/books\/\d+\.pdf$/.test(b.source)
      &&['translator','reviewer'].every(k=>typeof b[k]==='string');
  }

  const node=(tag,t)=>{const e=document.createElement(tag);if(t)e.textContent=t;return e;};
  const controls=()=>{const e=node('div');e.className='novel-controls';return e;};
  const fmt=x=>new Intl.NumberFormat('ar-SA',{maximumFractionDigits:2}).format(x);
  const notices=b=>b.notice||'فيها مطاردة حيوانات وتهديد بالافتراس غير دموي.';
  const current=(b)=>{try{return Math.max(1,Math.min(b.pages,Math.trunc(JSON.parse(localStorage.getItem(PAGE_STORAGE)||'{}')[b.id])||1))}catch{return 1}};
  const save=(b)=>{try{const v=JSON.parse(localStorage.getItem(PAGE_STORAGE)||'{}');v[b.id]=index;localStorage.setItem(PAGE_STORAGE,JSON.stringify(v));}catch{}};
  function showBooks(){
    opened=null;viewToken++;
    const intro=node('p',fmt(books.length)+' روايات مترجمة بجميع فصولها. اقرأ بخط واضح، واستأنف القراءة من آخر موضع على نفس الجهاز.');
    const list=node('div');list.className='novel-list';
    for(const b of books){
      const card=node('article'), info=node('p',b.summary);
      const score=node('p','★ '+fmt(b.score)+' من ٥ · '+fmt(b.votes)+' تقييمًا للعمل الأصلي');
      const pages=node('p',fmt(b.chapters)+' فصلًا · '+fmt(b.pages)+' صفحة قراءة');
      const hint=node('p',notices(b));hint.classList.add('novel-notice');
      card.append(node('h3',b.title),info,score,pages,hint);
      if(b.pageLayout==='typeset-text')card.append(node('p',b.editorNote||'ترجمة عربية جديدة للنص التاريخي الكامل.'));
      card.append(button((current(b)>1||chapterPos(b.id)>0)?'تابع القراءة':'ابدأ القراءة',()=>openReading(b),'btn'));
      list.append(card);
    }
    library.replaceChildren(intro,list);
  }
  function readState(key, fallback){
    try{return JSON.parse(localStorage.getItem(key)||'null')??fallback}catch{return fallback}
  }
  function writeState(key,value){try{localStorage.setItem(key,JSON.stringify(value))}catch{}}
  const chapterPos=id=>Math.max(0,Math.trunc(Number(readState(CHAPTER_STORAGE,{})?.[id]))||0);
  function openReading(b){return b.pageLayout==='typeset-text'&&readState(MODE_STORAGE,{})?.[b.id]==='pages'?openBook(b):b.textAvailable===true?openText(b):openBook(b);}
  function makeCredits(b, isText){
    const attribution=node('details'), details=node('summary','الطبعة والترخيص');
    if(b.pageLayout==='typeset-text'){
      attribution.append(details,node('p','تأليف: '+b.author+' ('+b.authorLife+'). صدر الأصل عام '+fmt(b.year)+'. '+(b.editorNote||'ترجمة عربية جديدة أعدتها موسوعة درع، عن النص التاريخي الكامل.')),
        node('p','المصدر: '+b.sourceTitle+'. الأصل في الملك العام في الولايات المتحدة والسعودية. الصفحات من تنضيد الترجمة الجديدة وليست صور الطبعة الإنجليزية أو ترجمة منشورة سابقة.'),
        node('p','التقييم للعمل الأصلي، Goodreads، بتاريخ '+b.ratingDate+'.'));
      return attribution;
    }
    const identities=node('p','تأليف: ثورنتون دبليو برجس · ترجمة: '+b.translator+' · مراجعة: '+b.reviewer+' · مؤسسة هنداوي، '+fmt(b.year)+'.');
    const rights=node('p',(isText?'نص الترجمة من النسخة الإلكترونية للناشر. تغيّر الخط وتنسيق العرض دون اختصار الفصول.':'عرض صفحات النص من الطبعة الأصلية بصيغة صور مضغوطة مع قصّ الهوامش وإزالة الصفحات الفارغة وتحسين التباين.')+' رخصة المشاع الإبداعي: نسب المصنّف ٤٫٠.');
    const link=node('a','نص الترخيص');link.href='https://creativecommons.org/licenses/by/4.0/';link.rel='noopener noreferrer';link.target='_blank';
    const source=node('a','الطبعة الأصلية');source.href=b.source;source.rel='noopener noreferrer';source.target='_blank';
    attribution.append(details,identities,rights,link,document.createTextNode(' · '),source);
    return attribution;
  }
  async function openText(b){
    if(b.pageLayout==='typeset-text')writeState(MODE_STORAGE,{...readState(MODE_STORAGE,{}),[b.id]:'chapters'});
    opened=b;
    const turn=++viewToken;
    const back=button('رجوع للروايات',()=>{showBooks();library.scrollIntoView({block:'start'});},'btn');
    const facsimile=button(b.pageLayout==='typeset-text'?'عرض صفحات الترجمة':'عرض صفحات النسخة الأصلية',()=>openBook(b),'btn');
    const h=node('h3',b.title);h.className='novel-book-title';h.tabIndex=-1;
    const status=node('p','يُحمّل نص الرواية…');status.setAttribute('role','status');
    const notice=node('p',notices(b));notice.className='novel-notice';
    library.replaceChildren(back,h,notice,status);
    library.scrollIntoView({block:'start'});h.focus({preventScroll:true});
    try{
      const prefix='/dir3/novels/text/'+b.id+'/';
      const chapters=await readPart(prefix+'index.json',x=>textArray(x)&&x.length===b.chapters);
      if(viewToken!==turn)return;
      let pos=Math.min(chapters.length-1,chapterPos(b.id));
      let size=Math.max(0,Math.min(2,Math.trunc(Number(readState(SIZE_STORAGE,1)))||0));
      const controls1=controls(), controls2=controls(), area=node('article');
      area.className='novel-reading';area.lang='ar';area.dir='rtl';area.tabIndex=-1;
      let select=node('select');select.setAttribute('aria-label','اختيار فصل القراءة');
      chapters.forEach((name,i)=>{const o=node('option',fmt(i+1)+' · '+name);o.value=i;select.append(o);});
      select.onchange=()=>go(Number(select.value));
      const counter=node('span');counter.setAttribute('aria-live','polite');
      const previous=button('الفصل السابق',()=>go(pos-1),'btn');
      const next=button('الفصل التالي',()=>go(pos+1),'btn');
      const smaller=button('تصغير الخط',()=>changeSize(-1),'btn');
      const larger=button('تكبير الخط',()=>changeSize(1),'btn');
      function changeSize(delta){
        size=Math.max(0,Math.min(2,size+delta));
        writeState(SIZE_STORAGE,size);drawSize();
      }
      function drawSize(){
        area.style.setProperty('--novel-reading-size',['1.23rem','1.45rem','1.74rem'][size]);
        smaller.disabled=size===0;larger.disabled=size===2;
      }
      let pending=0;
      async function go(n,scroll=true){
        const target=Math.max(0,Math.min(chapters.length-1,n));
        const token=++pending;
        select.disabled=previous.disabled=next.disabled=true;
        counter.textContent='جارٍ تحميل الفصل '+fmt(target+1)+'…';
        try{
          const [title,...paragraphs]=await readPart(prefix+(target+1)+'.json',x=>textArray(x,2)&&x[0]===chapters[target]);
          if(viewToken!==turn||token!==pending)return;
          pos=target;area.replaceChildren(node('h4',title),...paragraphs.map(t=>node('p',t)));
          writeState(CHAPTER_STORAGE,{...readState(CHAPTER_STORAGE,{}),[b.id]:pos});
          counter.textContent='الفصل '+fmt(pos+1)+' من '+fmt(chapters.length);
          if(scroll){area.scrollIntoView({block:'start'});area.focus({preventScroll:true});}
        }catch{
          if(viewToken!==turn||token!==pending)return;
          counter.textContent='تعذّر تحميل الفصل.';
          area.replaceChildren(node('p','تأكد من الاتصال ثم حاول مجددًا.'),button('أعد المحاولة',()=>go(target),'btn'));
        }finally{
          if(viewToken===turn&&token===pending){select.value=String(pos);select.disabled=false;previous.disabled=pos===0;next.disabled=pos===chapters.length-1;drawSize();}
        }
      }
      controls1.append(select,smaller,larger);
      controls2.append(previous,counter,next);
      library.replaceChildren(back,h,notice,controls1,area,controls2,facsimile,makeCredits(b,true));
      drawSize();void go(pos,false);
    }catch{
      if(viewToken!==turn)return;
      status.textContent=b.pageLayout==='typeset-text'?'ما قدرت أحمّل النص الآن. جرّب عرض الصفحات.':'ما قدرت أحمّل النص الآن. النسخة المصوّرة متاحة.';
      library.append(button('أعد المحاولة',()=>openText(b),'btn'),facsimile);
    }
  }
  async function openTypesetPages(b){
    writeState(MODE_STORAGE,{...readState(MODE_STORAGE,{}),[b.id]:'pages'});
    opened=b;index=current(b);const turn=++viewToken;
    const back=button('رجوع للروايات',()=>{showBooks();library.scrollIntoView({block:'start'});},'btn');
    const h=node('h3',b.title);h.className='novel-book-title';h.tabIndex=-1;
    const notice=node('p','صفحات من تنضيد الترجمة العربية الجديدة. '+notices(b));notice.className='novel-notice';
    const status=node('p','تُحمّل الصفحات…');status.setAttribute('role','status');
    library.replaceChildren(back,h,notice,status);
    library.scrollIntoView({block:'start'});h.focus({preventScroll:true});
    try{
      const prefix='/dir3/novels/pages/'+b.id+'/';
      let size=Math.max(0,Math.min(2,Math.trunc(Number(readState(SIZE_STORAGE,1)))||0));
      const nav=controls(), post=controls(), area=node('article');
      area.className='novel-reading';area.lang='ar';area.dir='rtl';area.tabIndex=-1;
      const counter=node('span');counter.setAttribute('aria-live','polite');
      const field=node('input');field.type='number';field.min='1';field.max=String(b.pages);field.setAttribute('aria-label','رقم الصفحة');
      const prev=button('السابقة',()=>go(index-1),'btn'),next=button('التالية',()=>go(index+1),'btn');
      const smaller=button('تصغير الخط',()=>changeSize(-1),'btn'),larger=button('تكبير الخط',()=>changeSize(1),'btn');
      const prev2=button('الصفحة السابقة',()=>go(index-1),'btn'),next2=button('الصفحة التالية',()=>go(index+1),'btn');
      function changeSize(delta){
        size=Math.max(0,Math.min(2,size+delta));writeState(SIZE_STORAGE,size);drawSize();
      }
      function drawSize(){
        area.style.setProperty('--novel-reading-size',['1.23rem','1.45rem','1.74rem'][size]);
        smaller.disabled=size===0;larger.disabled=size===2;
      }
      let pending=0;
      async function go(n,scroll=true){
        const target=Math.max(1,Math.min(b.pages,Math.trunc(n)||1));
        const token=++pending;
        prev.disabled=prev2.disabled=next.disabled=next2.disabled=true;
        counter.textContent='جارٍ تحميل صفحة '+fmt(target)+'…';
        try{
          const page=await readPart(prefix+target+'.json',textArray);
          if(turn!==viewToken||token!==pending)return;
          index=target;save(b);
          area.replaceChildren(...page.map(t=>node(t.startsWith('الفصل ')&&t.includes(':')?'h4':'p',t)));
          counter.textContent='صفحة '+fmt(index)+' من '+fmt(b.pages);
          if(scroll){area.scrollIntoView({block:'start'});area.focus({preventScroll:true});}
        }catch{
          if(turn!==viewToken||token!==pending)return;
          counter.textContent='تعذّر تحميل الصفحة.';
          area.replaceChildren(node('p','تأكد من الاتصال ثم حاول مجددًا.'),button('أعد المحاولة',()=>go(target),'btn'));
        }finally{
          if(turn===viewToken&&token===pending){field.value=index;prev.disabled=prev2.disabled=index===1;next.disabled=next2.disabled=index===b.pages;drawSize();}
        }
      }
      field.addEventListener('keydown',e=>{if(e.key==='Enter')go(Number(field.value));});
      nav.append(prev,counter,next,smaller,larger);
      post.append(prev2,next2,field,button('انتقل للصفحة',()=>go(Number(field.value)),'btn'));
      library.replaceChildren(back,h,notice,nav,area,post,button('عرض النص حسب الفصول',()=>openText(b),'btn'),makeCredits(b,false));
      drawSize();void go(index,false);
    }catch{
      if(turn!==viewToken)return;
      status.textContent='تعذّر تحميل الصفحات.';
      library.append(button('أعد المحاولة',()=>openTypesetPages(b),'btn'),button('عرض النص حسب الفصول',()=>openText(b),'btn'));
    }
  }
  function openBook(b){
    if(b.pageLayout==='typeset-text')return openTypesetPages(b);
    viewToken++;
    opened=b;index=current(b);zoom=false;
    const attribution=makeCredits(b,false);
    const h=node('h3',b.title);h.className='novel-book-title';h.tabIndex=-1;
    const nav=controls(), post=controls(), figure=node('figure'), img=node('img'), loading=node('p');
    figure.className='novel-sheet';figure.append(img);img.decoding='async';
    const counter=node('span');counter.setAttribute('aria-live','polite');
    loading.className='novel-status';loading.setAttribute('role','status');
    const field=node('input');field.type='number';field.min='1';field.max=String(b.pages);field.setAttribute('aria-label','رقم الصفحة');
    const prev=button('السابقة',()=>go(index-1),'btn'),next=button('التالية',()=>go(index+1),'btn');
    const prev2=button('الصفحة السابقة',()=>go(index-1),'btn'),next2=button('الصفحة التالية',()=>go(index+1),'btn');
    const retry=button('أعد تحميل الصفحة',()=>draw(),'btn');retry.hidden=true;
    const zoomButton=button('تكبير النص',()=>{
      zoom=!zoom;figure.classList.toggle('novel-zoom',zoom);zoomButton.textContent=zoom?'تصغير النص':'تكبير النص';
      zoomButton.setAttribute('aria-pressed',String(zoom));
    },'btn');zoomButton.setAttribute('aria-pressed','false');
    img.onload=()=>{loading.textContent='';retry.hidden=true;img.hidden=false;};
    img.onerror=()=>{loading.textContent='تعذّر تحميل الصفحة.';retry.hidden=false;img.hidden=true;};
    function draw(){
      counter.textContent='صفحة '+fmt(index)+' من '+fmt(b.pages);
      field.value=index;prev.disabled=prev2.disabled=index===1;next.disabled=next2.disabled=index===b.pages;
      img.alt=b.title+'، '+counter.textContent;
      img.hidden=true;loading.textContent='تُحمّل الصفحة…';retry.hidden=true;
      const url='/dir3/novels/pages/'+b.id+'/'+index+'.webp?v=1';
      if(img.getAttribute('src')===url)img.removeAttribute('src');
      img.src=url;
    }
    function go(i){index=Math.max(1,Math.min(b.pages,Math.trunc(i)||1));save(b);draw();h.scrollIntoView({block:'start'});}
    field.addEventListener('keydown',e=>{if(e.key==='Enter')go(Number(field.value));});
    nav.append(prev,counter,next,zoomButton);
    post.append(prev2,next2,field,button('انتقل للصفحة',()=>go(Number(field.value)),'btn'));
    const notice=node('p',notices(b));notice.classList.add('novel-notice');
    library.replaceChildren(button('رجوع للروايات',()=>{showBooks();library.scrollIntoView({block:'start'});},'btn'),h,notice,nav,loading,retry,figure,post,attribution);
    if(b.textAvailable===true)library.append(button('عرض النص بالخط الجديد',()=>openText(b),'btn'));
    draw();library.scrollIntoView({block:'start'});h.focus({preventScroll:true});
  }
  async function load(){
    library.dataset.loading='1';library.textContent='نجهّز قائمة الروايات…';
    try {
      const r=await fetch('/dir3/novels/catalog.json?v=2',{cache:'no-cache'});
      if(!r.ok)throw Error('Catalog');
      const rows=await r.json();
      if(!Array.isArray(rows))throw Error('Catalog');
      const seen=new Set();
      const accepted=rows.filter(b=>validBook(b)&&!seen.has(b.id)&&!!seen.add(b.id));
      if(!accepted.length)throw Error('Catalog');
      books=accepted;library.dataset.ready='1';showBooks();
    }catch{library.replaceChildren(button('تعذّر التحميل؛ حاول ثانية',load,'btn'));}
    finally{delete library.dataset.loading;}
  }
  document.addEventListener('DOMContentLoaded',()=>{
    window.AppsNavigation?.beforeLeave(()=>{
      if(category!==id)return true;
      if(opened){showBooks();library.scrollIntoView({block:'start'});return false;}
      return true;
    });
  },{once:true});
  cats();
})();
