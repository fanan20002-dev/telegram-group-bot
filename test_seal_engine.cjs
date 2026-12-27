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
    assert.equal(s.collectibles.size,9+stage);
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
  // Isolate maze rules from pursuer logic.
  s.pursuers=[];
  const early=route(s,s.player,s.exit).flatMap(direction=>Engine.step(s,direction));
  assert.ok(early.some(event=>event.type==="locked"));
  assert.equal(s.status,"playing");
  for(const id of [...s.collectibles]){
    for(const direction of route(s,s.player,point(s,id)))Engine.step(s,direction);
  }
  assert.equal(s.remaining,0);
  assert.equal(s.score,140);
  for(const direction of route(s,s.player,s.exit))Engine.step(s,direction);
  assert.equal(s.status,"cleared");
  const next=Engine.next(s);
  assert.equal(next.stage,2);
  assert.equal(next.status,"playing");
  assert.equal(next.score,140);
  assert.equal(next.remaining,11);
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
  s.collectibles.clear();s.remaining=0;
  const events=route(s,s.player,s.exit).flatMap(dir=>Engine.step(s,dir));
  assert.ok(events.some(e=>e.type==="win"));
  assert.equal(s.status,"won");
  assert.equal(Engine.next(s),s);
});
