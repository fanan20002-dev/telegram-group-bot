'use strict';
const assert=require('node:assert/strict'), fs=require('node:fs'), vm=require('node:vm');
const source=fs.readFileSync('farm_tutorial.js','utf8');
const store=new Map();
function fixture(storage=store){
 let active;
 const nodes=new Map();
 function make(id){
  const n={open:false,hidden:id==='farmTutorialOpen',events:{},showModal(){this.open=true},close(){this.open=false},
   focus(){active=this},addEventListener(name,cb){this.events[name]=cb}};
  nodes.set(id,n);return n;
 }
 const el=id=>nodes.get(id)||make(id);
 const tabs=[];
 const document={querySelector(q){return {click(){tabs.push(q)}}},body:el('body'),getElementById:el,get activeElement(){return active||this.body}};
 const window={};
 const localStorage={getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)};
 vm.runInNewContext(source,{window,document,localStorage});
 return {el,tabs,open:id=>window.FarmTutorial.onState({me:{serial:id}})};
}
const fixture1=fixture();
const {el,open}=fixture1;
const dialog=el('farmTutorial'),launcher=el('farmTutorialOpen'),title=el('farmTutorialTitle');
const next=el('farmTutorialNext'),skip=el('farmTutorialSkip'),back=el('farmTutorialBack');
assert.equal(launcher.hidden,true);
open('bad');assert.equal(dialog.open,false);
open('0042');
assert.equal(launcher.hidden,false);assert.equal(dialog.open,true);
assert.match(title.textContent,/حيّاك/);assert.match(el('farmTutorialText').textContent,/أنا مساعدك/);assert.equal(next.textContent,'ابدأ التوجيه');
assert.equal(skip.textContent,'تخطّي');assert.equal(back.hidden,true);
skip.onclick();assert.equal(dialog.open,false);assert.equal(store.get('farmTutorial:v1:0042'),'seen');
open('0042');assert.equal(dialog.open,false);
launcher.onclick();assert.equal(dialog.open,true);assert.match(title.textContent,/ازرع/);
next.onclick();assert.match(title.textContent,/علف/);assert.equal(back.hidden,false);
el('farmTutorialTry').onclick();assert.equal(dialog.open,false);assert.deepEqual(fixture1.tabs,['#tabs [data-tab="animals"]']);
assert.match(launcher.textContent,/كمّل التوجيه/);
open('0042');assert.equal(dialog.open,false);
launcher.onclick();assert.match(title.textContent,/علف/);
back.onclick();assert.match(title.textContent,/ازرع/);
for(let i=0;i<4;i++)next.onclick();
assert.match(el('farmTutorialText').textContent,/١٬٥٠٠.*٣٠ يومًا.*٦٬٠٠٠/);
assert.match(el('farmTutorialText').textContent,/ينتهي التوجيه/);assert.equal(el('farmTutorialTry').hidden,true);
assert.equal(next.textContent,'ابدأ اللعب');next.onclick();assert.equal(dialog.open,false);
open('0042');assert.equal(dialog.open,false);
const reopened=fixture();reopened.open('0042');assert.equal(reopened.el('farmTutorial').open,false);
reopened.open('0043');assert.equal(reopened.el('farmTutorial').open,true);
reopened.el('farmTutorialNext').onclick();
assert.match(reopened.el('farmTutorialTitle').textContent,/ازرع/);
assert.equal(store.get('farmTutorial:v1:0043'),'seen');
reopened.el('farmTutorialNext').onclick();
reopened.el('farmTutorialNext').onclick();
assert.match(reopened.el('farmTutorialText').textContent,/٩ مساءً إلى ١ صباحًا/);
let prevented=false;
reopened.el('farmTutorial').events.cancel({preventDefault:()=>{prevented=true}});
assert(prevented);assert.equal(reopened.el('farmTutorial').open,false);
console.log('PASS farm onboarding: welcome, start, skip, persistence by serial, reopen, navigation, night and gift');
