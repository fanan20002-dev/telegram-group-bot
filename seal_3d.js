/* Native WebGL scene for the Seal maze. All models are original procedural geometry. */
(function(){
'use strict';
const TAU=2*Math.PI;
function create(canvas){
 const gl=canvas.getContext('webgl',{alpha:false,antialias:true,powerPreference:'low-power'});
 if(!gl)return null;
 const vert=`attribute vec3 p,n; uniform mat4 vp; uniform vec3 origin, size; uniform float yaw;
 varying vec3 N,W; void main(){float s=sin(yaw),c=cos(yaw); vec3 a=p*size; W=origin+vec3(c*a.x+s*a.z,a.y,-s*a.x+c*a.z);vec3 v=n/size;N=normalize(vec3(c*v.x+s*v.z,v.y,-s*v.x+c*v.z));gl_Position=vp*vec4(W,1.);}`;
 const frag=`precision mediump float; varying vec3 N,W; uniform vec3 tint;uniform float material,tick; uniform sampler2D polar;
 void main(){vec3 n=normalize(N);float h=sin(W.x*16.+W.z*12.)*sin(W.y*31.-W.z*19.);vec3 col=tint;vec3 L=normalize(vec3(-.6,1.,.36));
 if(material==1.){float phase=W.x*11.+W.z*7.+tick*1.9;float y=W.z*18.-W.x*9.+tick*.8;float ripple=sin(phase+sin(y)*1.8)*sin(y+sin(phase));n=normalize(vec3(.095*cos(phase),1.,.16*cos(y)));vec2 coords=fract(vec2(W.x+W.z*.17,W.z-W.x*.13)*.058+.52);
 vec3 photo=texture2D(polar,coords+vec2(.005*sin(y),.006*cos(phase))).rgb;
 float depths=.74+.28*sin(W.x*.34-W.z*.23)*sin(W.z*.46);
 col=mix(col*.45,photo*1.28,.69)*depths*(.94+.13*ripple);
 col+=vec3(.035,.14,.17)*pow(max(0.,ripple),5.);}
 if(material==2.){float vein=pow(1.-abs(sin(W.x*26.+W.z*23.+sin(W.y*16.+W.z*7.)*.7)),10.);col=mix(col,vec3(.43,.81,.95),.16*vein+.09*h);vec3 fleck=texture2D(polar,fract(vec2(W.x+W.y*.1,W.z+W.y*.45)*.19)).rgb;
 float frost=.93+.09*sin(W.x*2.7-W.z*4.2)+.11*fleck.b;
 col*=frost;col+=vec3(.09,.19,.22)*pow(1.-abs(n.y),2.);}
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
 const tex=gl.createTexture();gl.bindTexture(gl.TEXTURE_2D,tex);
 gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,1,1,0,gl.RGBA,gl.UNSIGNED_BYTE,new Uint8Array([12,61,77,255]));
 gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR);
 gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE);
 gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE);
 gl.uniform1i(gl.getUniformLocation(prog,'polar'),0);
 const photo=new Image();photo.onload=()=>{
  if(gl.isContextLost())return;
  gl.bindTexture(gl.TEXTURE_2D,tex);gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,photo);
 };
 photo.src='/seal/water.webp';
 function mesh(triangles){const a=[];for(const t of triangles){const [A,B,C]=t;let u=[B[0]-A[0],B[1]-A[1],B[2]-A[2]],v=[C[0]-A[0],C[1]-A[1],C[2]-A[2]],nn=unit(cross(u,v));for(const point of t)a.push(point[0],point[1],point[2],...(point[3]||nn));}const b=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,b);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(a),gl.STATIC_DRAW);return [b,a.length/6];}
 function cross(a,b){return [a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];}
 function unit(a){const l=Math.hypot(...a)||1;return a.map(i=>i/l);}
 function sphere(){
  const tris=[],r=8,c=14;
  const pt=(i,j)=>{const t=Math.PI*i/r,f=TAU*j/c,a=[Math.sin(t)*Math.cos(f),Math.cos(t),Math.sin(t)*Math.sin(f)];return [...a,a]};
  for(let i=0;i<r;i++)for(let j=0;j<c;j++){const a=pt(i,j),b=pt(i+1,j),d=pt(i,j+1),e=pt(i+1,j+1);tris.push([a,b,d],[b,e,d]);}
  return mesh(tris);
 }
 const orb=sphere(),water=mesh([[[-1,0,-1],[-1,0,1],[1,0,-1]],[[1,0,-1],[-1,0,1],[1,0,1]]]);
 function iceMesh(salt){
  const base=[[-.46,-.34],[-.33,-.48],[.34,-.48],[.49,-.30],[.48,.31],[.31,.47],[-.32,.48],[-.49,.30]], t=[];
  const a=base.map(([x,z])=>[x,0,z]),b=base.map(([x,z],i)=>[x,.59+.12*Math.sin(salt+i*5.7),z]),c=base.map(([x,z],i)=>[x*.81,.78+.13*Math.sin(salt+i*2.15),z*.79]);
  for(let i=0;i<a.length;i++){const j=(i+1)%a.length;t.push([a[i],b[i],a[j]],[a[j],b[i],b[j]],[b[i],c[i],b[j]],[b[j],c[i],c[j]],[c[i],[.05,.94,0],c[j]]);}
  return t;
 }
 const floes=[0,3,7,11].map(iceMesh);
 const fin=mesh([[[0,0,-.44],[.10,.86,-.20],[0,.12,.57]],[[0,.12,.57],[.10,.86,-.20],[-.10,.86,-.20]],[[0,.12,.57],[-.10,.86,-.20],[0,0,-.44]],[[-.10,.86,-.20],[.10,.86,-.20],[0,0,-.44]]]);
 let last=null,wallSignature=null,wallBuffer=null;
 function part(m,x,y,z,sx,sy,sz,col,mat=0,angle=0){
  if(last!==m){last=m;gl.bindBuffer(gl.ARRAY_BUFFER,m[0]);gl.vertexAttribPointer(p,3,gl.FLOAT,false,24,0);gl.vertexAttribPointer(n,3,gl.FLOAT,false,24,12);}
  gl.uniform3f(loc.origin,x,y,z);gl.uniform3f(loc.size,sx,sy,sz);gl.uniform3fv(loc.tint,col);gl.uniform1f(loc.material,mat);gl.uniform1f(loc.yaw,angle);gl.drawArrays(gl.TRIANGLES,0,m[1]);
 }
 const shade={
  seal:[.51,.59,.62],sealBack:[.27,.37,.41],sealHead:[.65,.72,.71],sealCream:[.76,.80,.78],
  orca:[.10,.15,.21],orcaWhite:[.94,.98,.97],leopard:[.29,.37,.44],leopardWhite:[.66,.76,.77],
  eye:[.024,.05,.07],shine:[.75,.98,1],fish:[.22,.88,1],fishFin:[.14,.47,.79]
 };
 function local(root,angle,define){
  const c=Math.cos(angle),s=Math.sin(angle);
  const put=(x,y,z,sx,sy,sz,col,mat=0,a=0,m=orb)=>part(m,root[0]+c*x+s*z,root[1]+y,root[2]-s*x+c*z,sx,sy,sz,col,mat,angle+a);
  define(put);
 }
 function seal(root,angle,leopard){
  const body=leopard?shade.leopard:shade.seal,head=leopard?shade.leopard:shade.sealHead,cream=leopard?shade.leopardWhite:shade.sealCream;
  local(root,angle,(e)=>{
   e(0,0,-.06,.24,.16,.40,body,3);e(0,-.066,.021,.214,.105,.32,cream,3);
   e(0,.05,-.15,.208,.135,.26,leopard?body:shade.sealBack,3);
   e(0,.065,.20,.17,.14,.23,body,3);e(0,.12,.38,.145,.145,.17,head,3);
   e(0,.079,.507,.123,.079,.111,cream,3);
   for(const side of [-1,1]){
    e(side*.043,.115,.574,.058,.048,.043,cream);e(side*.10,.166,.466,.032,.035,.025,shade.eye);
    e(side*.11,.176,.480,.009,.012,.010,shade.shine,4);
    e(side*.21,-.054,.015,.064,.044,.196,body,3,side*.61);
    e(side*.079,-.042,-.47,.087,.046,.142,body,3,-side*.42);
   }
   e(0,.141,.577,.061,.039,.032,shade.eye);
  });
 }
 function orca(root,angle){
  local(root,angle,(e)=>{
   const o=shade.orca,w=shade.orcaWhite;
   e(0,.03,-.035,.245,.188,.47,o,3);e(0,.027,.28,.204,.165,.24,o,3);
   e(0,-.079,.18,.197,.082,.31,w);e(0,-.025,-.35,.137,.11,.208,o,3);
   e(0,.152,-.035,.43,.32,.43,o,0,0,fin);
   for(const side of [-1,1]){
    e(side*.169,.093,.343,.07,.050,.112,w,0,side*.39);
    e(side*.161,.062,.446,.024,.025,.024,shade.eye);
    e(side*.206,-.025,.013,.073,.049,.206,o,0,side*.72);
    e(side*.112,-.024,-.510,.139,.037,.081,o,0,-side*.15);
   }
  });
 }
 function fish(x,z,t,k,gold){
  const y=.20+Math.sin(t*2+k)*.046,angle=t*.9+k*.77;
  if(gold)part(orb,x,.018,z,.34,.012,.33,[.45,.24,.035],4);
  const body=gold?[1,.71,.22]:shade.fish,finColor=gold?[.83,.43,.08]:shade.fishFin;
  local([x,y,z],angle,e=>{
   e(0,0,0,.087,.073,.173,body,4);e(0,.09,-.009,.10,.119,.115,finColor,4,0,fin);
   e(0,0,-.142,.043,.094,.076,finColor,4);e(.063,.028,.094,.017,.018,.018,shade.eye);
   e(-.063,.028,.094,.017,.018,.018,shade.eye);
  });
 }
 function gate(x,z,t,open){
  const posts=[.29,.53,.56],glow=open?[.27,.98,.70]:[.95,.54,.21];
  for(const s of [-1,1]){part(orb,x+s*.29,.23,z,.085,.35,.089,posts,2);part(orb,x+s*.29,.45,z,.076,.069,.08,glow,4);}
  part(orb,x,.11,z,.41,.069,.22,posts,2);
  for(let i=0;i<14;i++){
   const a=Math.PI*i/13;part(orb,x+Math.cos(a)*.30,.28+Math.sin(a)*.30,z,.048,.054,.048,glow,4);
  }
  part(orb,x,.14,z,.21,.034,.114,open?[.09,.44+.14*Math.sin(t*3),.29]:[.43,.20,.06],4);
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
  const light=[[.17,.74,.63],[.82,.25,.24],[.63,.33,.87]][kind];
  part(orb,R[0],.027,R[1],.38,.009,.45,light,4,R[2]);
  const root=[R[0],.32+.018*Math.sin(t*5.5+i),R[1]];
  if(kind===1)orca(root,R[2]);else seal(root,R[2],kind===2);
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
   const triangles=[];
   for(let y=0;y<h;y++)for(let x=0;x<w;x++){
    const k=y*w+x,hash=(x*47+y*101+x*y*17)&255;
    const wall=Array.isArray(grid[y])||typeof grid[y]==='string'?Number(grid[y][x]):Number(grid[k]);
    if(wall===1)for(const corners of floes[hash%4])triangles.push(corners.map(v=>[v[0]+x-ox,v[1]*(.68+(hash%9)*.041),v[2]+y-oz]));
   }
   if(wallBuffer)gl.deleteBuffer(wallBuffer[0]);
   wallBuffer=triangles.length?mesh(triangles):null;wallSignature=sig;
   track.length=0;
  }
  if(wallBuffer)part(wallBuffer,0,0,0,1,1,1,[.68,.83,.95],2);
  if(board.exit)gate(board.exit.x-ox,board.exit.y-oz,t,board.remaining===0);
  for(const k of board.collectibles||[])if(Number.isInteger(k))fish(k%w-ox,Math.floor(k/w)-oz,t,k,k===board.gold);
  for(let i=0;i<(board.pursuers||[]).length;i++)actor(board.pursuers[i],i+1,t,w,h,i===0?1:2);
  actor(board.player,0,t,w,h,0);
  return true;
 }
 return {draw};
}
window.Seal3D={create};
})();
