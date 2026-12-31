'use strict';
const assert=require('node:assert/strict'),sim=require('./hockey_sim.js');
for(let size of [2,4]){
 let w=sim.create(size);
 let seed=91231;const next=()=>((seed=Math.imul(seed,1664525)+1013904223>>>0)/2**32);
 for(let i=0;i<12000;i++){
  if(i%8===0)for(let slot=0;slot<size;slot++)sim.control(w,slot,next()*1000,next()*540);
  sim.step(w);
  assert.equal(sim.overlap(w.puck[0],w.puck[1],w.paddles,sim.CONTACT-.12),false);
 }
 assert.ok(w.hit>100);assert.ok(w.score[0]+w.score[1]>0);
}
let w=sim.create(2);w.serve=0;w.puck=[330,270,0,0];sim.control(w,0,430,270);
for(let i=0;i<20;i++)sim.step(w,sim.DT,true);
assert.ok(w.puck[0]>330&&w.hit>0,'visible local puck immediately rebounds from fast finger');
assert.ok(w.paddles[0][0]>261,'local mallet no longer freezes at old predicted puck');
w=sim.create(2);w.serve=0;w.puck=[996,270,2600,0];
for(let i=0;i<20;i++)sim.step(w,sim.DT,true);
assert.deepEqual(w.score,[0,0],'group prediction may not award score');
assert.equal(w.awaiting,true);
w=sim.create(2);w.serve=0;w.puck=[996,270,2600,0];
for(let i=0;i<20;i++)sim.step(w);
assert.deepEqual(w.score,[1,0],'solo local simulation awards real local score');
console.log('PASS 24,000 swept client ticks, immediate collision response, group no speculative score and solo scoring');
