'use strict'
// A call is bound to this page and an explicit local gesture. A poll, reload
// or another session of the same Telegram account cannot turn on the mic.
const Voice=(()=>{
 const el=id=>document.getElementById(id)
 const device=Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join('')
 const box=el('voice'), invite=el('callInvite'), accept=el('callAccept'), decline=el('callDecline'),
       mute=el('callMute'), end=el('callEnd'), hint=el('callHint'), status=el('callStatus')
 const Audio=window.AudioContext||window.webkitAudioContext
 const supported=!!(Audio&&window.AudioWorkletNode&&crypto.subtle&&navigator.mediaDevices?.getUserMedia)
 const curve={name:'ECDH',namedCurve:'P-256'}
 let state, session, pending=false, message=''
 function paint(){
  if(!state)return
  const idle=state.phase==='idle',ring=state.phase==='ring',talk=state.phase==='talk'
  const incoming=ring&&!state.outgoing, active=!!session?.stream, muted=!!session?.muted
  box.hidden=false;box.dataset.phase=state.phase
  invite.hidden=!idle;invite.disabled=pending||state.wait>0||state.available===false||!supported
  accept.hidden=decline.hidden=!incoming
  accept.disabled=pending||!supported;decline.disabled=pending
  mute.hidden=!talk||!active
  mute.textContent=muted?'تشغيل الميكروفون':'كتم الميكروفون'
  mute.setAttribute('aria-pressed',String(muted))
  end.hidden=!(talk||ring&&state.outgoing)
  end.disabled=pending
  end.textContent=talk?'إنهاء المكالمة':'إلغاء الدعوة الصوتية'
  el('ringTime').textContent=ring?num(Math.ceil(state.left))+' ث':''
  let title='صوت خاص', info=''
  if(idle){
   if(pending)title='جارٍ الإرسال…'
   else if(state.wait>0)title='انتظر '+num(Math.ceil(state.wait))+' ث'
   info=message||(state.available===false?'تتاح المكالمة بعد اكتمال اللاعبين.':'يبدأ الصوت بعد موافقة جميع اللاعبين.')
  }else if(ring){
   title=incoming?'دعوة للمكالمة':'بانتظار موافقة الجميع…'
   info=incoming?'المكالمة اختيارية. لن يعمل الميكروفون حتى يقبل الجميع.':num(state.approved)+' من '+num(state.count)+' وافقوا. الميكروفون لم يعمل بعد.'
  }else if(talk){
   title=active?(muted?'الميكروفون مكتوم':session.heard?'المكالمة متصلة':'الميكروفون يعمل · بانتظار صوت اللاعبين'):'جارٍ توصيل المكالمة…'
   info=active?'ينقطع الصوت عند مغادرة الصفحة أو انتهاء اللعب.':'اسمح باستخدام الميكروفون لإكمال الاتصال.'
  }else title='المكالمة مفتوحة في صفحة أخرى'
  if(!supported&&(idle||incoming))info='الصوت غير مدعوم هنا. جرّب تحديث تيليجرام أو استخدم المحادثة الكتابية.'
  if(status.textContent!==title)status.textContent=title
  hint.textContent=info
 }
 function stop(){
  const s=session
  session=null
  if(!s)return
  clearTimeout(s.timer)
  s.stream?.getTracks().forEach(t=>t.stop())
  for(const peer of s.peers||[]){peer.node?.disconnect();peer.socket?.close();}
  s.source?.disconnect()
  s.ctx.close().catch(()=>{})
 }
 function reset(){
  stop();state=null;message='';pending=false;box.hidden=true
 }
 function leave(){
  const callId=session?.id
  reset()
  if(callId)postArena('voice_end',{callId},true).catch(()=>{})
 }
 function hangup(error=''){
  if(!session&&!state?.outgoing)return
  const callId=session?.id||state?.id
  stop()
  message=error||'أنهيت المكالمة.'
  if(error)notice(error)
  pending=true
  if(state)state={phase:'idle',wait:4}
  paint()
  if(callId)request('voice_end',{callId})
  else{pending=false;paint()}
 }
 async function start(incoming){
  if(!supported||pending||session||!state)return
  if(incoming?state.phase!=='ring'||state.outgoing:state.phase!=='idle')return
  unlock();effect('tap')
  pending=true;message='';paint()
  try{
   const ctx=new Audio({latencyHint:'interactive'})
   const current=session={ctx,id:incoming?state.id:null,incoming}
   // Unlock audio on the tap, without asking for a capture device.
   ctx.resume().catch(()=>{})
   if(!ctx.audioWorklet)throw Error()
   const pair=await crypto.subtle.generateKey(curve,false,['deriveKey'])
   const bytes=await crypto.subtle.exportKey('raw',pair.publicKey)
   if(current!==session)return
   current.privateKey=pair.privateKey
   request(incoming?'voice_accept':'voice_invite',{callId:current.id,key:btoa(String.fromCharCode(...new Uint8Array(bytes)))})
  }catch{
   pending=false;stop();message='تعذّر تجهيز الصوت. يمكنك مواصلة اللعب والكتابة.';paint();notice(message)
  }
 }
 async function openPeer(s,part){
  const raw=Uint8Array.from(atob(part.key),ch=>ch.charCodeAt(0))
  const pub=await crypto.subtle.importKey('raw',raw,curve,false,[])
  const key=await crypto.subtle.deriveKey({name:'ECDH',public:pub},s.privateKey,{name:'AES-GCM',length:256},false,['encrypt','decrypt'])
  if(session!==s)throw Error('cancelled')
  const peer={key,socket:new WebSocket((location.protocol==='https:'?'wss://':'ws://')+location.host+'/arena/voice')}
  s.peers.push(peer)
  const socket=peer.socket
  socket.binaryType='arraybuffer'
  return new Promise((resolve,reject)=>{
   socket.onopen=()=>{if(session===s)socket.send(part.ticket);else reject(Error('cancelled'))}
   socket.onerror=()=>{reject(Error('socket'));if(session===s&&s.stream)hangup('تعذّر الاتصال الصوتي.')}
   socket.onclose=()=>{reject(Error('closed'));if(session===s)hangup('انتهى الاتصال الصوتي.')}
   socket.onmessage=async({data})=>{
    if(session!==s)return
    if(data==='ready'){resolve(peer);return}
    if(!peer.node||!(data instanceof ArrayBuffer)||data.byteLength!==1308)return
    try{
     const frame=await crypto.subtle.decrypt({name:'AES-GCM',iv:new Uint8Array(data,0,12)},key,new Uint8Array(data,12))
     if(session===s&&peer.node){
      peer.node.port.postMessage(frame,[frame])
      if(!s.heard){s.heard=true;paint()}
     }
    }catch{if(session===s)hangup('تعذّر استقبال صوت المكالمة.')}
   }
  })
 }
 async function connect(s,call){
  const ctx=s.ctx
  s.peers=[]
  s.timer=setTimeout(()=>{if(s===session)hangup('انتهت مهلة الاتصال الصوتي.')},16000)
  try{
   if(!Array.isArray(call.peers)||![1,2].includes(call.peers.length))throw Error('peers')
   await ctx.audioWorklet.addModule('/arena/stream.js')
   if(session!==s)return
   const peers=await Promise.all(call.peers.map(part=>openPeer(s,part)))
   if(session!==s||document.hidden)return
   // No capture request until this page has explicitly accepted and every peer pipe is ready.
   const stream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true},video:false})
   if(session!==s||document.hidden){stream.getTracks().forEach(t=>t.stop());return}
   s.stream=stream
   const track=stream.getAudioTracks()[0]
   track.onended=()=>{if(session===s)hangup('توقف الميكروفون.')}
   if(ctx.state!=='running')await ctx.resume()
   if(session!==s)return
   s.source=ctx.createMediaStreamSource(stream)
   for(const peer of peers){
    const {socket,key}=peer
    const node=peer.node=new AudioWorkletNode(ctx,'xo-voice',{outputChannelCount:[1]})
    node.onprocessorerror=()=>{if(session===s)hangup('توقفت معالجة الصوت.')}
    s.source.connect(node);node.connect(ctx.destination)
    node.port.onmessage=async({data})=>{
     if(s!==session||s.muted||socket.bufferedAmount>10464||socket.readyState!==1)return
     try{
      const iv=crypto.getRandomValues(new Uint8Array(12))
      const bytes=await crypto.subtle.encrypt({name:'AES-GCM',iv},key,data)
      const packet=new Uint8Array(1308)
      packet.set(iv);packet.set(new Uint8Array(bytes),12)
      if(session===s&&!s.muted&&socket.readyState===1)socket.send(packet)
     }catch{if(session===s)hangup('تعذّر إرسال الصوت.')}
    }
   }
   clearTimeout(s.timer);paint()
  }catch(e){
   if(session===s)hangup(e.name==='NotAllowedError'?'لم يُسمح بالميكروفون. فعّل إذن الميكروفون لتيليجرام ثم حاول مجددًا.':'تعذّر فتح المكالمة. تقدر تواصل اللعب والكتابة.')
  }
 }
 function render(next){
  if(!next){reset();return}
  const prev=state
  state=next
  if(next.phase==='ring'){
   if(next.outgoing&&session&&!session.incoming)session.id=next.id
   if(next.id!==prev?.id){
    message=''
    if(!next.outgoing)effect('chat')
   }
  }else if(next.phase==='talk'){
   if(session?.id===next.id&&!session.connecting){
    session.connecting=true
    connect(session,next)
   }else if(!session&&!pending){
    // A late acceptance must never re-enable a cancelled call.
    pending=true;request('voice_end',{callId:next.id})
   }
  }else if(!pending){
   if(next.phase==='idle'&&next.id&&next.id===prev?.id&&prev.phase!=='idle'){
    if(next.reason==='declined')message=prev.outgoing?'رفض أحد اللاعبين المكالمة.':'رفضت المكالمة. يمكنك مواصلة اللعب.'
    else if(next.reason==='missed')message='انتهت مهلة الرد على المكالمة.'
    else if(!message)message='انتهت المكالمة الصوتية.'
   }
   stop()
  }
  paint()
  if(next.phase==='ring'&&!next.outgoing&&next.id!==prev?.id)box.scrollIntoView({block:'nearest'})
 }
 function settled(action,ok){
  if(!action.startsWith('voice_'))return
  pending=false
  if(!ok&&['voice_invite','voice_accept'].includes(action))stop()
  paint()
 }
 invite.onclick=()=>start(false)
 accept.onclick=()=>start(true)
 decline.onclick=()=>{
  pending=true;paint();request('voice_decline',{callId:state.id})
 }
 end.onclick=()=>hangup()
 mute.onclick=()=>{
  if(!session?.stream)return
  session.muted=!session.muted
  session.stream.getAudioTracks().forEach(t=>{t.enabled=!session.muted})
  paint()
 }
 return {device,render,leave,reset,settled}
})()
