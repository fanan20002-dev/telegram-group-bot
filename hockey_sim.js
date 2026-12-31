/* Deterministic 120 Hz air-hockey simulation. Same units, swept contact,
 * constraints and seven-point rules as arena_hockey_physics.py. In group
 * games this is visual prediction only; the server owns every real score.
 */
'use strict';
(function(root,factory){const value=factory();if(typeof module==='object'&&module.exports)module.exports=value;else root.HockeySim=value})(globalThis,()=>{
 const W=1000,H=540,R=45,PUCK=24,MID=500,CONTACT=69,SKIN=.035,EPS=1e-8;
 const MAX_PADDLE_SPEED=2400,MAX_PUCK_SPEED=2600,GOAL_LO=189,GOAL_HI=351,DT=1/120,TARGET=7;
 const clamp=(x,a,b)=>Math.max(a,Math.min(b,x));
 const dist=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
 const side=slot=>slot%2;
 function limit(slot,size,x,y){
  const lo=side(slot)?MID+R:R,hi=side(slot)?W-R:MID-R;
  const a=size===4&&slot>=2?H/2+R:R,b=size===4&&slot<2?H/2-R:H-R;
  return [clamp(x,lo,hi),clamp(y,a,b)];
 }
 function cap(x,y,max){const speed=Math.hypot(x,y);return speed>max?[x*max/speed,y*max/speed]:[x,y]}
 function create(size=2){
  const paddles=Array.from({length:size},(_,slot)=>[side(slot)?820:180,size===2?270:slot<2?135:405,0,0]);
  return {size,paddles,targets:paddles.map(p=>p.slice(0,2)),puck:[MID,H/2,0,0],score:[0,0],hit:0,contact:0,round:0,serve:.8,slow:0,awaiting:false};
 }
 function fromFrame(f,size){
  return {size,paddles:f.m.map(p=>p.slice()),targets:(f.t||f.m).map((p,i)=>limit(i,size,p[0],p[1])),
   puck:f.p.slice(),score:f.score.slice(),hit:f.hit||0,contact:f.contact||0,round:f.point||0,serve:f.serve||0,slow:f.slow||0,awaiting:false};
 }
 function control(w,slot,x,y){
  if(!Number.isInteger(slot)||slot<0||slot>=w.size||!Number.isFinite(x)||!Number.isFinite(y))return false;
  w.targets[slot]=limit(slot,w.size,x,y);return true;
 }
 function circleTime(rx,ry,rvx,rvy,remaining,radius=CONTACT){
  const c=rx*rx+ry*ry-radius*radius,b=rx*rvx+ry*rvy;
  if(c<=1e-6)return b<-1e-6?0:null;
  const a=rvx*rvx+rvy*rvy;if(b>=0||a<1e-10)return null;
  const d=b*b-a*c;if(d<0)return null;
  const t=(-b-Math.sqrt(Math.max(0,d)))/a;return t>=-EPS&&t<=remaining+EPS?Math.max(0,t):null;
 }
 function mouth(y){return GOAL_LO<=y&&y<=GOAL_HI}
 function legal(x,y){return [clamp(x,mouth(y)?-PUCK+SKIN:PUCK,mouth(y)?W+PUCK-SKIN:W-PUCK),clamp(y,PUCK,H-PUCK)]}
 function overlap(x,y,pads,margin=CONTACT-SKIN){return pads.some(p=>(x-p[0])**2+(y-p[1])**2<margin*margin)}
 function repair(x,y,pads){
  const original=[x,y];[x,y]=legal(x,y);if(!overlap(x,y,pads))return [x,y];
  let best=null,distance=Infinity;const radius=CONTACT+SKIN*3;
  function candidate(xx,yy){
   [xx,yy]=legal(xx,yy);
   if(overlap(xx,yy,pads))return;
   const d=(xx-original[0])**2+(yy-original[1])**2;
   if(d<distance){distance=d;best=[xx,yy]}
  }
  for(const [px,py] of pads){
   const theta=Math.atan2(y-py,x-px);
   for(let i=0;i<64;i++){
    const a=i?theta+(Math.floor(i/2)+1)*(i%2?1:-1)*Math.PI*2/64:theta;
    candidate(px+radius*Math.cos(a),py+radius*Math.sin(a));
   }
  }
  if(!best)for(let xx=PUCK;xx<=W-PUCK;xx+=25)for(let yy=PUCK;yy<=H-PUCK;yy+=25)candidate(xx,yy);
  return best||[MID,H/2];
 }
 function rails(x,y,vx,vy,remaining){
  const events=[];
  function add(t,kind,axis=0,sign=0){if(t>=-EPS&&t<=remaining+EPS)events.push([Math.max(0,t),kind,axis,sign])}
  if(vy<0)add((PUCK-y)/vy,'wall',1,1);else if(vy>0)add((H-PUCK-y)/vy,'wall',1,-1);
  if(vx){
   let t=((vx<0?PUCK:W-PUCK)-x)/vx;
   if(t>=-EPS&&t<=remaining+EPS&&!mouth(y+vy*t))add(t,'wall',0,vx<0?1:-1);
   t=((vx<0?-PUCK:W+PUCK)-x)/vx;
   if(t>=-EPS&&t<=remaining+EPS&&mouth(y+vy*t))add(t,'score',Number(vx<0));
  }
  if(vy){
   const t=((vy<0?GOAL_LO:GOAL_HI)-y)/vy;
   if(t>=-EPS&&t<=remaining+EPS){const xx=x+vx*t;if(xx<PUCK-EPS||xx>W-PUCK+EPS)add(t,'wall',1,vy<0?1:-1)}
  }
  return events;
 }
 function impact(vx,vy,pvx,pvy,nx,ny){
  const rel=(vx-pvx)*nx+(vy-pvy)*ny;if(rel>=-1e-6)return [vx,vy,0];
  const impulse=-1.88*rel;[vx,vy]=cap(vx+impulse*nx,vy+impulse*ny,MAX_PUCK_SPEED);
  const normal=vx*nx+vy*ny,minimum=Math.min(MAX_PUCK_SPEED,pvx*nx+pvy*ny+1);
  if(normal<minimum){
   const span=Math.sqrt(Math.max(0,MAX_PUCK_SPEED**2-minimum**2)),tan=clamp(-vx*ny+vy*nx,-span,span);
   vx=minimum*nx-tan*ny;vy=minimum*ny+tan*nx;
  }
  return [vx,vy,impulse];
 }
 function centreClear(w){
  for(let slot=0;slot<w.paddles.length;slot++){
   const p=w.paddles[slot],dx=p[0]-MID,dy=p[1]-H/2,d=Math.hypot(dx,dy);
   if(d<CONTACT+SKIN){const nx=d>1e-8?dx/d:side(slot)?1:-1,ny=d>1e-8?dy/d:0;[p[0],p[1]]=limit(slot,w.size,MID+nx*(CONTACT+SKIN),H/2+ny*(CONTACT+SKIN))}
  }
 }
 function step(w,dt=DT,rankedPrediction=false){
  if(dt<=0)return null;
  const served=w.serve>0, motions=[];
  for(let slot=0;slot<w.paddles.length;slot++){
   const p=w.paddles[slot],sx=p[0],sy=p[1],[tx,ty]=w.targets[slot];
   let [vx,vy]=cap((tx-sx)/dt,(ty-sy)/dt,MAX_PADDLE_SPEED);
   let [xx,yy]=limit(slot,w.size,sx+vx*dt,sy+vy*dt);vx=(xx-sx)/dt;vy=(yy-sy)/dt;
   if(served){
    const [bx,by]=w.puck,t=circleTime(bx-sx,by-sy,-vx,-vy,dt,CONTACT+SKIN);
    if(t!==null){xx=sx+vx*t;yy=sy+vy*t}
    const dx=xx-bx,dy=yy-by,d=Math.hypot(dx,dy);
    if(d<CONTACT+SKIN){
     const nx=d>1e-8?dx/d:side(slot)?1:-1,ny=d>1e-8?dy/d:0;
     [xx,yy]=limit(slot,w.size,bx+nx*(CONTACT+SKIN),by+ny*(CONTACT+SKIN));
    }
    vx=(xx-sx)/dt;vy=(yy-sy)/dt;
   }
   motions.push([sx,sy,vx,vy]);w.paddles[slot]=[xx,yy,vx,vy];
  }
  if(w.awaiting&&rankedPrediction){
   // Do not animate an unconfirmed score/reset. Continue moving mallets,
   // and anchor the disc safely near its predicted goal mouth.
   const [x,y]=repair(w.puck[0],w.puck[1],w.paddles);
   w.puck=[x,y,0,0];return null;
  }
  if(served){
   w.serve=Math.max(0,w.serve-dt);
   if(w.serve===0){w.puck[2]=260*(w.round%2===0?1:-1);w.puck[3]=90*(w.round%3===0?1:-1)}
   return null;
  }
  let [x,y,vx,vy]=w.puck,initial=[x,y];
  [x,y]=repair(x,y,motions);if(dist(initial,[x,y])>SKIN*2)w.contact++;
  let elapsed=0;
  for(let i=0;i<12;i++){
   const rem=dt-elapsed;if(rem<=EPS)break;
   const events=rails(x,y,vx,vy,rem);
   for(let j=0;j<motions.length;j++){
    const [px,py,pvx,pvy]=motions[j],t=circleTime(x-px-pvx*elapsed,y-py-pvy*elapsed,vx-pvx,vy-pvy,rem);
    if(t!==null)events.push([t,'paddle',j,0]);
   }
   if(!events.length){x+=vx*rem;y+=vy*rem;break}
   events.sort((a,b)=>a[0]-b[0]||(a[1]==='paddle'?0:1)-(b[1]==='paddle'?0:1));
   const [t,kind,index,sign]=events[0];x+=vx*t;y+=vy*t;elapsed+=t;
   if(kind==='score'){
    if(rankedPrediction){w.awaiting=true;[x,y]=repair(x,y,w.paddles);w.puck=[x,y,0,0];return null}
    w.score[index]++;w.round++;w.puck=[MID,H/2,0,0];w.serve=.95;w.slow=0;w.contact++;centreClear(w);return index;
   }
   if(kind==='wall'){
    if(index===1){vy=sign*Math.abs(vy)*.94;y+=sign*SKIN}else{vx=sign*Math.abs(vx)*.93;x+=sign*SKIN}
    w.hit++;w.contact++;
   }else{
    let [px,py,pvx,pvy]=motions[index];px+=pvx*elapsed;py+=pvy*elapsed;
    const dx=x-px,dy=y-py,d=Math.hypot(dx,dy),nx=d>1e-8?dx/d:1,ny=d>1e-8?dy/d:0;
    let impulse;[vx,vy,impulse]=impact(vx,vy,pvx,pvy,nx,ny);x=px+nx*(CONTACT+SKIN);y=py+ny*(CONTACT+SKIN);
    if(impulse>60)w.hit++;w.contact++;
   }
   [x,y]=repair(x,y,motions.map(([px,py,pvx,pvy])=>[px+pvx*elapsed,py+pvy*elapsed]));
  }
  const before=[x,y];[x,y]=repair(x,y,w.paddles);if(dist(before,[x,y])>SKIN*2)w.contact++;
  vx*=.9995;vy*=.9995;
  if(Math.hypot(vx,vy)<18){
   w.slow=(w.slow||0)+dt;
   if(w.slow>2.5){
    if(rankedPrediction){w.slow=2.5}
    else{x=MID;y=H/2;vx=vy=0;w.serve=.65;w.slow=0;w.contact++;centreClear(w)}
   }
  }else w.slow=0;
  w.puck=[x,y,vx,vy];return null;
 }
 function computer(w,level=4){
  const [x,y,vx,vy]=w.puck,p=w.paddles[1],aggressive=x>MID+50;
  const tx=aggressive?clamp(x+48,MID+R,W-100):W-155,ty=x>MID-100||vx>100?clamp(y+vy*.08,R,H-R):H/2;
  const [dx,dy]=cap(tx-p[0],ty-p[1],6+level*20/5);control(w,1,p[0]+dx,p[1]+dy);
 }
 function compact(w){return {p:w.puck.slice(),m:w.paddles.map(p=>p.slice()),t:w.targets.map(p=>p.slice()),score:w.score.slice(),hit:w.hit,contact:w.contact,point:w.round,serve:w.serve,slow:w.slow}}
 return {create,fromFrame,step,computer,control,compact,repair,overlap,circleTime,DT,TARGET,MAX_PADDLE_SPEED,MAX_PUCK_SPEED,CONTACT};
});
