/* Original deterministic Seal maze. UI owns its two independent clocks. */
(function(root,factory){
  if(typeof module==="object" && module.exports) module.exports=factory();
  else root.SealEngine=factory();
})(typeof globalThis==="object"?globalThis:this,function(){
  "use strict";
  const STAGES=30;
  const GEM_VARIANTS=["blue","purple","red"];
  const GEM_POINTS={blue:10,purple:15,red:20,gold:30};
  const DIRECTIONS={up:[0,-1],right:[1,0],down:[0,1],left:[-1,0]};
  const OFFSETS=Object.values(DIRECTIONS);
  const same=(a,b)=>a.x===b.x&&a.y===b.y;
  const key=(s,p)=>p.y*s.width+p.x;
  const position=(s,i)=>({x:i%s.width,y:Math.floor(i/s.width)});
  const open=(s,x,y)=>s.grid[y]?.[x]===0;
  const neighbors=(s,p)=>OFFSETS.map(([dx,dy])=>({x:p.x+dx,y:p.y+dy})).filter(q=>open(s,q.x,q.y));
  // Repeatable procedural layouts; not for security.
  function random(seed){
    let state=seed>>>0;
    return function(n){
      state=(Math.imul(state,1664525)+1013904223)>>>0;
      return Math.floor(state/4294967296*n);
    };
  }
  function distances(s,origin,blocked=-1){
    const d=new Int16Array(s.width*s.height).fill(-1);
    const queue=[key(s,origin)];
    d[queue[0]]=0;
    for(let at=0;at<queue.length;at++){
      const id=queue[at];
      for(const p of neighbors(s,position(s,id))){
        const ni=key(s,p);
        if(ni===blocked||d[ni]!==-1)continue;
        d[ni]=d[id]+1;
        queue.push(ni);
      }
    }
    return {d,queue};
  }
  function layout(stage=1){
    if(!Number.isInteger(stage)||stage<1||stage>STAGES) throw new RangeError("Seal stage must be 1–30");
    const width=11+2*Math.floor((stage-1)/5),height=15+2*Math.floor((stage-1)/7);
    const grid=Array.from({length:height},()=>Array(width).fill(1));
    const s={stage,width,height,grid};
    const rng=random(0xcab13a7d^Math.imul(stage,7919));
    const start={x:1,y:1};
    const stack=[start];
    grid[1][1]=0;
    while(stack.length){
      const {x,y}=stack[stack.length-1];
      const possible=OFFSETS.filter(([dx,dy])=>x+2*dx>0&&x+2*dx<width-1&&y+2*dy>0&&y+2*dy<height-1&&grid[y+2*dy][x+2*dx]===1);
      if(!possible.length){stack.pop();continue;}
      const [dx,dy]=possible[rng(possible.length)];
      grid[y+dy][x+dx]=grid[y+2*dy][x+2*dx]=0;
      stack.push({x:x+2*dx,y:y+2*dy});
    }
    // Add alternative escape routes without sacrificing the connected layout.
    const walls=[];
    for(let y=1;y<height-1;y++)for(let x=1;x<width-1;x++){
      if(grid[y][x]===1&&((x%2===0&&y%2===1)||(x%2===1&&y%2===0)))walls.push({x,y});
    }
    const loops=Math.max(4,Math.round(walls.length*0.42));
    for(let i=0;i<loops&&walls.length;i++){
      const at=rng(walls.length),{x,y}=walls.splice(at,1)[0];
      grid[y][x]=0;
    }
    // The first intersection always gives two escape routes.
    grid[1][2]=0;grid[2][1]=0;
    const {d,queue}=distances(s,start);
    const exit=position(s,queue.findLast(i=>i!==key(s,start)&&distances(s,start,i).queue.length===queue.length-1));
    // Reserve a short patrol 2–4 actual steps from the gate, never in its throat.
    const gate=distances(s,exit);
    const route=[];
    let cell=gate.queue.find(i=>gate.d[i]===4);
    for(let depth=4;depth>=2;depth--){
      const p=position(s,cell);
      route.unshift(p);
      cell=key(s,neighbors(s,p).find(q=>gate.d[key(s,q)]===depth-1));
    }
    const guardRoute=Object.freeze(route.map(Object.freeze));
    const second=guardRoute[0];
    const far=Math.max(10,Math.floor(d[key(s,exit)]*.55));
    const spawnOptions=queue.filter(i=>d[i]>=far&&i!==key(s,exit)&&gate.d[i]>4);
    const first=position(s,spawnOptions[rng(spawnOptions.length)]??
      queue.findLast(i=>gate.d[i]>4));
    const excluded=new Set([key(s,start),key(s,exit),key(s,first),key(s,second)]);
    const candidates=queue.filter(i=>!excluded.has(i));
    const count=Math.min(candidates.length,12+stage+Math.floor((stage-1)/4));
    // Spread snacks from the shallows to the far end of the maze.
    const collectibles=new Set();
    for(let i=0;i<count;i++){
      const begin=Math.floor(i*candidates.length/count);
      const end=Math.floor((i+1)*candidates.length/count);
      collectibles.add(candidates[begin+rng(end-begin)]);
    }
    const ordered=[...collectibles],gold=ordered[Math.floor(count*.7)];
    const gemTypes=Object.fromEntries(ordered.flatMap((id,i)=>id===gold?[]:[[id,GEM_VARIANTS[(i+stage)%3]]]));
    return {...s,start,exit,spawns:[first,second],guardRoute,collectibles,gold,gemTypes,
      keyCell:null,hasKey:false,playerMs:Math.max(78,107-stage),enemyMs:790-14*stage};
  }
  function create(stage=1,score=0){
    const l=layout(stage);
    return {...l,score,player:{...l.start},pursuers:l.spawns.map(p=>({...p})),
      remaining:l.collectibles.size,status:"playing",enemyTick:0};
  }
  function revealKey(s){
    const blocked=key(s,s.exit);
    const forbidden=new Set([blocked,...s.pursuers.map(p=>key(s,p)),...s.guardRoute.map(p=>key(s,p))]);
    const {d,queue}=distances(s,s.player,blocked);
    const choices=queue.filter(i=>d[i]>0&&!forbidden.has(i));
    s.keyCell=choices.find(i=>d[i]>=Math.min(9,5+Math.floor(s.stage/8)))??choices.at(-1);
  }
  function caught(s){
    return s.pursuers.some(p=>same(p,s.player));
  }
  function step(s,direction){
    if(s.status!=="playing"||!Object.hasOwn(DIRECTIONS,direction))return [];
    const [dx,dy]=DIRECTIONS[direction],x=s.player.x+dx,y=s.player.y+dy;
    if(!open(s,x,y))return [];
    if(!s.hasKey&&same({x,y},s.exit))return [{type:"locked",remaining:s.remaining}];
    s.player={x,y};
    const events=[{type:"move"}];
    if(caught(s)){
      s.status="caught";
      return [...events,{type:"caught"}];
    }
    const id=key(s,s.player);
    if(s.collectibles.delete(id)){
      s.remaining=s.collectibles.size;
      const gold=id===s.gold,gem=gold?"gold":s.gemTypes?.[id]||"blue",points=GEM_POINTS[gem];
      s.score+=points;
      events.push({type:"collect",points,gold,gem});
      if(!s.remaining){
        revealKey(s);
        events.push({type:"key_reveal",keyCell:s.keyCell});
      }
    }
    if(s.keyCell===id){
      s.keyCell=null;
      s.hasKey=true;
      events.push({type:"key_pickup"});
    }
    if(s.hasKey&&same(s.player,s.exit)){
      s.status=s.stage===STAGES?"won":"cleared";
      events.push({type:s.status==="won"?"win":"clear"});
    }
    return events;
  }
  function guardStep(s){
    const p=s.pursuers[1], route=s.guardRoute;
    const index=route.findIndex(q=>same(q,p));
    if(index<0)return p;
    const wave=(s.enemyTick-3)%4;
    const target=wave<=2?wave:4-wave;
    const q=route[index+Math.sign(target-index)];
    return same(q,s.pursuers[0])?p:{...q};
  }
  function enemyStep(s,guardOnly=false){
    if(s.status!=="playing")return [];
    s.enemyTick+=1;
    if(s.enemyTick<=3)return [];
    const d=guardOnly?null:distances(s,s.player).d;
    for(let index=guardOnly?1:0;index<s.pursuers.length;index++){
      if(index===1){
        s.pursuers[1]=guardStep(s);
      }else{
        const p=s.pursuers[0],other=s.pursuers[1];
        const rotated=neighbors(s,p);
        const shift=s.enemyTick%rotated.length;
        const options=rotated.slice(shift).concat(rotated.slice(0,shift)).filter(q=>(!other||!same(q,other))&&Math.abs(q.x-s.exit.x)+Math.abs(q.y-s.exit.y)>1);
        if(options.length){
          const chase=s.enemyTick%5!==0;
          options.sort((a,b)=>chase?d[key(s,a)]-d[key(s,b)]:d[key(s,b)]-d[key(s,a)]);
          s.pursuers[0]=options[0];
        }
      }
      if(caught(s)){
        s.status="caught";
        return [{type:"enemy"},{type:"caught"}];
      }
    }
    return [{type:"enemy"}];
  }
  function next(s){
    return s.status==="cleared"&&s.stage<STAGES?create(s.stage+1,s.score):s;
  }
  return Object.freeze({STAGES,layout,create,step,enemyStep,next});
});
