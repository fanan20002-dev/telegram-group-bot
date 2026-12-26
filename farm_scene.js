/* Original isometric farm illustrations. Motion is visual only; server time drives production. */
'use strict';
window.FarmScene=(()=>{
 const width=960,height=530;
 const photo=new Image(),pets=new Image(),places=new Image(),grazing=new Image(),equipment=new Image();
 photo.src='/farm/landscape.webp';pets.src='/farm/animals.webp';places.src='/farm/buildings.webp';
 grazing.src='/farm/grazing.webp';equipment.src='/farm/equipment.webp';
 const slices=new WeakMap(),matte=new WeakMap(),frames=new WeakMap();
 function atlas(img,index){
  if(!img.complete||!img.naturalWidth)return null;
  let rows=slices.get(img);
  if(!rows){
   rows=[];slices.set(img,rows);
   const p=document.createElement('canvas');p.width=img.naturalWidth;p.height=img.naturalHeight;
   const d=p.getContext('2d',{willReadFrequently:true});d.drawImage(img,0,0);
   if(img===equipment){
    const pixels=d.getImageData(0,0,p.width,p.height);
    for(let i=0;i<pixels.data.length;i+=4){
     const a=pixels.data[i+3],nearWhite=pixels.data[i]>233&&pixels.data[i+1]>233&&pixels.data[i+2]>233;
     if(a<48||nearWhite&&a<244)pixels.data[i+3]=0;
    }
    d.putImageData(pixels,0,0);matte.set(img,p);
   }
   const stepX=Math.floor(p.width/2),stepY=Math.floor(p.height/2);
   for(let i=0;i<4;i++){
    const sx=i%2*stepX,sy=Math.floor(i/2)*stepY;
    const pixels=d.getImageData(sx+2,sy+2,stepX-4,stepY-4),w=pixels.width,h=pixels.height;
    let x0=w,y0=h,x1=0,y1=0;
    for(let y=1;y<h-1;y+=2)for(let x=1;x<w-1;x+=2){
     if(pixels.data[(y*w+x)*4+3]<220)continue;
     x0=Math.min(x,x0);y0=Math.min(y,y0);x1=Math.max(x,x1);y1=Math.max(y,y1);
    }
    rows.push(x0<x1&&y0<y1?[sx+x0,sy+y0,x1-x0+5,y1-y0+5]:[sx,sy,stepX,stepY]);
   }
  }
  return rows[index];
 }
 function realBackdrop(g,night,dusk){
  if(!photo.complete||!photo.naturalWidth)return false;
  const sh=Math.floor(photo.naturalHeight/2),sw=sh*width/height;
  const sx=Math.max(0,(photo.naturalWidth-sw)*.73);
  g.drawImage(photo,sx,night?sh:0,sw,sh,width*.0,0,width,height);
  if(dusk){g.fillStyle='#e78e5c3d';g.fillRect(0,0,width,height)}
  const h=g.createLinearGradient(0,0,0,height);
  h.addColorStop(0,'#00000000');h.addColorStop(.42,'#11221611');h.addColorStop(1,night?'#07171ea8':'#0b1a1282');
  g.fillStyle=h;g.fillRect(0,0,width,height);return true;
 }
 function setBuilding(g,k,x,y,level,night){
  const i={house:0,barn:1,store:2,mill:3,oven:0,dairy:2,village:0}[k];
  const r=atlas(places,i);if(!r)return false;
  const w=(k==='barn'?148:k==='mill'?94:k==='house'?137:k==='village'?120:100)+(level-1)*9;
  const h=w*r[3]/r[2];
  oval(g,x+6,y+2,w*.38,9,'#11262777');
  if(night)g.filter='brightness(.64) saturate(.78)';
  else if(k==='dairy')g.filter='hue-rotate(20deg)';
  g.drawImage(places,...r,x-w*.5,y-h,w,h);g.filter='none';
  if(night&&k!=='mill'){oval(g,x+5,y-h*.29,6,4,'#f5c87065');oval(g,x+5,y-h*.29,2.7,3.2,'#ffe5a1d8');}
  return true;
 }
 const P=(u,v,z=0)=>[475+(u-v)*45,112+(u+v)*22-z];
 const fract=x=>x-Math.floor(x);
 const rng=x=>fract(Math.sin(x*73.97+8.33)*63743.891);
 const ground=['#809950','#8b9d58','#799d59','#92a264','#79934d','#8ca857'];
 const dark=['#293e39','#263b38','#314340','#263b38','#344942','#2b4541'];
 const postDay=['#926545','#7d593a','#b68b56'],postNight=['#60504a','#4c3d37','#6b5d47'];
 const roofs={house:['#9d583f','#aa6546'],barn:['#883f33','#ae5945'],store:['#6e6544','#aa8050'],mill:['#a37d4f','#c7a774'],oven:['#8e5037','#b26747'],dairy:['#4c6862','#6e8980'],village:['#99683d','#bd8c52']};
 const sit={house:[1,1.2],barn:[7,1.0],store:[1.2,5.0],mill:[8.8,2.55],oven:[3.45,1.4],dairy:[7.6,4.45],village:[9,0],well:[4,2.30]};
 function poly(g,pts,fill,stroke){
  g.beginPath();g.moveTo(...pts[0]);for(let i=1;i<pts.length;i++)g.lineTo(...pts[i]);g.closePath();
  if(fill){g.fillStyle=fill;g.fill()}if(stroke){g.strokeStyle=stroke;g.lineWidth=1.15;g.stroke()}
 }
 function line(g,x1,y1,x2,y2,color,w=1){
  g.strokeStyle=color;g.lineWidth=w;g.beginPath();g.moveTo(x1,y1);g.lineTo(x2,y2);g.stroke();
 }
 function oval(g,x,y,rx,ry,color,tilt=0){
  g.beginPath();g.fillStyle=color;g.ellipse(x,y,rx,ry,tilt,0,2*Math.PI);g.fill();
 }
 function label(g,t,x,y,night){
  g.font='600 14px system-ui';g.textAlign='center';g.textBaseline='middle';
  const w=g.measureText(t).width+16;
  g.fillStyle=night?'#0a1d28e9':'#163920d9';g.fillRect(x-w/2,y-11,w,21);
  g.fillStyle='#fff3cb';g.fillText(t,x,y);
 }
 function sky(g,night,dusk,t){
  const grad=g.createLinearGradient(0,0,0,height);
  if(night){grad.addColorStop(0,'#102141');grad.addColorStop(.6,'#314656');grad.addColorStop(1,'#152e36')}
  else if(dusk){grad.addColorStop(0,'#805a71');grad.addColorStop(.48,'#ecb688');grad.addColorStop(1,'#6c8773')}
  else{grad.addColorStop(0,'#7cb4c8');grad.addColorStop(.48,'#d6dfb3');grad.addColorStop(1,'#729f71')}
  g.fillStyle=grad;g.fillRect(0,0,width,height)
  if(night){
   oval(g,730,52,26,26,'#e2dfb5');oval(g,741,47,21,21,'#142649');
   for(let i=0;i<55;i++){const x=35+rng(i+3)*880,y=4+rng(i+224)*105;oval(g,x,y,.6+rng(i+9)*1.2,.8,'#f7eccd'+(i%3===0?'c7':'63'))}
  }else{
   const x=dusk?180:775,y=dusk?91:54;
   oval(g,x,y,66,45,'#fff3c639');oval(g,x,y,41,38,'#fff5ae42');oval(g,x,y,28,28,'#fff3b1');
   for(let n=0;n<6;n++){const sx=((n*169+t*2)%1050)-34,sy=29+rng(n+8)*58;
    oval(g,sx,sy,43,8,'#fff8e65c');oval(g,sx+12,sy-7,24,12,'#f9f4dd31')}
  }
  const mountains=[[0,148],[59,120],[115,132],[201,100],[289,128],[354,112],[446,148],[506,128],[582,139],[691,109],[753,132],[850,112],[960,145],[960,260],[0,220]];
  poly(g,mountains,night?'#2b4b50':'#6b916b');
  poly(g,[[0,161],[95,151],[175,139],[245,153],[336,137],[436,161],[570,143],[630,152],[755,138],[836,154],[960,147],[960,311],[0,293]],night?'#355356':'#8aa476');
  for(let i=0;i<24;i++){const x=rng(i+581)*960,z=162+rng(i+91)*15;tree(g,x,z,11+rng(i+4)*23,night)}
 }
 function tree(g,x,y,s,night){
  oval(g,x+3,y+1,s*.57,s*.16,'#16282046');
  line(g,x,y,x,y-s*.77,night?'#594d3f':'#705638',s*.13);
  for(let i=0;i<5;i++){const d=(i-2)*s*.21;oval(g,x+d,y-s*(.75-rng(i+3)*.35),s*.34,s*.24,night?['#273f3c','#324e45','#365a4c'][i%3]:['#466448','#647f4b','#587447'][i%3]);}
 }
 function tile(g,u,v,night){
  const top=[P(u,v),P(u+1,v),P(u+1,v+1),P(u,v+1)];
  const n=(u*5+v*3+u*v)%6;
  poly(g,top,night?dark[n]:ground[n],night?'#344f4225':'#57703b3f');
  for(let k=0;k<3;k++){const [x,y]=P(u+rng(u*77+v*3+k+21),v+rng(v*51+u*23+k+83));
   line(g,x,y,x+2,y-3,night?'#3b62545c':'#bdc78a79');}
 }
 function road(g,coords,night){
  for(let i=1;i<coords.length;i++){const [x,y]=P(...coords[i-1]),[a,b]=P(...coords[i]);
   line(g,x,y,a,b,night?'#8e806f':'#c4a67b',13);
   line(g,x,y+2,a,b+2,night?'#695f55':'#8b7456',1.5);
  }
 }
 function wall(g,u,v,a,b,h,night,roof,windowed){
  const A=P(u,v),B=P(u+a,v),C=P(u+a,v+b),D=P(u,v+b);
  const T=[P(u,v,h),P(u+a,v,h),P(u+a,v+b,h),P(u,v+b,h)];
  oval(g,(A[0]+C[0])/2+18,(A[1]+C[1])/2+10,a*51,b*20,'#17282055');
  poly(g,[D,C,T[2],T[3]],night?'#736954':'#bca078','#403b3a');
  poly(g,[B,C,T[2],T[1]],night?'#504d47':'#8f7659','#433b32');
  for(let z=7;z<h;z+=6){line(g,...P(u,v+b,z),...P(u+a,v+b,z),night?'#463c3578':'#815f425f');line(g,...P(u+a,v,z),...P(u+a,v+b,z),'#493c333b')}
  const ridge=[P(u,v+b/2,h+19),P(u+a,v+b/2,h+19)];
  poly(g,[T[0],T[1],ridge[1],ridge[0]],night?'#563e38':roof[0],'#482e28');
  poly(g,[T[3],T[2],ridge[1],ridge[0]],night?'#654b43':roof[1],'#472d28');
  poly(g,[T[1],T[2],ridge[1]],night?'#6e5c4e':'#b28963','#523c33');
  for(let z=1;z<5;z++){const q=z/5*b/2;
   line(g,...P(u,v+b/2+q,h+19*(1-q/(b/2))),...P(u+a,v+b/2+q,h+19*(1-q/(b/2))),night?'#322b2855':'#70413165');}
  for(let ix=.26;ix<a-.12;ix+=.54){
   const [wx,wy]=P(u+ix,v+b,.45*h);
   oval(g,wx,wy,7,8,night?'#594126':'#49382b');
   poly(g,[[wx-5,wy-6],[wx+5,wy-2],[wx+5,wy+5],[wx-5,wy+1]],night&&windowed?'#ffe5a0':'#466c64');
   line(g,wx,wy-4,wx,wy+3,'#3e2b2d');
  }
  const [dx,dy]=P(u+a*.70,v+b);poly(g,[[dx-5,dy-3],[dx+8,dy+3],[dx+8,dy-14],[dx-5,dy-20]],night?'#372c28':'#6d4831','#372d2a');
 }
 function windmill(g,x,y,t,active,night){
  const z=y-30,a=active?t*.97:.25;
  for(let i=0;i<4;i++){
   const k=a+i*Math.PI/2, c=Math.cos(k),s=Math.sin(k);
   const tip=[x+c*29,z+s*29],mid=[x+c*10,z+s*10];
   line(g,x,z,...tip,night?'#dcc79d':'#ecdac2',2.7);
   poly(g,[mid,[tip[0]-s*5,tip[1]+c*5],[tip[0]+s*4,tip[1]-c*4]],night?'#b3a992':'#e7d6b2')
  }
  oval(g,x,z,4,4,'#9a783c');
 }
 function fences(g,x,y,w,h,t,night,door){
  const r=night?postNight:postDay;
  for(let j=0;j<=5;j++){
   const p=P(x+w/5*j,y+h);
   const prev=j?P(x+w/5*(j-1),y+h):null;
   if(prev&&(door||j!==3))for(const d of [5,11])line(g,prev[0],prev[1]-d,p[0],p[1]-d,r[1],3);
   line(g,p[0],p[1],p[0],p[1]-15,r[0],4);line(g,p[0]-1,p[1]-14,p[0]+1,p[1]-16,r[2],2)
  }
 }
 function animal(g,k,x,y,face,step,dim=false,graze=0){
  const base=dim?.84:1.05;
  const species={sheep:0,hen:1,cow:2,goat:3}[k];
  const sprite=species===undefined?null:atlas(pets,species);
  if(sprite){
   const sz=k==='cow'?62:k==='hen'?24:k==='goat'?49:52,w=sz*(dim?.92:1);
   const down=atlas(grazing,species);
   const mix=down?graze:0,h=w*sprite[3]/sprite[2];
   const d=down?w*down[3]/down[2]:h, bob=Math.sin(step*7)*.75*(1-mix);
   g.save();g.translate(x,y);g.scale(face,1);
   oval(g,0,0,w*.40,4.4,'#12201874');
   if(dim)g.filter='brightness(.62) saturate(.78)';
   if(mix<1){g.globalAlpha=1-mix;g.drawImage(pets,...sprite,-w/2,-h+bob,w,h);}
   if(mix>0){g.globalAlpha=mix;g.drawImage(grazing,...down,-w/2,-d+Math.sin(step*8)*.6,w,d);}
   g.restore();return;
  }
  g.save();g.translate(x,y);g.scale(face*base,base);
  oval(g,0,1,15,4,'#17292769');
  const q=Math.sin(step*7);
  if(k==='hen'){
   line(g,-3,-1,-4+q*2,1,'#dca850',1.4);line(g,2,-1,3-q*2,1,'#bd843d',1.4);
   oval(g,-1,-6,7,5,'#956542');oval(g,-2,-7,6,4,'#debb7e');
   oval(g,5,-10,3.3,3.8,'#e4bd73');oval(g,5,-14,2.4,1.6,'#b5442c');
   poly(g,[[7,-11],[11,-10],[7,-8]],'#eabc56');oval(g,6,-11,.6,.7,'#2c2220');
   poly(g,[[-8,-6],[-12,-12],[-4,-8]],'#885638');
  }else if(k==='bee'){oval(g,-1,-4,8,7,'#8e642f');line(g,-7,-8,6,-8,'#d4a653',2);line(g,-8,-4,7,-4,'#d4a653',2)}
  else{
   const cow=k==='cow',goat=k==='goat', coat=cow?(dim?'#c3c2aa':'#e8e0c7'):goat?'#a17554':(dim?'#c5c4ae':'#eee7cc');
   const body=cow?14:goat?10:11,sy=cow?13:goat?8:10;
   for(const i of [-1,1])for(const j of [-1,1]){
    const r=q*(i===j?2:-2);line(g,i*body*.64,-sy*.7,i*body*.66+r,0,cow?'#72695c':'#514e43',2.2);
   }
   oval(g,0,-sy,body,cow?8:6,coat);
   if(cow){oval(g,-5,-sy+1,5,5,'#544a42',-.2);oval(g,6,-sy-3,5.2,3,'#433d36');line(g,-13,-sy,-18,-sy+7,'#8d7668',1.4)}
   if(k==='sheep'){oval(g,-4,-sy-4,8,4,'#f0e8ce');oval(g,4,-sy-3,7,4,'#ece5cd')}
   const hx=body+1,hy=-sy-(cow?2:1);
   oval(g,hx,hy,cow?6:4,cow?5:4,cow?'#a48975':goat?'#795a43':'#4d4a47');
   if(cow||goat)line(g,hx-1,hy-4,hx+1,hy-8,'#d4c19a',1.5);
   oval(g,hx+1,hy-1,.9,.85,'#202321');oval(g,hx+(cow?5:3),hy+1,1.9,1.25,'#d1afa0');
  }
  g.restore();
 }
 const machineName={tractor:'الجرار',feeder:'المعلف الآلي',gate:'الباب الآلي',mill:'المطحنة',oven:'المخبز',dairy:'معمل الألبان',barn:'الحظيرة'};
 const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));
 const ease=v=>{v=clamp(v,0,1);return v*v*(3-2*v);};
 function seed(value){
  let hash=2166136261;
  for(const c of String(value))hash=Math.imul(hash^c.charCodeAt(0),16777619);
  return (hash>>>0)%1009;
 }
 function animalPose(a,i,t,camera){
  const id=seed(a.id??i),slow=a.type==='hen'?1.5:1;
  const u=5.63+(i%5)*.61,v=3.80+Math.floor(i/5)*.67;
  const secs=22+id%9,phase=fract((t*slow+id)/secs);
  const roam=(moment)=>{
   const split=fract((moment*slow+id)/secs),walk=Math.min(split,.65);
   return P(u+(Math.sin(id+walk*8)+Math.sin(id*.8+walk*11)*.22)*.35,
            v+Math.cos(id*.73+walk*7.4)*.33);
  };
  const [x,y]=roam(t), [ahead]=roam(t+.06);
  const face=Math.abs(ahead-x)>.01?(ahead>=x?1:-1):(Math.cos(id+phase*7)>=0?1:-1);
  const near=camera.zoom>1.27&&Math.hypot(x-camera.x,y-camera.y)<94;
  const mix=Math.max(ease((phase-.64)*12)*ease((1-phase)*12),near ? .94 : 0);
  return {a,x,y,face,i,graze:mix,near};
 }
 function hardware(g,index,x,y,w,night,options={}){
  const r=atlas(equipment,index);
  if(!r){
   if(index===3){
    for(let i=0;i<7;i++)line(g,x-9+i*3,y,x-12+i*4,y-(5+(i%3)*3),night?'#375343':'#7fa44f',1.4);
    return;
   }
   oval(g,x,y,w*.43,4,'#1e2a235d');
   if(index===0){
    oval(g,x-w*.27,y-8,10,10,'#333731');oval(g,x+w*.28,y-6,7,7,'#252a28');
    poly(g,[[x-w*.40,y-24],[x+w*.35,y-26],[x+w*.44,y-11],[x-w*.42,y-9]],'#93483c');
    poly(g,[[x-w*.13,y-38],[x+w*.11,y-39],[x+w*.14,y-26],[x-w*.12,y-24]],'#4b6261');
   }else if(index===1){poly(g,[[x-w*.45,y-12],[x+w*.44,y-13],[x+w*.4,y],[x-w*.36,y]],'#886d44');}
   else{line(g,x-w*.43,y-19,x+w*.43,y-20,'#9a7950',4);line(g,x-w*.4,y,x-w*.4,y-24,'#664c34',4);line(g,x+w*.42,y,x+w*.42,y-24,'#664c34',4);}
   return;
  }
  const h=w*r[3]/r[2],height=options.height??h;
  if(index!==3)oval(g,x,y+2,w*.40,5,'#1d2b256e');
  g.save();
  if(night)g.filter=index===3?'brightness(.56) saturate(.76)':'brightness(.63) saturate(.82)';
  g.translate(x,y);
  if(index===3)g.rotate(options.tilt||0);
  if(options.face)g.scale(options.face,1);
  g.drawImage(matte.get(equipment)||equipment,...r,-w/2,-height,w,height);
  g.restore();
 }
 function pick(canvas,clientX,clientY){
  const frame=frames.get(canvas),box=canvas?.getBoundingClientRect?.();
  if(!frame||!box?.width||!box.height)return null;
  const x=((clientX-box.left)*width/box.width-width/2)/frame.camera.zoom+frame.camera.x;
  const y=((clientY-box.top)*height/box.height-height*.54)/frame.camera.zoom+frame.camera.y;
  const hit=frame.hits.slice().reverse().find(a=>x>=a.x-a.w&&x<=a.x+a.w&&y>=a.y-a.h&&y<=a.y+6);
  return hit||{kind:'ground',x,y};
 }
 function draw(canvas,view,t,zoom=1){
  if(!canvas||!view)return;
  const g=canvas.getContext('2d');if(!g)return;
  const phase=view.phase||'day',night=phase==='night',dusk=phase==='dusk',s=Number(t)||0;
  g.setTransform(canvas.width/width,0,0,canvas.height/height,0,0);
  if(!realBackdrop(g,night,dusk))sky(g,night,dusk,s);
  const previous=frames.get(canvas)?.camera;
  const aim=typeof zoom==='object'?zoom:{zoom:Number(zoom)||1,x:width/2,y:height*.54};
  const move=(from,to)=>from===undefined||Math.abs(from-to)<.35?to:from+(to-from)*.19;
  const camera={zoom:move(previous?.zoom,aim.zoom),x:move(previous?.x,aim.x),y:move(previous?.y,aim.y)};
  // Zoom has fractional units, so interpolate it more precisely than pixel offsets.
  if(previous&&Math.abs(previous.zoom-aim.zoom)>.005)camera.zoom=previous.zoom+(aim.zoom-previous.zoom)*.22;
  const hits=[];
  frames.set(canvas,{camera,hits});
  g.save();g.translate(width/2,height*.54);g.scale(camera.zoom,camera.zoom);g.translate(-camera.x,-camera.y);
  const verge=[P(-.3,-.2,-12),P(10.4,-.2,-12),P(10.4,8.6,-12),P(-.3,8.6,-12)];
  poly(g,verge,night?'#263936':'#695c3a');
  for(let u=0;u<10;u++)for(let v=0;v<8;v++)tile(g,u,v,night);
  road(g,[[0,3],[2,3],[4,3],[6,3],[7,3],[9,3],[9,1]],night);
  road(g,[[3,3],[3,5],[3,7],[6,7]],night);
  for(const [u,v] of [[0.1,0.3],[1,7.6],[5.1,7.5],[9.5,7.5],[9.8,5.2],[8,0.4],[.5,5.9]])tree(g,...P(u,v),32,night);
  for(let i=0;i<24;i++){
   const u=.3+rng(i+912)*9.1,v=.35+rng(i+928)*6.8;
   if(u<4.8&&v>3.9||Math.abs(v-3)<.36||Math.abs(u-3)<.36&&v>3)continue;
   const [x,y]=P(u,v),size=(13+rng(i+952)*15)*(camera.zoom>1.2?1.08:1);
   hardware(g,3,x,y,size,night,{tilt:Math.sin(s*1.3+i)*.065});
  }
  const buildings=view.buildings||{};
  const fx=view.sceneFx||{},tick=Number(view.visualNow||view.now)||0;
  const motion=k=>clamp(((fx[k]||0)-s)/3,0,1);
  for(const k of ['house','store','mill','oven','dairy','barn','village']){
   if(k==='village'&&!(view.project?.tier>0)||k!=='village'&&!buildings[k])continue;
   const [u,v]=sit[k],big=k==='barn';
   const a=big?1.65:1.18,b=big?1.25:.95,h=(big?35:k==='mill'?40:27)+(Number(buildings[k]||1)-1)*4;
   const [ox,oy]=P(u+a*.55,v+b*.62);
   if(big&&view.inspectBarn){
    poly(g,[P(u,v),P(u+a,v),P(u+a,v+b),P(u,v+b)],night?'#51463a':'#ad8859','#846a4b');
    for(let j=0;j<5;j++)line(g,...P(u,v+b*j/5),...P(u+a,v+b*j/5),night?'#6b5846':'#c5a06a',1.6);
    for(const end of [[u+a,v],[u,v+b]])line(g,...P(u,v,5),...P(...end,5),'#815e40',3);
   }else{
    const realistic=setBuilding(g,k,ox,oy,Number(buildings[k]||1),night);
    if(!realistic)wall(g,u,v,a,b,h,night,roofs[k],true);
   }
   const [x,y]=P(u+a*.54,v+b*.75,h);
   if(machineName[k])hits.push({kind:'machine',key:k,x:ox,y:oy,w:k==='barn'?57:36,h:57,working:!!view.jobs?.[k]&&view.jobs[k].end>tick});
   if(k==='mill')windmill(g,ox+8,oy-39,s,!!view.jobs?.mill&&view.jobs.mill.end>tick,night);
   if((k==='oven'||k==='dairy')&&view.jobs?.[k]?.end>tick){
    for(let q=0;q<4;q++){const p=fract(s*.26+q*.27);oval(g,x+6+p*18,y-15-p*31,2+p*7,1+p*2,'#e6c8a93d')}
   }
  }
  const [wx,wy]=P(...sit.well);
  oval(g,wx,wy,19,8,night?'#686757':'#c0a47f');oval(g,wx,wy-3,11,4,night?'#253c43':'#5b918f');
  for(const dx of [-12,12])line(g,wx+dx,wy,wx+dx,wy-18,'#7a5b3e',3);
  poly(g,[[wx-16,wy-16],[wx,wy-29],[wx+16,wy-17],[wx+4,wy-11]],night?'#5e5f53':'#ab7840');
  const plots=view.plots||[];const planted=new Map(plots.map((p,i)=>[p.slot??i,p]));
  for(let i=0;i<Math.min(12,view.field||Math.max(4,plots.length));i++){
   const u=.6+(i%4)*1.01,v=4.1+Math.floor(i/4)*.83;
   const crop=planted.get(i),[x,y]=P(u+.43,v+.32);
   const duration=crop?.item==='tomato'?150:90;
   const progress=crop?(tick>=crop.end?1:clamp((tick-(crop.started??crop.end-duration))/Math.max(1,crop.end-(crop.started??crop.end-duration)),0,1)):0;
   const bed=night?(crop?'#47372b':'#554e43'):(crop?'#865a3c':'#a5764e');
   poly(g,[P(u+.03,v),P(u+.81,v),P(u+.82,v+.64),P(u,v+.64)],bed,night?'#665747':'#bf9469');
   hits.push({kind:'plot',slot:i,key:crop?.item,x,y:y+4,w:28,h:23,progress});
   for(let j=0;j<3;j++){
    line(g,...P(u+.16,v+.12+.18*j),...P(u+.65,v+.12+.18*j),night?'#5c4b3d':'#754b32',1.2);
    if(!crop)continue;
    for(let k=0;k<4;k++){
     const [xx,yy]=P(u+.15+k*.15,v+.13+j*.18);
     const growing=(2+progress*(crop.item==='wheat'?15:11))*(.78+rng(i*17+k*3+j)*.36);
     const wind=Math.sin(s*1.9+k+j)*growing*.13;
     const green=night?'#5c7744':'#719343';
     line(g,xx,yy,xx+wind,yy-growing,crop.item==='wheat'&&progress>.82?(night?'#a58d59':'#e3ba63'):green,1.3);
     if(progress>.23){
      oval(g,xx+wind-2,yy-growing*.61,2.1,.85,green,-.58);
      oval(g,xx+wind+1.8,yy-growing*.77,2,.85,green,.56);
     }
     if(crop.item==='tomato'&&progress>.67)oval(g,xx+wind+1,yy-growing*.78,1.8,1.8,progress>.94?'#bc5138':'#87944d');
     if(crop.item==='wheat'&&progress>.81)oval(g,xx+wind,yy-growing,1.3,2.8,night?'#b49a64':'#f0ce82',-.26);
    }
   }
  }
  fences(g,5.4,3.3,3.5,3.3,s,night,view.door);
  if(buildings.tractor){
   const active=motion('tractor'),[x,y]=P(4.05+(active?Math.sin((1-active)*Math.PI)*1.75:0),4.55+(active?.25:0));
   hardware(g,0,x,y+(active?Math.sin(s*19)*.8:0),68,night,{face:active&&active<.5?-1:1});
   if(active>.07)for(let i=0;i<5;i++){
    const f=fract(s*.7+i/5);oval(g,x-22-f*19,y-4-f*8,3+f*5,1+f*3,night?'#a4a2872d':'#dac29661');
   }
   hits.push({kind:'machine',key:'tractor',x,y,w:34,h:50,working:active>0});
  }
  if(buildings.feeder){
   const active=motion('feeder'),[x,y]=P(5.9,3.88);
   hardware(g,1,x,y,49,night);
   if(active)for(let i=0;i<6;i++){const f=fract(s*2+i/6);oval(g,x+f*(i-3),y-18+f*15,1,1,'#caae64');}
   hits.push({kind:'machine',key:'feeder',x,y,w:25,h:37,working:active>0});
  }
  if(buildings.gate){
   const active=motion('gate'),[x,y]=P(7.62,3.33);
   hardware(g,2,x,y,view.door?50:28,night);
   if(active)oval(g,x+12,y-15,1.6,1.6,Math.sin(s*13)>0?'#f5c55b':'#a9844e');
   hits.push({kind:'machine',key:'gate',x,y,w:27,h:28,working:active>0});
  }
  // Animals sheltered in the barn are never painted as if they were outside.
  const flock=(view.animals||[]).filter(a=>!a.inside&&a.type!=='bee').slice(0,20)
   .map((a,i)=>animalPose(a,i,s,camera)).sort((a,b)=>a.y-b.y);
  for(const {a,x,y,i,face,graze,near} of flock){
   if(graze>.75)hardware(g,3,x+13*face,y+1,a.type==='hen'?8:14,night,{height:10});
   animal(g,a.type,x,y,face,s+i,night,graze);
   hits.push({kind:'animal',key:a.type,id:a.id,x,y,w:a.type==='hen'?13:28,h:a.type==='hen'?23:48,grazing:graze>.72,near});
  }
  if(view.inspectBarn){
   const indoors=(view.animals||[]).filter(a=>a.inside&&a.type!=='bee').slice(0,10).map((a,i)=>{
    const [x,y]=P(7.16+(i%4)*.35+Math.sin(s*.46+i)*.043,1.24+Math.floor(i/4)*.36+Math.cos(s*.53+i)*.05);
    return {a,x,y,i};
   }).sort((a,b)=>a.y-b.y);
   for(const {a,x,y,i} of indoors){
    g.save();g.translate(x,y);g.scale(.49,.49);
    animal(g,a.type,0,0,i%2?1:-1,s+i,night,ease((Math.sin(s*.7+i)+1)*.66));
    g.restore();
    hits.push({kind:'animal',key:a.type,id:a.id,x,y,w:14,h:27,inside:true});
   }
  }
  if(view.nightAlert||night&&view.wolf){
   const [x,y]=P(9.5+Math.sin(s*.5)*.22,6.8,0);
   oval(g,x,y+2,16,4,'#13141960');oval(g,x,y-6,13,4.4,'#5e6064');
   poly(g,[[x+8,y-8],[x+12,y-18],[x+14,y-10],[x+18,y-7],[x+11,y-4]],'#555760');
   line(g,x-12,y-6,x-18,y-9,'#595963',3.6);oval(g,x+14,y-8,1.1,1.1,'#ffd57a');
  }
  if(night){label(g,'الحظيرة',...P(7.9,2.8,18),true)}
  g.restore();
 }
 return {draw,pick,machineName};
})();
