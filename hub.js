const $=id=>document.getElementById(id),tg=window.Telegram?.WebApp
tg?.ready();tg?.expand()
const labels=['الساعة','التقويم','أذكار الصباح','أذكار المساء','مواقيت الصلاة','ملاحظاتي','حاسبة المعدل','جدول المتابعة']
const fmt=(d,opts,lang='ar-SA-u-ca-gregory')=>d.toLocaleDateString(lang,{timeZone:'Asia/Riyadh',...opts})
const dateText=d=>fmt(d,{dateStyle:'full'})+' • '+fmt(d,{dateStyle:'long'},'ar-SA-u-ca-islamic-umalqura')
let full=true,city='riyadh',index=[0,0],selected,screen=-1,version=0
function tick(){
 const now=new Date()
 $('clock').textContent=now.toLocaleTimeString('en-GB',{timeZone:'Asia/Riyadh',hour12:!full})
 $('today').textContent=fmt(now,{dateStyle:'full'})
}
tick();setInterval(tick,1000)
function display(html){
 $('view').innerHTML=html
 $('view').getAnimations().forEach(a=>{a.cancel();a.play()})
}
function home(){
 screen=-1;version++;tg?.BackButton?.hide();$('home').hidden=true
 display('<h2>تطبيقاتي</h2><div class="grid">'+labels.map((l,i)=>'<button><i>'+['🕒','📅','🌤️','🌙','🕌','📝','🎓','📚'][i]+'</i>'+l+'</button>').join('')+'</div>')
 document.querySelectorAll('.grid button').forEach((b,i)=>b.onclick=()=>openApp(i))
}
$('home').onclick=home;tg?.BackButton?.onClick(home);$('hero').onclick=()=>openApp(0)
function calendar(){
 const y=selected.getUTCFullYear(),m=selected.getUTCMonth(),day=selected.getUTCDate()
 const at=(month,d)=>new Date(Date.UTC(y,month,d,9))
 let html='<div class="row"><button id="prev">السابق</button><b>'+fmt(selected,{month:'long',year:'numeric'})+'</b><button id="next">التالي</button></div><div class="month">'
 html+=['ح','ن','ث','ر','خ','ج','س'].map(x=>'<span>'+x+'</span>').join('')+'<span></span>'.repeat(at(m,1).getUTCDay())
 for(let d=1;d<=at(m+1,0).getUTCDate();d++)html+='<button class="'+(d===day?'on':'')+'">'+d+'</button>'
 display(html+'</div><article>'+dateText(selected)+'</article><button id="now">اليوم</button>')
 document.querySelectorAll('.month button').forEach(b=>b.onclick=()=>{selected=at(m,+b.textContent);calendar()})
 $('prev').onclick=()=>{selected=at(m-1,1);calendar()}
 $('next').onclick=()=>{selected=at(m+1,1);calendar()}
 $('now').onclick=()=>openApp(1)
}
async function openApp(i){
 if(i>=5){location.assign(['/notes/','/student/?tab=gpa','/student/?tab=study'][i-5]+location.hash);return}
 const ticket=++version;screen=i;$('home').hidden=false;tg?.BackButton?.show()
 if(i===0){
 display('<h2>نظام عرض الساعة</h2><button id="format">التبديل إلى '+(full?'١٢':'٢٤')+' ساعة</button><article>'+dateText(new Date())+'</article>')
 $('format').onclick=()=>{full=!full;tick();openApp(0)};return
 }
 if(i===1){selected=new Date(fmt(new Date(),{},'sv-SE')+'T09:00:00Z');calendar();return}
 display('<p>جارٍ التحميل…</p>')
 try{
 const res=await fetch('/apps/data.json',{cache:'no-store'})
 if(!res.ok)throw Error()
 const data=await res.json()
 if(ticket!==version)return
 if(i===4){
 display('<h2>مواقيت الصلاة اليوم</h2><select aria-label="المدينة" id="cities"></select><div id="times"></div><small>تقديرات فلكية بطريقة أم القرى حسب توقيت السعودية</small>')
 for(const [key,[name]] of Object.entries(data.cities))$('cities').add(new Option(name,key))
 $('cities').value=city
 $('cities').onchange=()=>{
 city=$('cities').value
 $('times').innerHTML=data.cities[city][1].map(([n,t])=>'<div class="line"><b>'+n+'</b><span>'+t+'</span></div>').join('')
 };$('cities').onchange();return
 }
 const items=data.readings[i-2]
 function read(){
 const n=index[i-2]
 display('<h2>'+labels[i]+' · '+(n+1)+' / '+items.length+'</h2><progress max="'+items.length+'" value="'+(n+1)+'"></progress><article id="text"></article><div class="row"><button id="back">السابق</button><button id="forward">'+(n===items.length-1?'إعادة القراءة':'التالي')+'</button></div>')
 $('text').textContent=items[n];$('back').disabled=!n
 $('back').onclick=()=>{index[i-2]--;read()}
 $('forward').onclick=()=>{index[i-2]=(n+1)%items.length;read()}
 };read()
 }catch(e){if(ticket===version){display('<button id="retry">تعذّر التحميل، اضغط للمحاولة مجددًا</button>');$('retry').onclick=()=>openApp(i)}}
}
home()
