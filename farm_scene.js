/* Original isometric farm illustrations. Motion is visual only; server time drives production. */
'use strict';
window.FarmScene=(()=>{
 const width=960,height=530;
 const photo=new Image(),pets=new Image(),places=new Image();
 photo.src='/farm/landscape.webp';pets.src='/farm/animals.webp';places.src='/farm/buildings.webp';
 const slices=new WeakMap();
 function atlas(img,index){
  if(!img.complete||!img.naturalWidth)return null;
  let rows=slices.get(img);
  if(!rows){
   rows=[];slices.set(img,rows);
   const p=document.createElement('canvas');p.width=img.naturalWidth;p.height=img.naturalHeight;
   const d=p.getContext('2d',{willReadFrequently:true});d.drawImage(img,0,0);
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
 function animal(g,k,x,y,face,step,dim=false){
  const base=dim?.84:1.05;
  const species={sheep:0,hen:1,cow:2,goat:3}[k];
  const sprite=species===undefined?null:atlas(pets,species);
  if(sprite){
   const sz=k==='cow'?59:k==='hen'?24:k==='goat'?48:49,w=sz*(dim?.92:1);
   const h=w*sprite[3]/sprite[2],bob=Math.sin(step*6)*1.35;
   g.save();g.translate(x,y);g.scale(face,1);
   oval(g,0,0,w*.40,4.4,'#1220186d');
   if(dim)g.filter='brightness(.67) saturate(.78)';
   g.drawImage(pets,...sprite,-w/2,-h+bob,w,h);g.restore();return;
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
 function draw(canvas,view,t,zoom=1){
  if(!canvas||!view)return;
  const g=canvas.getContext('2d');if(!g)return;
  const phase=view.phase||'day',night=phase==='night',dusk=phase==='dusk',s=Number(t)||0;
  g.setTransform(canvas.width/width,0,0,canvas.height/height,0,0);
  if(!realBackdrop(g,night,dusk))sky(g,night,dusk,s);
  g.save();g.translate(width/2,height*.54);g.scale(zoom,zoom);g.translate(-width/2,-height*.54);
  const verge=[P(-.3,-.2,-12),P(10.4,-.2,-12),P(10.4,8.6,-12),P(-.3,8.6,-12)];
  poly(g,verge,night?'#263936':'#695c3a');
  for(let u=0;u<10;u++)for(let v=0;v<8;v++)tile(g,u,v,night);
  road(g,[[0,3],[2,3],[4,3],[6,3],[7,3],[9,3],[9,1]],night);
  road(g,[[3,3],[3,5],[3,7],[6,7]],night);
  for(const [u,v] of [[0.1,0.3],[1,7.6],[5.1,7.5],[9.5,7.5],[9.8,5.2],[8,0.4],[.5,5.9]])tree(g,...P(u,v),32,night);
  const buildings=view.buildings||{};
  for(const k of ['house','store','mill','oven','dairy','barn','village']){
   if(k==='village'&&!(view.project?.tier>0)||k!=='village'&&!buildings[k])continue;
   const [u,v]=sit[k],big=k==='barn';
   const a=big?1.65:1.18,b=big?1.25:.95,h=(big?35:k==='mill'?40:27)+(Number(buildings[k]||1)-1)*4;
   const [ox,oy]=P(u+a*.55,v+b*.62);
   const realistic=setBuilding(g,k,ox,oy,Number(buildings[k]||1),night);
   if(!realistic)wall(g,u,v,a,b,h,night,roofs[k],true);
   const [x,y]=P(u+a*.54,v+b*.75,h);
   if(k==='mill')windmill(g,realistic?ox+8:x,realistic?oy-39:y+13,s,!!(view.jobs?.mill),night);
   if(k==='oven'&&view.jobs?.oven){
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
   poly(g,[P(u+.03,v),P(u+.81,v),P(u+.82,v+.64),P(u,v+.64)],night?'#554e43':'#a5764e',night?'#6f6752':'#cc9e65');
   for(let j=0;j<3;j++){
    line(g,...P(u+.16,v+.12+.18*j),...P(u+.65,v+.12+.18*j),night?'#685344':'#744d3a',1.3);
    const crop=planted.get(i);
    if(crop)for(let k=0;k<4;k++){
     const [xx,yy]=P(u+.15+k*.15,v+.13+j*.18);
     line(g,xx,yy,xx+Math.sin(s*2+k)*1.4,yy-8,crop.item==='wheat'?'#dfb964':'#57924b',1.75);
     if(crop.item==='tomato')oval(g,xx,yy-4,1.7,1.7,'#ba563c');
    }
   }
  }
  fences(g,5.4,3.3,3.5,3.3,s,night,view.door);
  // Animals that are already safe are inside the barn, not next to its gate.
  const flock=(view.animals||[]).filter(a=>!a.inside).slice(0,20).map((a,i)=>{
   const u=5.7+(i%5)*.53;
   const v=3.72+Math.floor(i/5)*.54;
   const wob=.23;
   const [x,y]=P(u+Math.sin(s*.46+i*1.4)*wob,v+Math.cos(s*.33+i)*wob);
   return {a,x,y,i};
  }).sort((a,b)=>a.y-b.y);
  for(const {a,x,y,i} of flock)animal(g,a.type,x,y,Math.cos(s*.46+i)>0?1:-1,s+i,night);
  if(view.nightAlert||night&&view.wolf){
   const [x,y]=P(9.5+Math.sin(s*.5)*.22,6.8,0);
   oval(g,x,y+2,16,4,'#13141960');oval(g,x,y-6,13,4.4,'#5e6064');
   poly(g,[[x+8,y-8],[x+12,y-18],[x+14,y-10],[x+18,y-7],[x+11,y-4]],'#555760');
   line(g,x-12,y-6,x-18,y-9,'#595963',3.6);oval(g,x+14,y-8,1.1,1.1,'#ffd57a');
  }
  if(night){label(g,'الحظيرة',...P(7.9,2.8,18),true)}
  g.restore();
 }
 return {draw};
})();
