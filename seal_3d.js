/* Native WebGL scene for the Seal maze. All models are original procedural geometry. */
(function(){
'use strict';
const TAU=2*Math.PI;
function create(canvas){
 const gl=canvas.getContext('webgl',{alpha:false,antialias:true,powerPreference:'low-power'});
 if(!gl)return null;
 const vert=`attribute vec3 p,n; uniform mat4 vp; uniform vec3 origin, size; uniform float yaw;
 varying vec3 N,W,V; void main(){V=p;float s=sin(yaw),c=cos(yaw); vec3 a=p*size; W=origin+vec3(c*a.x+s*a.z,a.y,-s*a.x+c*a.z);vec3 v=n/size;N=normalize(vec3(c*v.x+s*v.z,v.y,-s*v.x+c*v.z));gl_Position=vp*vec4(W,1.);}`;
 const frag=`precision mediump float; varying vec3 N,W,V; uniform vec3 tint;uniform float material,tick; uniform sampler2D polar,frostMap,exitSign;
 void main(){if(material==6.){gl_FragColor=texture2D(exitSign,V.xz+.5);return;}vec3 n=normalize(N);float h=sin(W.x*16.+W.z*12.)*sin(W.y*31.-W.z*19.);vec3 col=tint;vec3 L=normalize(vec3(-.6,1.,.36));
 if(material==1.){float phase=W.x*11.+W.z*7.+tick*1.9;float y=W.z*18.-W.x*9.+tick*.8;float ripple=sin(phase+sin(y)*1.8)*sin(y+sin(phase));n=normalize(vec3(.095*cos(phase),1.,.16*cos(y)));vec2 coords=fract(vec2(W.x+W.z*.17,W.z-W.x*.13)*.058+.52);
 vec3 photo=texture2D(polar,coords+vec2(.005*sin(y),.006*cos(phase))).rgb;
 float depths=.74+.28*sin(W.x*.34-W.z*.23)*sin(W.z*.46);
 col=mix(vec3(.028,.037,.046),photo*.56,.57)*depths*(.94+.13*ripple);
 col+=vec3(.012,.025,.035)*pow(max(0.,ripple),5.);}
 if(material==2.){float vein=pow(1.-abs(sin(W.x*26.+W.z*23.+sin(W.y*16.+W.z*7.)*.7)),10.);col=mix(col,vec3(.43,.81,.95),.16*vein+.09*h);vec3 fleck=texture2D(frostMap,fract(vec2(W.x+W.y*.1,W.z+W.y*.45)*.19)).rgb;
 float frost=.93+.09*sin(W.x*2.7-W.z*4.2)+.11*fleck.b;
 col*=frost*.62+fleck*.38;col+=vec3(.09,.19,.22)*pow(1.-abs(n.y),2.);}
 if(material==5.){
  vec2 uv=fract(vec2(W.x+W.z*.09,W.z-W.x*.07)*.123);
  vec3 frost=texture2D(frostMap,uv).rgb;
  col=mix(col,frost*1.11,.34);
  float tiny=texture2D(frostMap,uv+vec2(.003,.007)).r-frost.r;
  n=normalize(n+vec3(tiny*.22,0.,-tiny*.25));
 }
 if(material==3.)col*=.98+.10*h+.05*sin(W.x*62.-W.z*28.+sin(W.y*92.)*2.);
 float k=.58+.42*max(dot(n,L),0.);float spark=pow(max(0.,dot(n,normalize(L+vec3(.16,.8,.66)))),22.);
 gl_FragColor=vec4(col*k+vec3(.16,.22,.23)*spark+(material==4.?col*.40:vec3(0.)),1.);}`;
 function shader(t,code){const q=gl.createShader(t);gl.shaderSource(q,code);gl.compileShader(q);if(!gl.getShaderParameter(q,gl.COMPILE_STATUS))throw Error('3D shader unavailable');return q;}
 let prog;
 try{prog=gl.createProgram();gl.attachShader(prog,shader(gl.VERTEX_SHADER,vert));gl.attachShader(prog,shader(gl.FRAGMENT_SHADER,frag));gl.linkProgram(prog);if(!gl.getProgramParameter(prog,gl.LINK_STATUS))return null;}catch{return null;}
 gl.useProgram(prog);gl.enable(gl.DEPTH_TEST);gl.clearColor(.018,.075,.112,1);
 const loc={};for(const key of ['vp','origin','size','yaw','tint','material','tick'])loc[key]=gl.getUniformLocation(prog,key);
 const p=gl.getAttribLocation(prog,'p'),n=gl.getAttribLocation(prog,'n');
 gl.enableVertexAttribArray(p);gl.enableVertexAttribArray(n);
 function texture(unit,name,url,pixel){
  const tex=gl.createTexture();
  const bind=()=>{gl.activeTexture(gl.TEXTURE0+unit);gl.bindTexture(gl.TEXTURE_2D,tex)};
  bind();gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,1,1,0,gl.RGBA,gl.UNSIGNED_BYTE,new Uint8Array(pixel));
  gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE);
  gl.uniform1i(gl.getUniformLocation(prog,name),unit);
  const photo=new Image();photo.onload=()=>{
   if(gl.isContextLost())return;
   bind();gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,photo);
  };
  photo.src=url;
 }
 texture(0,'polar','/seal/water.webp',[12,61,77,255]);
 texture(1,'frostMap','/seal/ice.webp',[232,242,244,255]);
 const label=document.createElement('canvas');label.width=256;label.height=104;
 const labelCtx=label.getContext('2d');labelCtx.fillStyle='#ae232c';labelCtx.fillRect(0,0,256,104);
 labelCtx.strokeStyle='#fff1e3';labelCtx.lineWidth=7;labelCtx.strokeRect(8,8,240,88);
 labelCtx.direction='rtl';labelCtx.textAlign='center';labelCtx.textBaseline='middle';
 labelCtx.font='bold 69px Tahoma, sans-serif';labelCtx.fillStyle='#fff';labelCtx.fillText('خروج',128,53);
 gl.activeTexture(gl.TEXTURE2);gl.bindTexture(gl.TEXTURE_2D,gl.createTexture());
 gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,label);
 for(const n of [gl.TEXTURE_WRAP_S,gl.TEXTURE_WRAP_T])gl.texParameteri(gl.TEXTURE_2D,n,gl.CLAMP_TO_EDGE);
 gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR);
 gl.uniform1i(gl.getUniformLocation(prog,'exitSign'),2);

 function mesh(triangles){const a=[];for(const t of triangles){const [A,B,C]=t;let u=[B[0]-A[0],B[1]-A[1],B[2]-A[2]],v=[C[0]-A[0],C[1]-A[1],C[2]-A[2]],nn=unit(cross(u,v));for(const point of t)a.push(point[0],point[1],point[2],...(point[3]||nn));}const b=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,b);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(a),gl.STATIC_DRAW);return [b,a.length/6];}
 function cross(a,b){return [a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];}
 function unit(a){const l=Math.hypot(...a)||1;return a.map(i=>i/l);}
 function sphere(){
  const tris=[],r=8,c=14;
  const pt=(i,j)=>{const t=Math.PI*i/r,f=TAU*j/c,a=[Math.sin(t)*Math.cos(f),Math.cos(t),Math.sin(t)*Math.sin(f)];return [...a,a]};
  for(let i=0;i<r;i++)for(let j=0;j<c;j++){const a=pt(i,j),b=pt(i+1,j),d=pt(i,j+1),e=pt(i+1,j+1);tris.push([a,b,d],[b,e,d]);}
  return mesh(tris);
 }
 const sign=mesh([[[-.5,0,-.5],[-.5,0,.5],[.5,0,-.5]],[[.5,0,-.5],[-.5,0,.5],[.5,0,.5]]]);
 const crystal=(()=>{
  const tris=[],corners=[[0,0,.52],[.43,0,.23],[.43,0,-.23],[0,0,-.52],[-.43,0,-.23],[-.43,0,.23]];
  for(let i=0;i<corners.length;i++){const a=corners[i],b=corners[(i+1)%corners.length];tris.push([a,[0,.68,0],b],[b,[0,-.41,0],a]);}
  return mesh(tris);
 })();
 function facetedCut(points,height){
  const t=[];
  const a=points.map(([x,z])=>[x,0,z]),b=points.map(([x,z])=>[x*.62,height,z*.62]);
  for(let i=0;i<a.length;i++){const j=(i+1)%a.length;t.push([a[i],b[i],a[j]],[a[j],b[i],b[j]],[b[i],[0,height,0],b[j]],[a[j],[0,-.29,0],a[i]]);}
  return mesh(t);
 }
 const purpleCut=facetedCut([[0,.52],[.49,-.27],[-.49,-.27]],.64);
 const redCut=facetedCut([[-.38,-.48],[.38,-.48],[.54,-.29],[.54,.29],[.38,.48],[-.38,.48],[-.54,.29],[-.54,-.29]],.33);
 const orb=sphere(),water=mesh([[[-1,0,-1],[-1,0,1],[1,0,-1]],[[1,0,-1],[-1,0,1],[1,0,1]]]);
 function iceMesh(salt){
  const base=[[-.46,-.34],[-.33,-.48],[.34,-.48],[.49,-.30],[.48,.31],[.31,.47],[-.32,.48],[-.49,.30]], t=[];
  const a=base.map(([x,z])=>[x,0,z]),b=base.map(([x,z],i)=>[x,.59+.12*Math.sin(salt+i*5.7),z]),c=base.map(([x,z],i)=>[x*.81,.78+.13*Math.sin(salt+i*2.15),z*.79]);
  for(let i=0;i<a.length;i++){const j=(i+1)%a.length;t.push([a[i],b[i],a[j]],[a[j],b[i],b[j]],[b[i],c[i],b[j]],[b[j],c[i],c[j]],[c[i],[.05,.94,0],c[j]]);}
  return t;
 }
 const floes=[0,3,7,11].map(iceMesh);
 const fin=mesh([[[0,0,-.44],[.10,.86,-.20],[0,.12,.57]],[[0,.12,.57],[.10,.86,-.20],[-.10,.86,-.20]],[[0,.12,.57],[-.10,.86,-.20],[0,0,-.44]],[[-.10,.86,-.20],[.10,.86,-.20],[0,0,-.44]]]);
 let last=null,wallSignature=null,wallBuffer=null,lanesBuffer=null,probeSignature=null,openSamples=[];
 function part(m,x,y,z,sx,sy,sz,col,mat=0,angle=0){
  if(last!==m){last=m;gl.bindBuffer(gl.ARRAY_BUFFER,m[0]);gl.vertexAttribPointer(p,3,gl.FLOAT,false,24,0);gl.vertexAttribPointer(n,3,gl.FLOAT,false,24,12);}
  gl.uniform3f(loc.origin,x,y,z);gl.uniform3f(loc.size,sx,sy,sz);gl.uniform3fv(loc.tint,col);gl.uniform1f(loc.material,mat);gl.uniform1f(loc.yaw,angle);gl.drawArrays(gl.TRIANGLES,0,m[1]);
 }
 const shade={
  seal:[.80,.20,.23],sealBack:[.61,.08,.11],sealHead:[.94,.29,.32],sealCream:[.97,.59,.54],
  orca:[.10,.15,.21],orcaWhite:[.94,.98,.97],leopard:[.29,.37,.44],leopardWhite:[.66,.76,.77],
  eye:[.024,.05,.07],shine:[.75,.98,1],fish:[.22,.88,1],fishFin:[.14,.47,.79]
 };
 function local(root,angle,define){
  const c=Math.cos(angle),s=Math.sin(angle);
  const put=(x,y,z,sx,sy,sz,col,mat=0,a=0,m=orb)=>part(m,root[0]+c*x+s*z,root[1]+y,root[2]-s*x+c*z,sx,sy,sz,col,mat,angle+a);
  define(put);
 }
 function seal(root,angle,leopard,kick){
  const body=leopard?shade.leopard:shade.seal,head=leopard?shade.leopard:shade.sealHead,cream=leopard?shade.leopardWhite:shade.sealCream;
  local(root,angle,(e)=>{
   e(0,0,-.06,.24,.16,.40,body,3);e(0,-.066,.021,.214,.105,.32,cream,3);
   e(0,.05,-.15,.208,.135,.26,leopard?body:shade.sealBack,3);
   e(0,.065,.20,.17,.14,.23,body,3);e(0,.12,.38,.145,.145,.17,head,3);
   e(0,.079,.507,.123,.079,.111,cream,3);
   for(const side of [-1,1]){
    e(side*.043,.115,.574,.058,.048,.043,cream);e(side*.10,.166,.466,.032,.035,.025,shade.eye);
    e(side*.11,.176,.480,.009,.012,.010,shade.shine,4);
    e(side*.21,-.054,.015,.064,.044,.196,body,3,side*(.54+kick*.25));
    e(side*.079+kick*.046,-.042,-.47,.087,.046,.142,body,3,-side*.42+kick*.22);
   }
   e(0,.141,.577,.061,.039,.032,shade.eye);
  });
 }
 function ghost(root,angle,kick){
  local(root,angle,(e)=>{
   const mist=[.085,.52,.71],sky=[.36,.83,1],soul=[.62,.92,1];
   e(0,.04,0,.235,.19,.33,mist,3);
   e(0,.15,.18,.194,.181,.245,sky,3);
   e(0,.085,.35,.153,.118,.129,soul,3);
   // A tapered vapor tail and two shifting wisps, distinct from the seal guard.
   e(kick*.07,.02,-.33,.121,.103,.22,mist,3,kick*.29);
   e(kick*.08,.014,-.50,.067,.064,.117,sky,4,kick*.35);
   for(const side of [-1,1]){
    e(side*.187,-.03,-.043,.073,.045,.19,mist,3,side*.77);
    e(side*.072,.158,.407,.036,.052,.026,shade.eye);
    e(side*.072,.171,.428,.012,.015,.011,[.87,1.,.99],4);
   }
  });
 }
 function jewel(x,z,t,k,gold,type){
  const y=.17+Math.sin(t*2.2+k)*.045,angle=t*.78+k*.52;
  const color=gold?[.98,.62,.10]:[[.07,.50,.83],[.50,.18,.83],[.90,.11,.29]][type]||[.09,.53,.81];
  const model=gold?crystal:type===1?purpleCut:type===2?redCut:crystal;
  part(orb,x,.024,z,gold?.28:.19,.009,.17,gold?[.51,.28,.051]:[.13,.29,.39],0);
  part(model,x,y,z,gold?.45:.31,gold?.49:.36,gold?.44:.33,color,4,angle);
  part(orb,x-.021,y+.12,z,.019,.025,.018,gold?[1,.97,.62]:[.60,.86,1],4);
 }
 function keyModel(x,z,t){
  const y=.16+.049*Math.sin(t*3.5),gold=[1,.63,.14];
  part(orb,x,.032,z,.37,.010,.37,[.53,.28,.053],4);
  local([x,y,z],.38*Math.sin(t*2.2),e=>{
   const radius=.183;
   for(let i=0;i<13;i++){
    const a=i*Math.PI*2/13;e(Math.cos(a)*radius,0,Math.sin(a)*radius-.22,.059,.047,.059,gold,4);
   }
   e(0,0,.08,.042,.043,.221,gold,4);e(.076,0,.257,.10,.046,.043,gold,4);e(.051,0,.147,.074,.046,.039,gold,4);
   e(-.11,.038,-.323,.026,.021,.027,[1,.93,.68],4);
  });
 }
 function gate(x,z,t,open){
  const posts=[.20,.38,.48],glow=open?[.31,.99,.64]:[1,.60,.15];
  for(const side of [-1,1]){
   part(orb,x+side*.33,.28,z,.07,.39,.09,posts,2);
   part(orb,x+side*.33,.58,z,.076,.061,.077,glow,4);
   for(let i=0;i<3;i++){
    const px=x+side*(open?.34:.07+i*.091),pz=z-(open?i*.14:0);
    part(orb,px,.254,pz,.034,.253,.030,open?[.34,.63,.58]:[.51,.39,.26],2);
   }
  }
  for(let i=0;i<13;i++){
   const a=Math.PI*i/12;
   part(orb,x+Math.cos(a)*.33,.28+Math.sin(a)*.33,z,.048,.061,.050,glow,4);
  }
  const color=open?[.12,.61+.12*Math.sin(t*3),.42]:[.39,.23,.07];
  part(orb,x,.024,z,.30,.012,.21,color,4);
  part(sign,x,.70,z+.03,.71,1,.34,[1,1,1],6);
 }
 const track=[];
 function actor(node,i,t,width,height,kind){
  if(!node)return;
  const tx=node.x-(width-1)/2,tz=node.y-(height-1)/2;
  let R=track[i];if(!R)R=track[i]=[tx,tz,Math.PI,t,tx,tz];
  if(tx!==R[4]||tz!==R[5]){
   if(Math.abs(tx-R[4])+Math.abs(tz-R[5])>2){R[0]=tx;R[1]=tz;}
   else R[2]=Math.atan2(tx-R[4],tz-R[5]);
   R[4]=tx;R[5]=tz;
  }
  const f=1-Math.exp(-26*Math.max(0,Math.min(.15,t-R[3])));R[3]=t;
  R[0]+=(tx-R[0])*f;R[1]+=(tz-R[1])*f;
  const light=[[.91,.16,.19],[.13,.58,.82],[.56,.30,.78]][kind];
  part(orb,R[0],.027,R[1],.38,.009,.45,light,4,R[2]);
  const stroke=Math.min(1,Math.hypot(R[4]-R[0],R[5]-R[1])*2.1);
  const kick=stroke*Math.sin(t*19+i*2);
  const root=[R[0],.32+.018*Math.sin(t*5.5+i)+kick*.027,R[1]];
  if(kind===1)ghost(root,R[2],kick);else seal(root,R[2],kind===2,kick);
  if(stroke>.13){
   const wake=.2+.1*stroke,x=R[0]-Math.sin(R[2])*.43,z=R[1]-Math.cos(R[2])*.43;
   part(orb,x,.021,z,wake,.008,.11,[.47,.70,.77],0,R[2]);
  }
 }
 function draw(board){
  const w=board?.width,h=board?.height,grid=board?.grid;if(!w||!h||!grid||gl.isContextLost())return false;
  const d=Math.min(1.45,window.devicePixelRatio||1,1100/Math.max(canvas.clientWidth,canvas.clientHeight,1)),W=Math.max(1,Math.round(canvas.clientWidth*d)),H=Math.max(1,Math.round(canvas.clientHeight*d));
  if(canvas.width!==W||canvas.height!==H){canvas.width=W;canvas.height=H;}
  gl.viewport(0,0,W,H);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);last=null;
  const t=performance.now()/1000;
  // Orthographic top-oblique camera: world y/z project separately, and Z-buffer resolves geometry.
  const portrait=H>W, s=portrait?.89:.79,c=Math.sqrt(1-s*s),aspect=W/H,halfY=Math.max(h*.5*s+.5,(w*.5+.22)/aspect);
  const halfX=halfY*aspect,depth=Math.max(w,h)+8,camOffset=.22;
  gl.uniformMatrix4fv(loc.vp,false,new Float32Array([1/halfX,0,0,0,0,c/halfY,-s/depth,0,0,-s/halfY,-c/depth,0,0,-camOffset/halfY,0,1]));
  gl.uniform1f(loc.tick,t%500);
  part(water,0,-.04,0,halfX*1.18,1,halfY/s*1.27,[.07,.39,.50],1);
  const ox=(w-1)/2,oz=(h-1)/2;
  const sig=w+'x'+h+':'+grid.join(';');
  if(sig!==wallSignature){
   const triangles=[],lanes=[];openSamples=[];
   for(let y=0;y<h;y++)for(let x=0;x<w;x++){
    const k=y*w+x,hash=(x*47+y*101+x*y*17)&255;
    const wall=Array.isArray(grid[y])||typeof grid[y]==='string'?Number(grid[y][x]):Number(grid[k]);
    if(wall===1)for(const corners of floes[hash%4])triangles.push(corners.map(v=>[v[0]+x-ox,v[1]*(.57+(hash%9)*.031),v[2]+y-oz]));
    else {
     const X=x-ox,Z=y-oz,d=.51,y0=.01;
     const a=[X-d,y0,Z-d],b=[X-d,y0,Z+d],c=[X+d,y0,Z-d],e=[X+d,y0,Z+d];
     lanes.push([a,b,c],[c,b,e]);openSamples.push([X,Z]);
    }
   }
   if(wallBuffer)gl.deleteBuffer(wallBuffer[0]);
   if(lanesBuffer)gl.deleteBuffer(lanesBuffer[0]);
   wallBuffer=triangles.length?mesh(triangles):null;lanesBuffer=lanes.length?mesh(lanes):null;wallSignature=sig;
   track.length=0;
  }
  if(lanesBuffer)part(lanesBuffer,0,0,0,1,1,1,[.96,.98,1],5);
  if(wallBuffer)part(wallBuffer,0,0,0,1,1,1,[.30,.41,.50],2);
  if(board.exit)gate(board.exit.x-ox,board.exit.y-oz,t,board.status==="cleared"||board.status==="won");
  if(Number.isInteger(board.keyCell))keyModel(board.keyCell%w-ox,Math.floor(board.keyCell/w)-oz,t);
  for(const k of board.collectibles||[])if(Number.isInteger(k))jewel(k%w-ox,Math.floor(k/w)-oz,t,k,k===board.gold,({blue:0,purple:1,red:2})[board.gemTypes?.[k]]??0);
  for(let i=0;i<(board.pursuers||[]).length;i++)actor(board.pursuers[i],i+1,t,w,h,i===0?1:2);
  actor(board.player,0,t,w,h,0);
  // An iOS/WebGL surface can exist but return a black buffer. Probe visible
  // white lanes once per new geometry or canvas size, not in the frame loop.
  const probe=W+'x'+H+':'+sig;
  if(probeSignature!==probe&&openSamples.length){
    let visible=false; const rgba=new Uint8Array(4);
    for(const n of [.12,.46,.80]){
      const [x,z]=openSamples[Math.floor((openSamples.length-1)*n)];
      const px=Math.floor((x/halfX+1)*W/2),py=Math.floor(((.01*c-z*s-camOffset)/halfY+1)*H/2);
      if(px<0||py<0||px>=W||py>=H)continue;
      gl.readPixels(px,py,1,1,gl.RGBA,gl.UNSIGNED_BYTE,rgba);
      if(rgba[0]+rgba[1]+rgba[2]>220){visible=true;break}
    }
    if(!visible)return false;
    probeSignature=probe;
  }
  return true;
 }
 return {draw};
}
window.Seal3D={create};
})();
