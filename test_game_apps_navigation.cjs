'use strict';
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const read=name=>fs.readFileSync(path.join(__dirname,name),'utf8');
function prepare(name,fixture,result=false){
 const js=read(name+'.js'),at=js.lastIndexOf('window.AppsNavigation?.beforeLeave(');
 assert.ok(at>=0);
 const events=[];let guard;
 const scope={busy:false,running:true,active:true,terminal:false,room:'match1',tg:{initData:'test'},queued:[],queue:[],poll:null,stateRead:null,actionPending:false,pending:0,
  state:null,previous:null,screen:'lobby',xoCells:[],xoWinner:()=>false,remaining:()=>2000,
  navigationAction:null,notice(text){events.push(text)},tell(text){events.push(text)},say(text){events.push(text)},
  $:()=>({set textContent(text){events.push(text)}}),
  window:{AppsNavigation:{beforeLeave(cb){guard=cb},confirm(text){events.push(text);return Promise.resolve(result)}}},
  ...fixture
 };
 vm.runInNewContext(js.slice(at),scope);
 return {guard,events};
}
const pages=['arena','bank','pool','carrom','hockey','farm','farm_guide','arcade_lobby','color_control'];
for(const name of pages){
 const html=read(name+'.html');
 assert.match(html,/<a class="apps-back" href="\/apps\/" data-apps-back>/);
 assert.ok(html.indexOf('telegram-web-app.js')<html.indexOf('/apps/navigation.js'));
 assert.ok(html.indexOf('/apps/navigation.css')>=0);
 if(name!=='farm_guide')assert.ok(html.indexOf('/apps/navigation.js')<html.indexOf('main.js?v='));
}
async function allowed(name,fixture,result=false){return await prepare(name,fixture,result).guard()}
(async()=>{
 assert.equal(await allowed('arena',{previous:{kind:'xo',me:'X',phase:'board'}}),false);
 assert.equal(await allowed('arena',{previous:{kind:'million',controlStamp:'1',phase:'open'}},true),true);
 assert.equal(await allowed('arena',{previous:{kind:'million',phase:'finished',controlStamp:'1'}}),true);
 assert.equal(await allowed('arena',{previous:{kind:'million',phase:'open'}}),true);
 assert.equal(await allowed('arena',{busy:true,navigationAction:'join',previous:{kind:'xo',phase:'lobby'}},true),false);
 assert.equal(await allowed('bank',{state:{joined:true,phase:'open'}}),false);
 assert.equal(await allowed('bank',{state:{joined:true,phase:'cancelled'}}),true);
 assert.equal(await allowed('bank',{state:{joined:true,phase:'open'},running:false}),true);
 assert.doesNotMatch(read('bank.js'),/setTimeout\(\(\)=>tg\?\.close\(\),1250\)/);
 assert.equal(await allowed('pool',{state:{member:true,phase:'rolling'}}),false);
 assert.equal(await allowed('pool',{state:{member:true,phase:'finished'}}),true);
 assert.equal(await allowed('carrom',{state:{member:false,spectator:true,phase:'rolling'}}),true);
 assert.equal(await allowed('carrom',{state:{member:true,phase:'ready'}}),false);
 assert.equal(await allowed('hockey',{state:{member:false,spectator:true,phase:'playing'}}),true);
 assert.equal(await allowed('hockey',{state:{member:true,phase:'playing'}}),false);
 assert.equal(await allowed('hockey',{state:{member:true,phase:'finished'}}),true);
 assert.equal(await allowed('color_control',{state:{mine:1,phase:'playing'}}),false);
 assert.equal(await allowed('color_control',{state:{mine:1,phase:'finished'}}),true);
 let cancelled=0;
 assert.equal(await allowed('color_control',{state:{mine:1,phase:'lobby'},postArena(action){assert.equal(action,'leave');cancelled++;return {ok:true};}},true),true);
 assert.equal(cancelled,1);
 assert.equal(await allowed('color_control',{state:{mine:1,phase:'lobby'},postArena(){throw Error('network');}},true),false);
 assert.equal(await allowed('color_control',{state:{mine:1,phase:'lobby'},postArena(){throw Error('must not cancel');}},false),false);

 let readOnly=new Set(['state']);
 assert.equal(await allowed('farm',{readonly:readOnly,foreground:new Map([['["plant",{}]',{}]])}),false);
 assert.equal(await allowed('farm',{readonly:readOnly,foreground:new Map([['["state",{}]',{}]])}),true);
 assert.equal(await allowed('arcade_lobby',{screen:'memory',game:{complete:false}}),false);
 assert.equal(await allowed('arcade_lobby',{screen:'memory',game:{complete:true}}),true);
 assert.equal(await allowed('arcade_lobby',{screen:'xo',xoCells:['X','']},true),true);
 console.log('PASS nine game page links, cancel/confirm guards, finished/spectator paths, in-flight writes and farm parking');
})().catch(e=>{console.error(e);process.exitCode=1});
