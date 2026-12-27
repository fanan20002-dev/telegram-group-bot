const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const src=fs.readFileSync('arcade_lobby.js','utf8'), html=fs.readFileSync('arcade_lobby.html','utf8');
assert.match(html,/id="xoHear"[^>]*hidden/);
const node=()=>({hidden:true,dataset:{},children:[],classList:{toggle(){}},
 setAttribute(){},append(c){this.children.push(c)},replaceChildren(...cs){this.children=cs},removeAttribute(){}});
const dom=new Map(), get=id=>{if(!dom.has(id))dom.set(id,node());return dom.get(id)};
const requests=[], played=[], stop=[];
const button=node();button.dataset.game='xo_practice';
class Audio {
 constructor(){this.state='running'; this.destination={};this.currentTime=0}
 createOscillator(){return {frequency:{},start(){},stop(){},connect(){}}}
 createGain(){return {gain:{setValueAtTime(){},exponentialRampToValueAtTime(){}},connect(){}}}
 async decodeAudioData(buf){assert.equal(buf.byteLength,4);return {}}
 createBufferSource(){return {connect(){},disconnect(){},start(){played.push(true)},stop(){stop.push(true)}}}
}
const ctx={
 document:{hidden:false,getElementById:get,createElement:node,querySelector:get,querySelectorAll:s=>s==='[data-game]'?[button]:[],addEventListener(){}},
 location:{search:'?mode=solo',hash:''}, window:{AudioContext:Audio,Telegram:{WebApp:{initData:'stub',ready(){},expand(){}}},addEventListener(){}},
 localStorage:{},URLSearchParams,AbortSignal,Intl,performance,setInterval(){},setTimeout,clearTimeout,atob,
 fetch:async(_,opts)=>{const x=JSON.parse(opts.body);requests.push(x);
   const value=x.action==='xo_practice_audio'?{wav:'UklGRg=='}:x.action==='xo_practice'?{xoPractice:true}:{uniqueGameUsers:0};
   return {ok:true,json:async()=>value};
 },
};
(async()=>{
 vm.runInNewContext(src,ctx);
 await new Promise(setImmediate);button.onclick();await new Promise(setImmediate);
 assert.equal(get('xoHear').hidden,true);
 vm.runInNewContext('xoCells=["O","O","O","X","X","","","",""];drawXO()',ctx);
 await new Promise(setImmediate);
 assert.match(get('xoStatus').textContent,/فاز الكمبيوتر/);
 assert.equal(get('xoHear').hidden,false);
 assert.equal(requests.filter(r=>r.action==='xo_practice_audio').at(-1).outcome,'loss');
 assert.equal(played.length,1);
 get('xoHear').onclick();await new Promise(setImmediate);
 assert.equal(played.length,2);
 assert.equal(requests.filter(r=>r.action==='xo_practice_audio').length,1,'second play uses same cached voice');
 get('xoAgain').onclick();assert.equal(stop.length,2);assert.equal(get('xoHear').hidden,true);
 console.log('PASS Arabic XO voice endpoint, audio decode, retry, cache, and round reset');
})().catch(e=>{console.error(e);process.exitCode=1});
