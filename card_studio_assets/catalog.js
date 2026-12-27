(()=>{'use strict';
const motifs=[
 ['سدو نجد','تراث'],['باب المصمك','تراث'],['قطّ عسيري','تراث'],['مشربية','تراث'],['كثبان','طبيعة'],
 ['نخل وظلال','طبيعة'],['أغصان الزيتون','نباتات'],['بتلات الربيع','نباتات'],['سرخس','نباتات'],['حديقة الحبر','نباتات'],
 ['هلال رمضان','مناسبات'],['فوانيس رمضان','مناسبات'],['بهجة العيد','مناسبات'],['أخضر الوطن','مناسبات'],['نجوم الشتاء','مواسم'],
 ['ورق قطني','هادئة'],['حواف مذهّبة','فاخرة'],['رخام ناعم','فاخرة'],['طبقات مجلّة','كولاج'],['قصاصات ورق','كولاج'],
 ['زوايا هندسية','جريئة'],['دوائر متقاطعة','جريئة'],['مسارات ضوئية','عصرية'],['مدار سماوي','عصرية'],['نقوش البحر','طبيعة']
];
const styles=['خطّ الحواف','ركنان هادئان','موجة جانبية','إطار مائل','مركز مفتوح','تدرّج القطع','توازن مرآتي','أثر خفيف'];
const backgrounds=Array.from({length:200},(_,id)=>{const [name,tag]=motifs[id>>3];return {id,name:name+' · '+styles[id%8],tag}});
const specs=[
 ['فستقي داكن','#102a25','#fffbec','#c1e18e','#446554'],['بيج نجدي','#ead8ba','#321d14','#a8512f','#b88761'],
 ['أسود وذهب','#16130f','#fff7e5','#f0c573','#8d6740'],['حبر أزرق','#13243c','#f6f3e7','#9cbbed','#345778'],
 ['نبيذي','#401926','#fff3ec','#e9ac9a','#875263'],['زيتوني','#343b23','#fff9e3','#c6c674','#788050'],
 ['وردي غباري','#f1d9df','#39202d','#ac5872','#ca8d9c'],['رملي','#fff0d0','#422a1d','#c1753e','#deb57d'],
 ['أخضر سعودي','#103e2e','#fff8e3','#e6ce84','#367852'],['عاجي','#faf6ec','#323028','#97774e','#c8b8a3'],
 ['ليلكي','#ebe0f7','#332143','#8762a8','#ad97c3'],['كحلي وفضّي','#18203d','#faf7ff','#bacde6','#54647c'],
 ['مرجاني','#f9d9cc','#49251e','#bc5844','#d88f78'],['أزرق جليدي','#dbedf7','#213449','#5d86ac','#81a5bc'],
 ['بترولي','#12353e','#fff7df','#78d3c3','#356d73'],['توتي','#462047','#fff0fd','#f3aad4','#864f81'],
 ['برتقال محروق','#692f21','#fff1d9','#f9a46b','#b96d47'],['ليموني','#f2edb5','#383019','#8a7227','#bca651'],
 ['داكن ترابي','#2d2924','#fff6e4','#cbb39a','#786653'],['مائي','#d8f1e8','#1e423b','#40947e','#77bca6'],
 ['رمادي دافئ','#e9e5e1','#382d2b','#997376','#b8a19e'],['أزرق كوبالت','#243577','#f7f7ff','#b3c1ff','#536bd1'],
 ['كوارتز','#f1e8e0','#36292d','#ad7976','#caa299'],['لوزي','#4b372c','#fff1dc','#f3c5a0','#93765c']
];
const palettes=specs.map(([name,bg,fg,accent,soft],id)=>({id,name,bg,fg,accent,soft}));
function draw(c,w,h,id=0,pid=0){
 id=Number(id);if(!Number.isInteger(id)||id<0||id>199)id=0;
 const f=id>>3,v=id%8,p=palettes[pid]||palettes[f===13?8:f===11||f===10?2:0];
 let seed=(id+47)*2654435761>>>0;
 const r=()=>((seed=Math.imul(seed,1664525)+1013904223>>>0)/4294967296),a=p.accent,s=p.soft;
 const points=(x,y,rr,n=4,rot=0)=>Array.from({length:n},(_,i)=>[x+Math.cos(i/n*6.283+rot)*rr,y+Math.sin(i/n*6.283+rot)*rr]);
 function path(arr,col,fill=true,l=2){c.beginPath();arr.forEach(([x,y],i)=>i?c.lineTo(x,y):c.moveTo(x,y));if(fill){c.closePath();c.fillStyle=col;c.fill()}else{c.lineWidth=l;c.strokeStyle=col;c.stroke()}}
 function line(col,l,fn){c.beginPath();fn();c.strokeStyle=col;c.lineWidth=l;c.stroke()}
 function dot(x,y,rr,col){c.beginPath();c.arc(x,y,rr,0,6.283);c.fillStyle=col;c.fill()}
 function ring(x,y,rr,col,l=2){line(col,l,()=>c.arc(x,y,rr,0,6.283))}
 function star(x,y,rr,n=5,col=a){const ps=[];for(let i=0;i<n*2;i++){const t=-Math.PI/2+i*Math.PI/n,j=i%2?rr*.42:rr;ps.push([x+Math.cos(t)*j,y+Math.sin(t)*j])}path(ps,col)}
 function rect(x,y,ww,hh,col){c.fillStyle=col;c.fillRect(x,y,ww,hh)}
 function leaf(x,y,rr,t,col){c.save();c.translate(x,y);c.rotate(t);c.beginPath();c.moveTo(0,0);c.quadraticCurveTo(rr*.7,-rr*.67,rr*1.28,0);c.quadraticCurveTo(rr*.72,rr*.54,0,0);c.fillStyle=col;c.fill();c.restore()}
 function arch(x,y,ww,hh,col,l){line(col,l,()=>{c.moveTo(x-ww/2,y+hh/2);c.lineTo(x-ww/2,y);c.quadraticCurveTo(x-ww/2,y-hh*.33,x,y-hh*.54);c.quadraticCurveTo(x+ww/2,y-hh*.33,x+ww/2,y);c.lineTo(x+ww/2,y+hh/2)})}
 function wave(col,l,ph,bias=0){line(col,l,()=>{for(let x=-145;x<145;x+=5){const yy=Math.sin(x*.055+ph)*9+bias; x===-145?c.moveTo(x,yy):c.lineTo(x,yy)}})}
 const placement=[
 [[90,85,0,1],[910,85,0,1],[90,915,3.14,1],[910,915,3.14,1]],
 [[98,105,-.26,1.37],[895,880,2.8,1.37]],
 [[48,350,1.57,1.4],[950,625,-1.57,1.4]],
 [[260,78,-.28,1.5],[770,933,2.82,1.5]],
 [[500,43,0,1.55],[500,955,3.14,1.55]],
 [[80,175,.55,.9],[146,82,.28,1.1],[879,830,3.5,.9],[817,935,3.18,1.1]],
 [[122,480,1.57,1.12],[880,480,-1.57,1.12]],
 [[94,85,.08,.9],[918,880,3.1,1.09],[890,115,1.7,.57]]
 ][v];
 c.save();c.fillStyle=p.bg;c.fillRect(0,0,w,h);c.scale(w/1000,h/1000);
 c.globalAlpha=.12;
 if([0,1,2,3,16,20].includes(f)){
  c.strokeStyle=a;c.lineWidth=v%2?3:2;c.strokeRect(19+v*3,22+v*2,962-v*6,956-v*4);
 }
 if(f===17||f===4||f===24||f===22){
  for(let i=0;i<6+v;i++){line(i%2?s:a,3,()=>{c.moveTo(-100,160+i*100+v*20);c.bezierCurveTo(250,-70+i*96,755,415+i*85,1100,54+i*98)})}
 }
 if(f===15){for(let i=0;i<215+v*15;i++)dot(r()*1000,r()*1000,1+r()*2,i%2?a:s)}
 if(f===18||f===19||f===20||f===21){
  const bands=[[[0,0],[235,0],[0,290]],[[1000,1000],[680,1000],[1000,660]],[[0,915],[210,1000],[0,1000]]];
  bands.forEach((b,j)=>{if((v+j)%3!==1)path(j===1?b.map(([x,y])=>[x,y-v*12]):b,j%2?s:a)})
 }
 c.globalAlpha=1;
 placement.forEach(([x,y,t,k],j)=>{
  c.save();c.translate(x,y);c.rotate(t);c.scale(k,k);c.globalAlpha=v===7?.32:.57;
  switch(f){
   case 0: for(let i=-4;i<=4;i++){path(points(i*24,0,14,4,0),i%2?s:a);path(points(i*24,-25,7,3,Math.PI/2),a);path(points(i*24,25,7,3,-Math.PI/2),a)}break;
   case 1: for(let i=0;i<3+v%3;i++)arch(0,0,61+i*18,85+i*15,i%2?s:a,3);for(let i=-1;i<2;i++)dot(i*13,20,3,a);break;
   case 2: for(let i=-4;i<5;i++){path([[i*23-11,12],[i*23,-18],[i*23+11,12]],i%2?a:s);rect(i*23-5,21,10,6,a);dot(i*23,-25,2.6,a)}break;
   case 3: for(let ix=-2;ix<=2;ix++)for(let iy=-1;iy<=1;iy++){const ps=points(ix*28,iy*27,16,8,.39);path([...ps,ps[0]],(ix+iy)%2?a:s,false,1.8);ring(ix*28,iy*27,5,a,1.5)}break;
   case 4: for(let i=0;i<5+v%3;i++)wave(i%2?a:s,2.5,i*.44+j*.5,i*7-20);break;
   case 5: line(s,4,()=>{c.moveTo(-13,44);c.quadraticCurveTo(-8,3,5,-22)});for(let i=0;i<9;i++)leaf(5,-20,28+i%3*7,-3.3+i*.43,i%2?s:a);break;
   case 6: line(s,2.4,()=>{c.moveTo(-66,26);c.quadraticCurveTo(-20,-29,65,-16)});for(let i=0;i<8;i++){const xx=-61+i*15,yy=24-i*8+i*i*.4;leaf(xx,yy,22,-1.2,i%2?a:s);leaf(xx,yy,16,.76,i%2?s:a)}break;
   case 7: for(let b=0;b<4;b++){const xx=-48+b*31,yy=Math.cos(b*1.6+j)*17;for(let i=0;i<6;i++)leaf(xx,yy,11,i*1.047,b%2?a:s);dot(xx,yy,3.6,a)}break;
   case 8: line(a,2,()=>{c.moveTo(-44,41);c.lineTo(58,-45)});for(let i=0;i<11;i++){const k=11+i*1.1;leaf(-43+i*9,40-i*8,k,-1.9,i%2?s:a);leaf(-43+i*9,40-i*8,k,.05,i%2?a:s)}break;
   case 9: for(let i=-3;i<=3;i++){const x=i*18,y=35-r()*66;line(s,1.5,()=>{c.moveTo(i*8,51);c.quadraticCurveTo(x-20,19,x,y)});for(let k=0;k<4;k++)leaf(x,y,11,k*1.57,a)}break;
   case 10: c.beginPath();c.arc(0,0,35,-1.08,4.2);c.quadraticCurveTo(29,17,16,-31);c.closePath();c.fillStyle=a;c.fill();star(38,-17,10);for(let i=0;i<6;i++)dot(-66+r()*119,-45+r()*83,1.2+r()*1.6,s);break;
   case 11: for(let i=-1;i<=1;i++){const x=i*47,y=i?3:-20;line(a,2,()=>{c.moveTo(x,y-47);c.lineTo(x,y-13)});path([[x,y-17],[x+10,y-8],[x+15,y+15],[x+8,y+23],[x-8,y+23],[x-15,y+15],[x-10,y-8]],s);line(a,2,()=>{c.moveTo(x,y-10);c.lineTo(x,y+20)});ring(x,y+5,7,a,1.4)}break;
   case 12: for(let i=0;i<21;i++){const xx=(r()-.5)*171,yy=(r()-.5)*98;if(i%4===0)star(xx,yy,3+r()*8,4);else if(i%4===1)ring(xx,yy,4+r()*5,s);else path(points(xx,yy,3+r()*4,3,r()*6),i%3?a:s)}break;
   case 13: for(let i=0;i<3;i++){const x=(i-1)*37;line(i%2?a:s,3,()=>{c.moveTo(x-12,22);c.lineTo(x-12,-7);c.lineTo(x,-7);c.lineTo(x,-20);c.lineTo(x+10,-20);c.lineTo(x+10,22);c.closePath()});}path([[-75,26],[-50,22],[36,22],[78,29]],a);break;
   case 14: for(let n=0;n<4;n++){const x=(n-1.5)*35,y=Math.cos(n*1.7)*17;for(let i=0;i<6;i++){const t=i*1.047;line(n%2?a:s,1.5,()=>{c.moveTo(x,y);c.lineTo(x+Math.cos(t)*15,y+Math.sin(t)*15)})}dot(x,y,2.5,a)}break;
   case 15: for(let i=0;i<33;i++){const x=(r()-.5)*155,y=(r()-.5)*98;line(i%2?s:a,.8,()=>{c.moveTo(x,y);c.quadraticCurveTo(x+7,y+2,x+3+r()*19,y+6)})}break;
   case 16: for(let i=0;i<3;i++){const rr=35+i*10;line(i%2?s:a,1.4,()=>{c.moveTo(-rr,rr);c.lineTo(-rr,-rr);c.lineTo(rr,-rr)})}star(-40,-40,6,4);break;
   case 17: for(let i=0;i<8;i++)wave(i%3?a:s,i%2?1.2:2.3,r()*3,i*5-12);break;
   case 18: for(let i=0;i<4;i++){c.save();c.rotate((r()-.5)*.9);rect(-81+i*16,-42+i*11,103,58,i%2?a:s);rect(-74+i*16,-35+i*11,35,2,p.bg);rect(-74+i*16,-29+i*11,25,2,p.bg);c.restore()}break;
   case 19: for(let i=0;i<3;i++){const y=i*22-32;const ps=[[-100,y]];for(let k=0;k<20;k++)ps.push([-98+k*10,y+r()*8]);ps.push([98,y+27],[-100,y+22]);path(ps,i%2?s:a)}break;
   case 20: for(let i=0;i<5;i++){const x=(i-2)*26;path([[x-18,-45],[x+11,-45],[x-4,46],[x-28,46]],i%2?a:s)}break;
   case 21: for(let i=0;i<5;i++){c.globalAlpha=.29;dot((i-2)*24,Math.sin(i*1.3+j)*22,24+r()*14,i%2?a:s)}break;
   case 22: for(let i=0;i<5;i++){const x=-96+i*23,y=-34+i*12;line(i%2?s:a,2,()=>{c.moveTo(x,y);c.lineTo(x+49,y);c.lineTo(x+67,y+14);c.lineTo(x+101,y+14)});ring(x+101,y+14,2.6,a,1.3)}break;
   case 23: for(let i=0;i<4;i++)ring(0,0,14+i*12,i%2?s:a,1);for(let i=0;i<9;i++)star((r()-.5)*152,(r()-.5)*94,2+r()*5,4,i%2?s:a);break;
   case 24: for(let i=0;i<5;i++){const xx=-63+i*30;for(let k=0;k<7;k++){const t=3.2+k*.42;line(i%2?a:s,1.3,()=>{c.moveTo(xx,16);c.quadraticCurveTo(xx+Math.cos(t)*13,10+Math.sin(t)*12,xx+Math.cos(t)*22,16+Math.sin(t)*30)})}ring(xx,15,4,a,1)}break;
  }
  c.restore();
 });
 c.restore();
 return p;
}
globalThis.CardArt={backgrounds,palettes,draw};
})();
