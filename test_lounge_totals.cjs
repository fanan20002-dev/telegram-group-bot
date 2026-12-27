const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
const source=fs.readFileSync("arcade_lobby.js","utf8");
const html=fs.readFileSync("arcade_lobby.html","utf8");
assert.doesNotMatch(html,/id="count-[^"]+"/);
assert.match(html,/<p id="uniqueGameUsers"[^>]*hidden/);

async function exercise(solo){
 const node=()=>({hidden:true,value:"",childNodes:[],dataset:{},classList:{toggle(){}},
   setAttribute(){},removeAttribute(){},append(...children){this.childNodes.push(...children);},
   replaceChildren(...children){this.childNodes=children;},addEventListener(){}});
 const dom=new Map();
 const get=id=>{if(!dom.has(id))dom.set(id,node());return dom.get(id);};
 const game=node();game.dataset.game=solo?"xo_practice":"memory_start";
 const document={hidden:false,getElementById:get,createElement:node,querySelector:get,
   querySelectorAll:q=>q==="[data-game]"?[game]:[],addEventListener(){}};
 const calls=[];let gameUsers=0;
 const ctx={
   document,location:{search:solo?"?mode=solo":"?group=example",assign(){}},
   window:{Telegram:{WebApp:{initData:"test",ready(){},expand(){}}},addEventListener(){}},
   localStorage:{},URLSearchParams,AbortSignal,setInterval(){},setTimeout,clearTimeout,Intl,performance,
   fetch:async(_,opts)=>{
     const req=JSON.parse(opts.body);calls.push(req.action);
     if(req.action!=="state")gameUsers=1;
     return {ok:true,json:async()=>({memory:null,playerCounts:{farm:30,xo:20},uniqueGameUsers:gameUsers,xoPractice:req.action==="xo_practice"})};
   },
 };
 vm.runInNewContext(source,ctx);
 await new Promise(r=>setImmediate(r));
 assert.equal(dom.get("uniqueGameUsers").hidden,false);
 assert.equal(dom.get("uniqueGameUsers").textContent,"إجمالي مستخدمي الألعاب: ٠");
 game.onclick();
 await new Promise(r=>setImmediate(r));
 assert.equal(dom.get("uniqueGameUsers").textContent,"إجمالي مستخدمي الألعاب: ١");
 assert.deepEqual(calls,["state",solo?"xo_practice":"memory_start"]);
 if(solo)assert.equal(dom.get("soloXO").hidden,false);
}
(async()=>{await exercise(false);await exercise(true);console.log("PASS one total visible in group and solo views");})()
.catch(error=>{console.error(error);process.exitCode=1;});
