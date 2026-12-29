;(() => {
  const studio=$('roomStudio');
  if(!studio||C.length!==18)return;
  const id=C.length, title='غرفتك بذوقك';
  C.push([title,'🛋️']);
  const oldCats=cats, oldRender=render;
  cats=function(){
    oldCats();
    const label=$('cats').lastElementChild?.querySelector('.category-count');
    if(label)label.textContent='استوديو تفاعلي';
  };
  render=function(){
    const active=category===id;
    studio.hidden=!active;$('random').hidden=active;$('queryWrap').hidden=active;
    if(!active){oldRender();return;}
    $('listTitle').textContent=title;
    $('regionLabel').hidden=true;
    $('balanceNote').hidden=true;
    $('more').hidden=true;
    $('cards').replaceChildren();
    if(studio.dataset.ready||studio.dataset.loading)return;
    studio.dataset.loading='1';studio.textContent='نجهّز استوديو الغرفة…';
    import('/dir3/room.js?v=20261229-room').then(m=>{studio.replaceChildren();m.mountRoom(studio)})
      .catch(()=>{delete studio.dataset.ready;studio.replaceChildren(button('تعذّر فتح الاستوديو؛ حاول ثانية',render));})
      .finally(()=>{delete studio.dataset.loading});
  };
  cats();
})();
