;(() => {
  const library=$('novelLibrary');
  if(!library||C.length!==19)return;
  const id=C.length,title='الروايات';
  C.push([title,'📚']);
  const oldCats=cats, oldRender=render;
  cats=function(){
    oldCats();
    const label=$('cats').children[id]?.querySelector('.category-count');
    if(label)label.textContent='الدفعة الأولى';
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
  const key='dir3-novel-page-v1';
  let books=[],opened=null,index=1,zoom=false;
  const node=(tag,t)=>{const e=document.createElement(tag);if(t)e.textContent=t;return e;};
  const controls=()=>{const e=node('div');e.className='novel-controls';return e;};
  const fmt=x=>new Intl.NumberFormat('ar-SA',{maximumFractionDigits:2}).format(x);
  const notices=b=>b.notice||'فيها مطاردة حيوانات وتهديد بالافتراس غير دموي.';
  const current=(b)=>{try{return Math.max(1,Math.min(b.pages,Math.trunc(JSON.parse(localStorage.getItem(key)||'{}')[b.id])||1))}catch{return 1}};
  const save=(b)=>{try{const v=JSON.parse(localStorage.getItem(key)||'{}');v[b.id]=index;localStorage.setItem(key,JSON.stringify(v));}catch{}};
  function showBooks(){
    opened=null;
    const intro=node('p','الدفعة الأولى: خمس روايات مترجمة كاملة. افتح كتابًا واقرأ صفحةً صفحة، وتابع من آخر صفحة على نفس الجهاز.');
    const list=node('div');list.className='novel-list';
    for(const b of books){
      const card=node('article'), info=node('p',b.summary);
      const score=node('p','★ '+fmt(b.score)+' من ٥ · '+fmt(b.votes)+' تقييمًا للعمل الأصلي');
      const pages=node('p',fmt(b.chapters)+' فصلًا · '+fmt(b.pages)+' صفحة قراءة');
      const hint=node('p',notices(b));hint.classList.add('novel-notice');
      card.append(node('h3',b.title),info,score,pages,hint,button(current(b)>1?'تابع القراءة':'ابدأ القراءة',()=>openBook(b),'btn'));
      list.append(card);
    }
    library.replaceChildren(intro,list);
  }
  function openBook(b){
    opened=b;index=current(b);zoom=false;
    const attribution=node('details'), details=node('summary','الطبعة والترخيص');
    const identities=node('p','تأليف: ثورنتون دبليو برجس · ترجمة: '+b.translator+' · مراجعة: '+b.reviewer+' · مؤسسة هنداوي، '+fmt(b.year)+'.');
    const rights=node('p','عرض صفحات النص من الطبعة الأصلية بصيغة صور مضغوطة مع قصّ الهوامش وإزالة الصفحات الفارغة وتحسين التباين. رخصة المشاع الإبداعي: نسب المصنّف ٤٫٠.');
    const link=node('a','نص الترخيص');link.href='https://creativecommons.org/licenses/by/4.0/';link.rel='noopener noreferrer';link.target='_blank';
    const source=node('a','الطبعة الأصلية');source.href=b.source;source.rel='noopener noreferrer';source.target='_blank';
    attribution.append(details,identities,rights,link,document.createTextNode(' · '),source);
    const h=node('h3',b.title);h.tabIndex=-1;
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
    draw();library.scrollIntoView({block:'start'});h.focus({preventScroll:true});
  }
  async function load(){
    library.dataset.loading='1';library.textContent='نجهّز قائمة الروايات…';
    try {
      const r=await fetch('/dir3/novels/catalog.json?v=1');
      if(!r.ok)throw Error('Catalog');
      const rows=await r.json();
      if(!Array.isArray(rows)||!rows.length||rows.some(b=>!b||!['paddy','reddy','bob','porky','blacky'].includes(b.id)||!Number.isSafeInteger(b.pages)||b.pages<30||typeof b.title!=='string'||!/^https:\/\/downloads\.hindawi\.org\/books\/\d+\.pdf$/.test(b.source)))throw Error('Catalog');
      books=rows;library.dataset.ready='1';showBooks();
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
