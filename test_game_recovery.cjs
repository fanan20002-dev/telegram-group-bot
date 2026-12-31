'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('arcade_lobby.js','utf8');
async function launch(result,hash='#tgWebAppData=synthetic&tgWebAppVersion=8.0',solo=false){
 const node=()=>({hidden:true,value:'',childNodes:[],dataset:{},classList:{toggle(){}},setAttribute(){},removeAttribute(){},append(){},replaceChildren(){},addEventListener(){}});
 const nodes=new Map(), get=id=>{if(!nodes.has(id))nodes.set(id,node());return nodes.get(id)}, destinations=[];
 const ctx={document:{hidden:false,getElementById:get,createElement:node,querySelector:get,querySelectorAll:()=>[],addEventListener(){}},
 location:{search:solo?'?mode=solo':'?group=example',hash,assign:u=>destinations.push(u)},window:{Telegram:{WebApp:{initData:'synthetic',ready(){},expand(){}}},addEventListener(){}},
 localStorage:{},URLSearchParams,AbortSignal,setInterval(){},setTimeout,clearTimeout,Intl,performance,
 fetch:async(_,opts)=>({ok:true,json:async()=>JSON.parse(opts.body).action==='state'?{memory:null}:result})};
 vm.runInNewContext(source,ctx);await new Promise(r=>setImmediate(r));await vm.runInNewContext("request('launch')",ctx);return destinations;
}
async function farmRetry(){
 const src=fs.readFileSync('farm.js','utf8'),code=src.slice(src.indexOf('function audioGet('),src.indexOf('function playSound('));
 const c={audio:{decodeAudioData:async b=>b},audioCache:{},window:{AbortSignal},attempts:0,fetch:async()=>{c.attempts++;if(c.attempts===1)throw Error('network');return {ok:true,arrayBuffer:async()=>42}}};
 vm.createContext(c);vm.runInContext(code,c);assert.equal(await c.audioGet('wind'),null);assert.equal(await c.audioGet('wind'),42);
 assert.equal(await c.audioGet('wind'),42);assert.equal(c.attempts,2);
}
(async()=>{
 const hash='#tgWebAppData=synthetic&tgWebAppVersion=8.0';
 for(const [game,route] of Object.entries({xo:'arena',million:'arena',colors:'colors',pool:'pool',carrom:'carrom',ludo:'ludo',bank:'bank'})){
   assert.deepEqual(await launch({arena:'room123',game},hash),['/'+route+'/?room=room123'+hash]);
   assert.deepEqual(await launch({arena:'room123',game},'#unrelated'),['/'+route+'/?room=room123']);
 }
 assert.deepEqual(await launch({farm:true},hash),['/farm/?group=example'+hash]);
 assert.deepEqual(await launch({farm:true},hash,true),['/farm/?group=private'+hash]);
 assert.deepEqual(await launch({sealRoom:'1234567890abcdef12345678'},hash),['/seal/?group=example&room=1234567890abcdef12345678'+hash]);
 await farmRetry();console.log('PASS all lobby routes preserve same-origin Telegram context, unrelated fragment excluded, farm audio retries once and caches success');
})().catch(e=>{console.error(e);process.exitCode=1})
