'use strict';
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path'),assert=require('node:assert/strict');
const file=name=>fs.readFileSync(path.join(__dirname,name),'utf8');
function element(tag){return {tag,hidden:false,children:[],dataset:{},attributes:{},value:'',textContent:'',
 append(...nodes){this.children.push(...nodes)},replaceChildren(...nodes){this.children=nodes},
 classList:{toggle(){}},setAttribute(k,v){this.attributes[k]=v},focus(){},select(){},setSelectionRange(){}}}
const deep=(node,p)=>node.children.flatMap(e=>[...(p(e)?[e]:[]),...deep(e,p)]);
const panel=element('section'),shared=[],copied=[],intervals=new Map();
let sequence=0,time=0;
const document={getElementById(id){return id==='roundInvite'?panel:null},createElement:element,addEventListener(){}};
const window={Telegram:{WebApp:{openTelegramLink:url=>shared.push(url)}}};
const timer={setInterval(f){const id=++sequence;intervals.set(id,f);return id},clearInterval(id){intervals.delete(id)}};
const ctx={window,document,navigator:{clipboard:{writeText(x){copied.push(x);return Promise.resolve()}}},URL,Intl,performance:{now:()=>time},...timer};
vm.runInNewContext(file('arena_invite.js'),ctx);
const invite=window.ArcadeInvite,code='ABCDEFGH',url='https://t.me/example_bot?start=arena_j'+code;
const clock=()=>deep(panel,n=>n.tag==='time')[0];
const buttons=()=>deep(panel,n=>n.tag==='button');
assert.equal(invite.show(null),false);
assert.equal(invite.show({code,url,left:240,remaining:2,waiting:true}),true);
assert.equal(clock().textContent,'٠٤:٠٠');assert.equal(clock().attributes.role,'timer');
assert.equal(deep(panel,n=>n.tag==='input')[0].value,url);
assert.equal(deep(panel,n=>n.tag==='output').length,0,'no code is exposed as an extra required step');
buttons()[0].onclick();buttons()[1].onclick();assert.deepEqual(copied,[url]);
assert.equal(new URL(shared[0]).searchParams.get('url'),url);
time=3500;for(const fn of intervals.values())fn();assert.equal(clock().textContent,'٠٣:٥٧');
invite.show({code,url,left:235,remaining:1,waiting:true});assert.equal(clock().textContent,'٠٣:٥٥');
time+=121000;for(const fn of intervals.values())fn();assert.equal(clock().textContent,'٠١:٥٤');assert.equal(buttons()[0].disabled,false);
time+=114000;for(const fn of intervals.values())fn();assert.equal(clock().textContent,'٠٠:٠٠');assert.equal(buttons()[0].disabled,true);assert.equal(intervals.size,0);
invite.show({code,url,left:30,remaining:null,waiting:false});assert.equal(clock().hidden,true);assert.equal(buttons()[0].disabled,false,'active join link remains usable');
assert.equal(invite.show({code,url:'https://t.me.example.org/a?start=arena_j'+code,left:22,waiting:true}),false);assert.equal(panel.hidden,true);
assert.equal(invite.show({code,url:'https://t.me/example_bot?start=arena_j12345678',left:22,waiting:true}),false);
assert.equal(invite.show({code,url:'https://t.me/example_bot/game?startapp=j_'+code,left:240,waiting:true}),true);
invite.show({code,url,left:90,remaining:null,waiting:true,used:true});assert.equal(buttons().length,0);assert.equal(clock().textContent,'٠١:٣٠');

async function landing(path,start='j_ABCDEFGH'){
 const records=[],nodes=Object.fromEntries(['gameJoinStatus','gameJoinRetry'].map(k=>[k,element(k)])),calls=[];
 const scope={window:{Telegram:{WebApp:{initData:'verified context',initDataUnsafe:{start_param:start}}}},document:{getElementById:id=>nodes[id]},location:{hash:'#tgWebAppData=secret',replace:s=>records.push(s)},
  fetch:async(_u,opt)=>{calls.push(opt);return {ok:true,json:async()=>({path})}}};
 vm.runInNewContext(file('game_join.js'),scope);await new Promise(resolve=>setImmediate(resolve));
 return {records,calls,nodes};
}
(async()=>{
 const ok=await landing('/pool/?room=ABCDEFGHIJKLMNOP');
 assert.deepEqual(ok.records,['/pool/?room=ABCDEFGHIJKLMNOP#tgWebAppData=secret']);
 const hockey=await landing('/hockey/?room=ABCDEFGHIJKLMNOP');
 assert.deepEqual(hockey.records,['/hockey/?room=ABCDEFGHIJKLMNOP#tgWebAppData=secret']);
 assert.equal(ok.calls[0].headers['X-Telegram-Init-Data'],'verified context');
 assert.deepEqual(JSON.parse(ok.calls[0].body),{action:'invite_link',code:'ABCDEFGH'});
 for(const path of ['//evil.example/pool/','/notes/?room=ABCDEFGHIJKLMNOP','/pool/?room=ABCDEFGHIJKLMNOP&next=https://evil.test','/pool/?room=%2f%2fevil.test']){
  const result=await landing(path);assert.equal(result.records.length,0);
 }
 const wrong=await landing('/pool/?room=ABCDEFGHIJKLMNOP','invalid');assert.equal(wrong.calls.length,0);
 console.log('PASS direct invite countdown, active and reserved links, copy/share, URL limits, signed named-app landing');
})().catch(e=>{console.error(e);process.exitCode=1});
