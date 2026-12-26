'use strict';
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
class Node{
 constructor(){this.hidden=false;this.textContent='';this.children=[];this.classes=new Set();
 this.classList={toggle:(s,b)=>b?this.classes.add(s):this.classes.delete(s),remove:s=>this.classes.delete(s)};}
 append(...nodes){this.children.push(...nodes);}
 replaceChildren(...nodes){this.children=nodes;}
 addEventListener(){}
 setAttribute(){}
 focus(){this.wasFocused=true;}
 scrollIntoView(){this.scrolled=true;}
}
const nodes=new Map(), root=new Node(), activity={};
const document={documentElement:root,hidden:false,getElementById(id){if(!nodes.has(id))nodes.set(id,new Node());return nodes.get(id);},
 createElement:()=>new Node(),createDocumentFragment:()=>new Node(),createTextNode:(text)=>({textContent:text}),addEventListener(){}};
const window={Telegram:{WebApp:{ready(){},expand(){}}},crypto:require('node:crypto').webcrypto,AbortSignal,addEventListener(){}};
const sandbox=vm.createContext({document,window,Intl,navigator:{userAgent:'iPhone'},URLSearchParams,performance,location:{search:''},setInterval(){},setTimeout,clearTimeout,activity});
const run=script=>vm.runInContext(script,sandbox);
run(fs.readFileSync('bank.js','utf8'));
run(`state={phase:'lobby',stamp:'one',host:true,joined:true,count:1,points:0,total:30,round:0,
 canAnswer:false,chatLive:false,people:[{name:'خالد',host:true,score:0}],leaders:[],chat:[],options:[]};render();`);
assert(!root.classes.has('playing'));assert.equal(nodes.get('startComputer').hidden,false);
run("unlock=()=>{};request=(name)=>{activity.action=name;};");
nodes.get('startComputer').onclick();assert.equal(activity.action,'bank_start_computer');
run(`state={...state,phase:'reading',stamp:'two',round:1,count:2,canAnswer:true,chatLive:true,
 people:[{name:'خالد',host:true,score:0},{name:'الكمبيوتر',computer:true,score:0}]};render();`);
assert(root.classes.has('playing'));assert(nodes.get('startComputer').hidden);
const list=nodes.get('people').children[0].children;
assert.equal(list[0].children[0].children[0].textContent,'خالد');
assert.equal(list[0].children[0].children[1].textContent,'مدير اللعبة');
assert.equal(list[1].children[0].children[0].textContent,'🖥️ الكمبيوتر');
nodes.get('count').onclick();assert(nodes.get('players').wasFocused&&nodes.get('players').scrolled);
const card=fs.readFileSync('bank.html','utf8');
assert(card.includes('<h1>بنك الأسئلة</h1>'));
assert(card.includes('ابدأ ضد الكمبيوتر'));
assert(fs.readFileSync('bank.css','utf8').includes('/bank/studio-live.webp'));
const image=fs.readFileSync('bank_studio_live.webp');
assert.equal(image.subarray(8,12).toString(),'WEBP');
console.log('PASS lobby preserved, light theme at start, named roster, roster navigation, computer button and studio artwork');
