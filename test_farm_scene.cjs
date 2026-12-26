'use strict';
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const painted=[];
class Image {constructor(){this.complete=true;this.naturalWidth=80;this.naturalHeight=80;} }
const gradient=()=>({addColorStop(){}});
const context=new Proxy({
 createLinearGradient:gradient,createRadialGradient:gradient,
 getImageData:(_x,_y,w,h)=>({width:w,height:h,data:new Uint8ClampedArray(w*h*4).fill(250)}),
 drawImage(source){if(source.src)painted.push(source.src);},
 measureText(x){return {width:String(x).length*8};}
},{get(t,k){return k in t?t[k]:()=>{};}});
const canvas={width:960,height:530,getContext(){return context;},getBoundingClientRect(){return{left:0,top:0,width:960,height:530};}};
const window={};
const document={createElement(){return {getContext(){return context;}};}};
vm.runInNewContext(fs.readFileSync('farm_scene.js','utf8'),{window,document,Image,Math,WeakMap,Map,Uint8ClampedArray});
const scene=window.FarmScene;
const base={phase:'day',now:1700000000,visualNow:1700000000,buildings:{house:1,barn:1,store:1},field:4,plots:[{item:'wheat',slot:1,started:1699999970,end:1700000060}],animals:[{id:'c',type:'cow',inside:false}]};
scene.draw(canvas,base,0,1);
assert(painted.includes('/farm/landscape.webp'));
assert(painted.includes('/farm/animals.webp')||painted.includes('/farm/grazing.webp'));
assert.notEqual(scene.pick(canvas,452,292)?.key,'tractor');
const richer={...base,buildings:{...base.buildings,tractor:1,feeder:1,gate:1,mill:1},jobs:{mill:{end:1700001000}},sceneFx:{tractor:3}};
scene.draw(canvas,richer,3.2,1);
assert.equal(scene.pick(canvas,452,292)?.key,'tractor');
assert.equal(scene.pick(canvas,452,292)?.working,false);
scene.draw(canvas,{...richer,sceneFx:{tractor:5}},4,1);
const hits=[scene.pick(canvas,500,310),scene.pick(canvas,520,310),scene.pick(canvas,496,315)];
assert(hits.some(h=>h?.key==='tractor'&&h.working));
painted.length=0;
for(let n=0;n<25;n++)scene.draw(canvas,base,n/20,{zoom:1.72,x:550,y:320});
assert(painted.includes('/farm/grazing.webp'),'near animals should switch to the real grazing sprite');
painted.length=0;
scene.draw(canvas,{...base,phase:'night',inspectBarn:true,animals:[{id:'c',type:'cow',inside:true}]},10,1);
assert(painted.some(src=>src==='/farm/animals.webp'||src==='/farm/grazing.webp'),'barn cutaway shows housed stock');
for(const name of ['equipment','grazing'])assert.equal(fs.readFileSync('farm_'+name+'.webp').subarray(8,12).toString(),'WEBP');
console.log('PASS pasture grazing sprites, barn cutaway, equipment ownership and live animation');
