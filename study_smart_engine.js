/* Deterministic local-only flashcards. This module never uses network or DOM. */
'use strict';
((root,factory)=>{const api=factory();if(typeof module==='object'&&module.exports)module.exports=api;else root.StudySmart=api})(globalThis,()=>{
 const MAX_CARDS=500,MAX_DECKS=50,DAY=86400000;
 const text=(v,max)=>typeof v==='string'?v.trim().slice(0,max):'';
 const safeInt=(n,max=1e7)=>Number.isSafeInteger(n)&&n>=0&&n<=max?n:0;
 const id=()=>globalThis.crypto?.randomUUID?.()||'s'+Date.now().toString(36)+Math.random().toString(36).slice(2);
 function empty(){return {version:1,decks:[{id:'default',name:'المجموعة الأولى'}],cards:[],selected:'default',sessions:0}}
 function cleanState(raw){
  if(!raw||raw.version!==1||!Array.isArray(raw.decks)||!Array.isArray(raw.cards)||raw.decks.length>MAX_DECKS||raw.cards.length>MAX_CARDS)throw Error('نسخة احتياطية غير صالحة أو تتجاوز السعة.');
  const decks=[],known=new Set();
  for(const x of raw.decks){const key=text(x?.id,80),name=text(x?.name,80);if(!key||!name||known.has(key)||!/^[-\w]+$/.test(key))throw Error('مجموعة غير صالحة.');known.add(key);decks.push({id:key,name})}
  if(!decks.length)throw Error('لا توجد مجموعات في النسخة.');
  const cards=[],ids=new Set();
  for(const x of raw.cards){const key=text(x?.id,80),q=text(x?.q,400),a=text(x?.a,1200);if(!key||!q||!a||ids.has(key)||!known.has(x?.deck)||!/^[-\w]+$/.test(key))throw Error('بطاقة غير صالحة.');ids.add(key);cards.push({id:key,deck:x.deck,q,a,correct:safeInt(x.correct),wrong:safeInt(x.wrong),stage:safeInt(x.stage,6),due:safeInt(x.due,8640000000000000),last:safeInt(x.last,8640000000000000)})}
  return {version:1,decks,cards,selected:known.has(raw.selected)?raw.selected:decks[0].id,sessions:safeInt(raw.sessions)}
 }
 function newCard(deck,q,a,now=Date.now()){q=text(q,400);a=text(a,1200);if(!q||!a)throw Error('اكتب السؤال والجواب.');return {id:id(),deck,q,a,correct:0,wrong:0,stage:0,due:now,last:0}}
 function extract(input){
  const out=[],seen=new Set(),lines=String(input||'').slice(0,24000).split(/\r?\n/).map(x=>x.trim().replace(/^[•●▪–-]\s*/,'').replace(/^\d+[.)]\s*/, '')).filter(Boolean);
  const add=(q,a)=>{q=text(q,400);a=text(a,1200);const k=q+'\u0000'+a;if(q&&a&&!seen.has(k)&&out.length<80){seen.add(k);out.push({q,a})}};
  for(let i=0;i<lines.length&&out.length<80;i++){
   const line=lines[i];
   let pair=line.match(/^(.{2,160}?)\s*(?:\||\t|:|：|\s—\s)\s*(.{1,1200})$/);
   if(pair){let q=pair[1].replace(/^سؤال\s*[:：]?\s*/,'');let a=pair[2].replace(/^(?:جواب|الإجابة|الجواب)\s*[:：]\s*/,'');if(!/[؟?]$/.test(q))q='ما المقصود بـ '+q+'؟';add(q,a);continue}
   if(/[؟?]$/.test(line)&&lines[i+1]&&!/[؟?]$/.test(lines[i+1])){add(line,lines[++i].replace(/^(?:جواب|الإجابة|الجواب)\s*[:：]\s*/,''));continue}
   for(const sentence of line.split(/(?<=[.!؟؛])\s+/u)){
    if(sentence.length<18||sentence.length>400)continue;
    const words=[...sentence.matchAll(/[\p{L}\p{N}]{4,}/gu)].filter(m=>!['التي','الذي','الذين','لهذا','أيضًا','عندما','بشكل','يمكن','يكون','هناك','أثناء','ولكن','وهذا','أخرى','والتي'].includes(m[0]));
    if(!words.length)continue;
    const word=words.slice().sort((a,b)=>b[0].length-a[0].length)[0];
    const q='أكمل العبارة: '+sentence.slice(0,word.index)+'_____ '+sentence.slice(word.index+word[0].length).trimStart();
    add(q,word[0]);
   }
  }
  return out
 }
 function answer(card,grade,now=Date.now()){
  const c={...card,last:now};if(grade===0){c.wrong++;c.stage=0;c.due=now+10*60000}
  else if(grade===1){c.correct++;c.stage=Math.max(1,c.stage-1);c.due=now+DAY}
  else {c.correct++;c.stage=Math.min(6,c.stage+1);c.due=now+[0,1,3,7,14,30,60][c.stage]*DAY}
  return c
 }
 function shuffle(arr,rng=Math.random){const a=[...arr];for(let i=a.length-1;i>0;i--){let j=Math.floor(rng()*(i+1));[a[i],a[j]]=[a[j],a[i]]}return a}
 function choices(card,pool,rng=Math.random){const other=[...new Set(pool.map(c=>c.a).filter(a=>a!==card.a))];if(!other.length)return [];return shuffle([card.a,...shuffle(other,rng).slice(0,3)],rng)}
 function stats(cards,now=Date.now()){const correct=cards.reduce((n,c)=>n+c.correct,0),wrong=cards.reduce((n,c)=>n+c.wrong,0);return {total:cards.length,due:cards.filter(c=>c.due<=now).length,correct,wrong,mastered:cards.filter(c=>c.stage>=3).length,accuracy:correct+wrong?Math.round(100*correct/(correct+wrong)):null}}
 return {MAX_CARDS,MAX_DECKS,DAY,id,empty,cleanState,newCard,extract,answer,shuffle,choices,stats}
});
