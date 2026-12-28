const test=require("node:test");
const assert=require("node:assert/strict");
const Engine=require("./seal_engine.js");

function route(s,from,to){
  const id=p=>p.y*s.width+p.x, queue=[from], visited=new Map([[id(from),[]]]);
  for(const p of queue){
    if(id(p)===id(to))return visited.get(id(p));
    for(const [dx,dy,dir] of [[0,1,"down"],[0,-1,"up"],[1,0,"right"],[-1,0,"left"]]){
      const q={x:p.x+dx,y:p.y+dy};
      if(s.grid[q.y]?.[q.x]!==0||visited.has(id(q)))continue;
      queue.push(q);visited.set(id(q),[...visited.get(id(p)),dir]);
    }
  }
  return null;
}
const point=(s,i)=>({x:i%s.width,y:Math.floor(i/s.width)});

test("all thirty deterministic distinct stages are fully connected and ramp difficulty",()=>{
  const boards=new Set();
  let previous;
  for(let stage=1;stage<=30;stage++){
    const s=Engine.layout(stage);
    assert.deepEqual(s,Engine.layout(stage));
    boards.add(JSON.stringify(s.grid));
    for(let y=0;y<s.height;y++)for(let x=0;x<s.width;x++){
      const boundary=x===0||y===0||x===s.width-1||y===s.height-1;
      if(boundary)assert.equal(s.grid[y][x],1);
      if(s.grid[y][x]===0)assert.notEqual(route(s,s.start,{x,y}),null);
    }
    assert.equal(s.collectibles.size,12+stage+Math.floor((stage-1)/4));
    assert.deepEqual(new Set(Object.values(s.gemTypes)),new Set(["blue","purple","red"]));
    const expected=["blue","purple","red"];
    [...s.collectibles].forEach((id,i)=>assert.equal(s.gemTypes[id],id===s.gold?undefined:expected[(i+stage)%3]));
    assert.ok(s.collectibles.has(s.gold));
    assert.equal(s.grid[1][2],0);assert.equal(s.grid[2][1],0);
    const special=[s.start,s.exit,...s.spawns];
    assert.equal(new Set(special.map(p=>p.y*s.width+p.x)).size,4);
    for(const p of special)assert.equal(s.collectibles.has(p.y*s.width+p.x),false);
    for(const p of s.spawns)assert.ok(route(s,s.start,p).length>=8);
    if(previous){
      assert.ok(s.width>=previous.width&&s.height>=previous.height);
      assert.ok(s.enemyMs<previous.enemyMs);
      assert.ok(s.playerMs<=previous.playerMs);
    }
    previous=s;
  }
  assert.equal(boards.size,30);
  assert.throws(()=>Engine.layout(0),RangeError);
  assert.throws(()=>Engine.layout(31),RangeError);
});

test("a player can reach the exit early, but only a complete collection unlocks it",()=>{
  const s=Engine.create(1,20);
  const points={blue:10,purple:15,red:20};
  const expectedScore=20+30+Object.values(s.gemTypes).reduce((sum,gem)=>sum+points[gem],0);
  // Isolate maze rules from pursuer logic.
  s.pursuers=[];
  const early=route(s,s.player,s.exit).flatMap(direction=>Engine.step(s,direction));
  assert.ok(early.some(event=>event.type==="locked"));
  assert.equal(s.status,"playing");
  assert.notDeepEqual(s.player,s.exit);
  const {x,y}=s.exit;s.grid[y][x]=1;
  for(const id of [...s.collectibles]){
    if(!s.collectibles.has(id))continue;
    for(const direction of route(s,s.player,point(s,id)))Engine.step(s,direction);
  }
  assert.equal(s.remaining,0);
  assert.equal(s.status,"playing");
  assert.equal(s.hasKey,false);
  assert.notEqual(s.keyCell,null);
  assert.notDeepEqual(s.player,point(s,s.keyCell));
  for(const direction of route(s,s.player,point(s,s.keyCell)))Engine.step(s,direction);
  assert.equal(s.keyCell,null);
  assert.equal(s.hasKey,true);
  s.grid[y][x]=0;
  assert.equal(s.score,expectedScore);
  for(const direction of route(s,s.player,s.exit))Engine.step(s,direction);
  assert.equal(s.status,"cleared");
  const next=Engine.next(s);
  assert.equal(next.stage,2);
  assert.equal(next.status,"playing");
  assert.equal(next.score,expectedScore);
  assert.equal(next.remaining,14);
});

test("walls, invalid directions and terminal states never mutate the player",()=>{
  const s=Engine.create();
  const original={...s.player};
  for(const dir of ["left","up",null,"__proto__","constructor","bogus"]){
    assert.deepEqual(Engine.step(s,dir),[]);
    assert.deepEqual(s.player,original);
  }
  const dir=s.grid[1][2]===0?"right":"down";
  s.pursuers[0]=dir==="right"?{x:2,y:1}:{x:1,y:2};
  assert.deepEqual(Engine.step(s,dir).map(e=>e.type),["move","caught"]);
  assert.equal(s.status,"caught");
  assert.deepEqual(Engine.enemyStep(s),[]);
  assert.deepEqual(Engine.step(s,"right"),[]);
  assert.equal(Engine.next(s),s);
});

