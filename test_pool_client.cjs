const test=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm')
const dom=new Map(),painted=[]
const classList={toggle(){}}
const shader={addColorStop(){}}
const canvas=new Proxy({}, {get(obj,k){return obj[k]??((...a)=>{painted.push(k);if(k==='createRadialGradient'||k==='createLinearGradient')return shader})}})
function node(id){
 return {id,textContent:'',value:'',dataset:{},classList,hidden:false,disabled:false,children:[],
 setAttribute(){},replaceChildren(...children){this.children=children},
 getContext(){return canvas},getBoundingClientRect(){return {left:0,top:0,width:380,height:190}}}
}
function el(id){if(!dom.has(id))dom.set(id,node(id));return dom.get(id)}
const actionButtons=['computer','human','join','invite','cancel','pause','resume','resign','replay'].map(x=>{el(x).dataset.action=x;return el(x)})
const document={hidden:false,getElementById:el,createElement:node,querySelectorAll:()=>actionButtons,addEventListener(){}}
let now=1000,jobs=[],hits=[],seenChat=false;
let fixture={room:'mock',phase:'lobby',rev:1,shotSeq:0,host:true,member:true,mode:null,count:1,myName:'خالد',otherName:'',turn:true,turnName:'خالد',ballInHand:true,breaking:true,balls:[[0,140,210],[2,510,210],[8,615,210]],left:90,note:'اختر الخصم'};
const x=vm.createContext({window:{Telegram:{WebApp:{initData:'test',showConfirm(m,cb){cb(true)}}}},document,URLSearchParams,location:{search:'?room=mock',href:'https://example.com/pool/?room=mock'},history:{replaceState(){}},URL,AbortSignal,Uint8Array,atob,
 requestAnimationFrame(fn){jobs.push(fn)},performance:{now:()=>now},setTimeout(){return 1},clearTimeout(){},Option:class{constructor(label,value){this.textContent=label;this.value=value}},localStorage:{},
 fetch:async(url,p)=>{
  const b=JSON.parse(p.body)
  if(b.action==='computer')fixture={...fixture,phase:'ready',mode:'computer',otherName:'الكمبيوتر',count:2,left:90,rev:2}
  if(b.action==='shoot'){
   hits.push(b)
   fixture={...fixture,breaking:false,shotSeq:1,phase:'ready',rev:3,group:'solids',ballInHand:false,balls:[[0,270,190],[8,615,210]],note:'سقطت كرة'}
  }
  if(b.action==='pause')fixture={...fixture,phase:'paused',rev:4}
  if(b.action==='resume')fixture={...fixture,phase:'ready',rev:5,mode:'human',otherName:'أحمد',chat:[]}
  if(b.action==='chat'){seenChat=b.text==='أهلًا';fixture={...fixture,chat:[{mine:true,text:b.text}]}}
  if(b.action==='resign')fixture={...fixture,phase:'finished',result:{won:false,hasWinner:true,name:'أحمد',points:2,reason:'انسحب لاعب'},canReplay:true}
  return {ok:true,json:async()=>fixture}
 }
})
vm.runInContext(fs.readFileSync('pool.js','utf8'),x)
const idle=()=>new Promise(r=>setImmediate(r))
;(async()=>{
 await idle();test.equal(el('computer').hidden,false)
 el('computer').onclick();await idle();test.equal(el('game').hidden,false);test.equal(el('theirName').textContent,'الكمبيوتر')
 jobs.shift()(now);test.ok(painted.includes('arc'))
 el('table').onpointerdown({clientX:220,clientY:90});el('shoot').onclick();await idle()
 test.equal(hits.length,1);test.equal(hits[0].rev,2);test.equal(typeof hits[0].angle,'number');test.ok(hits[0].power>=.08)
 test.ok(el('hint').textContent.includes('حدّد'));test.ok(el('ball').children.some(o=>o.value==='8'))
 el('pause').onclick();await idle();test.equal(el('resume').hidden,false)
 el('resume').onclick();await idle();test.equal(el('chat').hidden,false)
 el('message').value='أهلًا';el('chatForm').onsubmit({preventDefault(){}});await idle()
 test.equal(seenChat,true);test.equal(el('messages').children[0].textContent,'أهلًا')
 el('resign').onclick();await idle()
 test.equal(el('result').hidden,false);test.match(el('resultTitle').textContent,/أحمد/);test.equal(el('replay').hidden,false)
 console.log('PASS billiards client: opponent selection, canvas and shot, pause/resume, chat, result and replay')
})().catch(e=>{console.error(e);process.exitCode=1})
