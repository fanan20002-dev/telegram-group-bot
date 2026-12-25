"use strict";
(()=>{
const $=id=>document.getElementById(id);
const tg=window.Telegram?.WebApp,initData=tg?.initData||"";
const audio=$("audio"),query=new URLSearchParams(location.search);
let list=[],base="",current=1,last=null,saveSeq=Promise.resolve(),loaded=false;
const state=(text,error=false)=>{$("status").textContent=text;$("status").classList.toggle("error",error);};
function norm(text){
  return text.trim().normalize("NFKC").replace(/[\u064B-\u065F\u0670\u0640]/g,"")
    .replace(/[أإآٱ]/g,"ا").replace(/ى/g,"ي").replace(/ة/g,"ه")
    .replace(/[٠-٩۰-۹]/g,c=>String("٠١٢٣٤٥٦٧٨٩".includes(c)?"٠١٢٣٤٥٦٧٨٩".indexOf(c):"۰۱۲۳۴۵۶۷۸۹".indexOf(c)));
}
function valid(n){return Number.isInteger(n)&&n>=1&&n<=114;}
async function authApi(endpoint,body){
  if(!initData)return null;
  const r=await fetch("/api/quran/"+endpoint,{method:"POST",credentials:"omit",cache:"no-store",keepalive:true,
     headers:{"Content-Type":"application/json","X-Telegram-Init-Data":initData},body:JSON.stringify(body)});
  if(!r.ok)throw Error("تعذر حفظ آخر سورة.");
  return r.json();
}
function persist(n){
  last=n;
  if(!initData){$("saveHint").textContent="لحفظ آخر سورة على حسابك، افتح المشغل من خاص البوت.";return;}
  // Serialize requests so rapid next presses cannot overwrite newer choices.
  saveSeq=saveSeq.catch(()=>{}).then(()=>authApi("save",{surah:n})).then(()=>{$("saveHint").textContent="✓ يتم حفظ آخر سورة اخترتها في حسابك.";}).catch(()=>{$("saveHint").textContent="تعذر حفظ آخر سورة حاليًا. الاستماع متاح.";});
}
function drawList(){
  const s=norm($("search").value).replace(/^سوره\s+/,"");
  const filtered=list.filter(x=>!s||String(x.id)===s||norm(x.name).includes(s)||norm(x.name).replace(/^ال/,"").includes(s)||(s==="ياسين"&&x.id===36));
  const root=$("surahs");root.replaceChildren();
  filtered.forEach(x=>{
    const b=document.createElement("button");b.type="button";b.className="surah"+(x.id===current?" active":"");b.setAttribute("aria-current",x.id===current?"true":"false");
    const num=document.createElement("span");num.className="number";num.textContent=x.id;
    const name=document.createElement("span");name.className="name-text";name.textContent=x.name;
    const icon=document.createElement("span");icon.className="icon";icon.textContent="▶";
    b.append(num,name,icon);b.addEventListener("click",()=>select(x.id,true,true));root.append(b);
  });
  $("empty").hidden=filtered.length!==0;$("count").textContent=filtered.length+" سورة";
}
function controls(){
  $("prev").disabled=!loaded||current<=1;$("next").disabled=!loaded||current>=114;
  $("play").disabled=!loaded;$("bookmark").disabled=!loaded||!last;
}
function play(){
  if(!loaded)return;
  const promise=audio.play();
  if(promise?.catch)promise.catch(()=>state("اضغط تشغيل مرة أخرى إذا لم يبدأ الصوت. تأكد من اتصال الإنترنت.",true));
}
function select(n,shouldPlay=false,save=true){
  if(!valid(n)||!loaded)return;
  audio.pause();
  current=n;
  const url=base+String(n).padStart(3,"0")+".mp3";
  audio.src=url;audio.load();
  const name=list[n-1].name;
  $("currentIndex").textContent="السورة "+n+" من 114";$("currentTitle").textContent="سورة "+name;
  $("play").textContent="▶ تشغيل";state("سورة "+name+" — اضغط تشغيل للاستماع.");
  if(save)persist(n);
  drawList();controls();
  if(shouldPlay)play();
}
$("play").addEventListener("click",()=>{if(!loaded)return;if(audio.paused){persist(current);play();}else audio.pause();});
$("prev").addEventListener("click",()=>select(current-1,!audio.paused,true));
$("next").addEventListener("click",()=>select(current+1,!audio.paused,true));
$("bookmark").addEventListener("click",()=>{if(last)select(last,false,true);});
$("search").addEventListener("input",drawList);
audio.addEventListener("play",()=>{state("جاري الاستماع إلى سورة "+list[current-1]?.name);$("play").textContent="Ⅱ إيقاف مؤقت";if(last!==current)persist(current);});
audio.addEventListener("pause",()=>{$("play").textContent="▶ تشغيل";});
audio.addEventListener("ended",()=>{if($("continuous").checked&&current<114)select(current+1,true,true);else state("انتهت التلاوة.");});
audio.addEventListener("waiting",()=>state("جاري تحميل الصوت…"));
audio.addEventListener("playing",()=>state("جاري الاستماع إلى سورة "+list[current-1]?.name));
audio.addEventListener("error",()=>{if(loaded)state("تعذر تشغيل المصدر الآن. أعد المحاولة أو افتح رابط المكتبة الصوتية أسفل الصفحة.",true);});
async function start(){
  controls();
  try{tg?.ready?.();tg?.expand?.();tg?.setHeaderColor?.("#124b38");tg?.setBackgroundColor?.("#124b38");}catch(_){}
  try{
    const r=await fetch("/quran/catalog.json",{cache:"no-store"});if(!r.ok)throw Error("catalog");
    const j=await r.json();
    if(j.base!=="https://cdn.mp3quran.net/audio/maher-muaiqly/r1/"||j.surahs?.length!==114||j.surahs.some((s,i)=>s.id!==i+1))throw Error("catalog");
    list=j.surahs;base=j.base;
    if(initData){
      try{const b=await authApi("last",{});if(valid(b?.surah))last=b.surah;$("saveHint").textContent="✓ يتم حفظ آخر سورة اخترتها في حسابك.";}
      catch(_){$("saveHint").textContent="الاستماع متاح؛ افتح المشغل من خاص البوت لحفظ آخر سورة.";}
    }else $("saveHint").textContent="لحفظ آخر سورة على حسابك، افتح المشغل من خاص البوت.";
    loaded=true;
    const requested=Number(query.get("surah"));
    select(valid(requested)?requested:(last||1),false,valid(requested));
  }catch(_){state("لم يتم تحميل قائمة السور. أعد فتح المشغل وحاول مجددًا.",true);}
}
start();
})();