test("both pursuers traverse floor tiles, do not overlap and can catch the seal",()=>{
  const s=Engine.create(19);
  const starts=s.pursuers.map(p=>({...p}));
  for(let i=0;i<3;i++)assert.deepEqual(Engine.enemyStep(s),[]);
  for(let i=0;i<100&&s.status==="playing";i++){
    const before=s.pursuers.map(p=>({...p}));
    Engine.enemyStep(s);
    assert.notDeepEqual(...s.pursuers);
    for(const [j,p] of s.pursuers.entries()){
      assert.equal(s.grid[p.y][p.x],0);
      assert.ok(Math.abs(p.x-before[j].x)+Math.abs(p.y-before[j].y)<=1);
    }
  }
  assert.notDeepEqual(s.pursuers[0],starts[0]);
  assert.notDeepEqual(s.pursuers[1],starts[1]);
  assert.equal(s.status,"caught");
});

test("last stage terminates at 30 and has no phantom stage 31",()=>{
  const s=Engine.create(30);
  s.pursuers=[];
  s.collectibles.clear();s.remaining=0;s.hasKey=true;
  const events=route(s,s.player,s.exit).flatMap(dir=>Engine.step(s,dir));
  assert.ok(events.some(e=>e.type==="win"));
  assert.equal(s.status,"won");
  assert.equal(Engine.next(s),s);
});

test("guard patrols a bounded route for all stages, leaving gate and its neighbors open",()=>{
  for(let stage=1;stage<=30;stage++){
    const s=Engine.create(stage);
    assert.deepEqual(s.guardRoute.map(p=>route(s,s.exit,p).length),[2,3,4]);
    const gate=s.exit, closed=s.grid.map(row=>row.slice());
    closed[gate.y][gate.x]=1;
    for(const id of s.collectibles)assert.ok(route({...s,grid:closed},s.start,point(s,id)));
    const moveOut=route(s,s.guardRoute[0],gate);
    const seen=new Set();
    for(let n=0;n<60;n++){
      // Freeze the chaser by replacing its position far from the action for this check.
      s.pursuers[0]={...s.spawns[0]};s.player={...s.start};
      const before=s.pursuers[1];
      Engine.enemyStep(s,true);
      assert.deepEqual(s.pursuers[0],s.spawns[0]);
      const after=s.pursuers[1];
      seen.add(route(s,gate,after).length);
      assert.ok(Math.abs(before.x-after.x)+Math.abs(before.y-after.y)<=1);
    }
    assert.deepEqual([...seen].sort(),[2,3,4]);
    assert.deepEqual(s.guardRoute.map(p=>route(s,s.exit,p).length),[2,3,4]);
    s.pursuers[0]={...s.spawns[0]};s.player={...s.start};
    while(route(s,gate,s.pursuers[1]).length<4)Engine.enemyStep(s,true);
    s.player={...s.guardRoute[0]};s.remaining=0;s.hasKey=true;s.collectibles.clear();
    moveOut.forEach(dir=>Engine.step(s,dir));
    assert.equal(s.status,stage===30?'won':'cleared');
  }
});


test("last gem reveals a distant key on reachable floor, never awards the stage yet",()=>{
  for(let stage=1;stage<=30;stage++){
    const s=Engine.create(stage);
    const jewel=[...s.collectibles][0];
    s.collectibles=new Set([jewel]);s.remaining=1;
    const {x,y}=s.exit;s.grid[y][x]=1;
    const occupied=s.pursuers;
    s.pursuers=[];
    const events=route(s,s.player,point(s,jewel)).flatMap(dir=>Engine.step(s,dir));
    assert.ok(events.some(e=>e.type==='key_reveal'&&e.keyCell===s.keyCell));
    assert.equal(s.status,"playing");assert.equal(s.hasKey,false);
    const keyPoint=point(s,s.keyCell);
    assert.notDeepEqual(keyPoint,s.player);
    assert.notDeepEqual(keyPoint,s.exit);
    assert.ok(s.guardRoute.every(p=>p.x!==keyPoint.x||p.y!==keyPoint.y));
    const toKey=route(s,s.player,keyPoint);
    assert.ok(toKey.length>=5);
    const pickup=toKey.flatMap(dir=>Engine.step(s,dir));
    assert.ok(pickup.some(e=>e.type==='key_pickup'));
    assert.equal(s.hasKey,true);assert.equal(s.keyCell,null);
    s.pursuers=occupied;
  }
});


test("each ordinary color awards its value and an injected unknown gem defaults to blue",()=>{
  for(const [type,points] of Object.entries({blue:10,purple:15,red:20})){
    const s=Engine.create(2);s.pursuers=[];
    const id=Object.keys(s.gemTypes).find(i=>s.gemTypes[i]===type);
    const end=point(s,Number(id));
    const events=route(s,s.player,end).flatMap(dir=>Engine.step(s,dir));
    assert.ok(events.some(e=>e.type==='collect'&&e.gem===type&&e.points===points));
  }
  const fallback=Engine.create(1);fallback.pursuers=[];fallback.collectibles=new Set([13]);fallback.gemTypes={};fallback.gold=-1;
  assert.ok(Engine.step(fallback,'right').some(e=>e.type==='collect'&&e.gem==='blue'&&e.points===10));
});
