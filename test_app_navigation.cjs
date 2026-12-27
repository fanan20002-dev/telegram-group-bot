'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const source=fs.readFileSync('app_navigation.js','utf8');
function mock({telegram=true,hash='#tgWebAppData=fixture&tgWebAppVersion=8.0'}={}){
 const visited=[],state={show:0,back:null},events={},attrs={};
 const link={closest(){return null;},setAttribute(k,v){attrs[k]=v;},
   addEventListener(k,fn){events[k]=fn;}};
 const win={addEventListener(){},confirm(){return false;}};
 if(telegram)win.Telegram={WebApp:{close(){throw Error('Must not close Telegram');},
   BackButton:{show(){state.show++;},onClick(fn){state.back=fn;}}}};
 vm.runInNewContext(source,{window:win,document:{querySelectorAll(){return [link];}},
   location:{hash,search:'?group=not-for-hub',replace(next){visited.push(next);}}});
 return {win,state,attrs,visited,click(){
   let prevented=false;events.click({preventDefault(){prevented=true;}});
   assert.ok(prevented);
 }};
}
function viewport(version='8.0',active=false){
 const calls=[],events={},insets={},classes={};
 const tg={initData:'test',platform:'ios',isFullscreen:active,
   isVersionAtLeast(v){return Number(version)>=Number(v);},
   requestFullscreen(){calls.push('fullscreen');},disableVerticalSwipes(){calls.push('disableSwipes');},
   expand(){calls.push('expand');},onEvent(k,fn){events[k]=fn;},
   safeAreaInset:{top:47,left:0},contentSafeAreaInset:{top:33,left:4}};
 const root={classList:{toggle(k,v){classes[k]=v;}},style:{setProperty(k,v){insets[k]=v;}}};
 vm.runInNewContext(source,{window:{Telegram:{WebApp:tg}},document:{readyState:'complete',documentElement:root,querySelectorAll:()=>[]}});
 return {calls,tg,events,insets,classes};
}
const tick=()=>new Promise(r=>setImmediate(r));
(async()=>{
 for(const file of ['academic_ui.html','student_ui.html','notes_ui.html','memory.html','card_studio_assets/index.html']){
   const html=fs.readFileSync(file,'utf8');
   assert.match(html,/<a class="apps-back" href="\/apps\/" data-apps-back>/,file);
   assert.match(html,/\/apps\/navigation\.js\?v=1/,file);
   assert.match(html,/\/apps\/navigation\.css\?v=1/,file);
 }
 assert.match(fs.readFileSync('app_navigation.css','utf8'),/\.tg-fullscreen\.tg-ios body\{\s*padding-top:max\(96px/);
 const fresh=viewport();
 assert.deepEqual(fresh.calls,['disableSwipes','fullscreen']);
 fresh.tg.isFullscreen=true;fresh.events.fullscreenChanged();
 assert.equal(fresh.classes['tg-fullscreen'],true);
 assert.equal(fresh.classes['tg-ios'],true);
 assert.equal(fresh.insets['--apps-inset-top'],'80px');
 assert.equal(fresh.insets['--apps-inset-left'],'4px');
 fresh.tg.isFullscreen=false;fresh.events.fullscreenFailed();
 assert.equal(fresh.calls.at(-1),'expand');
 assert.deepEqual(viewport('7.7').calls,['disableSwipes','expand']);
 assert.deepEqual(viewport('6.1').calls,['expand']);
 assert.deepEqual(viewport('8.0',true).calls,['disableSwipes']);
 const clean=mock();
 assert.equal(clean.state.show,1);
 assert.equal(clean.attrs.href,'/apps/#tgWebAppData=fixture&tgWebAppVersion=8.0');
 await clean.state.back();
 assert.deepEqual(clean.visited,[clean.attrs.href]);
 const guest=mock({telegram:false,hash:'#https://external.test'});
 guest.click();await tick();
 assert.deepEqual(guest.visited,['/apps/']);
 const dirty=mock();let saved=false;
 dirty.win.AppsNavigation.beforeLeave(async()=>{await tick();return saved;});
 dirty.click();await dirty.state.back();await tick();
 assert.equal(dirty.visited.length,0);
 saved=true;
 dirty.click();await dirty.state.back();await tick();
 assert.equal(dirty.visited.length,1);
 const conflict=mock();
 conflict.win.AppsNavigation.beforeLeave(async()=>{throw Error('unsaved');});
 await conflict.state.back();assert.equal(conflict.visited.length,0);
 console.log('PASS shared app arrow and Telegram BackButton, launch fragment, and unsaved changes');
})().catch(e=>{console.error(e);process.exitCode=1;});
