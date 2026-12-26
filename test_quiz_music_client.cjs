const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict')
const events=[],claps=[],starts=[],nodes=new Map()
const el=id=>{
 if(!nodes.has(id))nodes.set(id,{classList:{toggle(){}},setAttribute(){},addEventListener(){},querySelector(){return null}})
 return nodes.get(id)
}
const overlays=[]
const make=()=>({children:[],setAttribute(){},append(x){this.children.push(x)},remove(){}})
const document={hidden:false,getElementById:el,addEventListener(){},createElement:make,body:{append(x){overlays.push(x)}}}
let t=1
class Audio{
 constructor(){this.state='running';this.destination={};this.currentTime=1}
 resume(){this.state='running';return Promise.resolve()}
 suspend(){this.state='suspended';return Promise.resolve()}
 decodeAudioData(){events.push('decode');return Promise.resolve({duration:20})}
 createGain(){return {gain:{setValueAtTime(){},setTargetAtTime(){},cancelScheduledValues(){}},connect(){},disconnect(){}}}
 createBufferSource(){
  const node={loop:false,connect(){},disconnect(){},start(at){starts.push(at);events.push(node.loop?'loop':'start')},stop(){events.push('stop')}}
  return node
 }
}
const context={window:{AudioContext:Audio,addEventListener(){},Telegram:{WebApp:{initData:'test'}}},document,location:{search:''},URLSearchParams,AbortSignal,Uint8Array,atob,
 performance:{now:()=>t},Voice:{device:"test"},localStorage:{},setInterval(){},clearTimeout,setTimeout:(fn,ms)=>setTimeout(fn,Math.min(ms,10)),celebrateEffects:[],
 fetch:async (url,opts)=>{
 if(url.startsWith('/arena/applause-')){claps.push(url);return {ok:true,arrayBuffer:async()=>new ArrayBuffer(1)}}
 if(url==='/api/arena'){const action=JSON.parse(opts.body).action;if(action==='quiz_result_audio'){events.push('result_fetch');return {ok:true,json:async()=>({audio:'AA=='})}}assert.equal(action,'quiz_prompt_audio');events.push('voice_fetch');return {ok:true,json:async()=>({audio:'AA==',startsIn:3.6,stakeAudio:'AA==',stakeStartsIn:.6})}}
 assert.equal(url,'/arena/quiz-score-v2.mp3?v=lahzat-alhasm1');events.push('fetch');return {ok:true,arrayBuffer:async()=>new ArrayBuffer(1)}
}};
vm.createContext(context);vm.runInContext(fs.readFileSync(path.join(__dirname,'arena.js'),'utf8'),context)
const run=(code)=>vm.runInContext(code,context)
const idle=()=>new Promise(r=>setImmediate(r))
;(async()=>{
 run("unlock(); previous={kind:'xo',phase:'open'}; deadline=31000; syncQuizMusic()")
 assert.deepEqual(events,[])
 run("previous={kind:'million',phase:'open'}; syncQuizMusic(); syncQuizMusic()")
 await idle()
 assert.deepEqual(events,['fetch','decode','loop'])
 run("previous.phase='between'; syncQuizMusic()")
 assert.deepEqual(events,['fetch','decode','loop','stop'])
 run("previous.phase='open'; syncQuizMusic()")
 assert.equal(events.at(-1),'loop')
 run("sound=false;syncQuizMusic()")
 assert.equal(events.at(-1),'stop')
 run("sound=true;syncQuizMusic()")
 document.hidden=true
 run("syncQuizMusic()")
 assert.equal(events.at(-1),'stop')
 document.hidden=false
 t=31000
 run("syncQuizMusic()")
 assert.equal(events.at(-1),'stop')
 assert.equal(events.filter(e=>e==='fetch').length,1)
 run("effect=kind=>celebrateEffects.push(kind)")
 run("previous={kind:'million',phase:'reading',stamp:'q1'}; deadline=35000; syncQuestionVoice();syncQuizMusic()")
 await idle();await idle()
 assert.equal(events.filter(e=>e==='voice_fetch').length,1)
 assert.equal(events.at(-1),'start')
 assert.ok(starts.at(-1)-starts.at(-2)>2.9)
 run("previous={kind:'million',phase:'open',stamp:'q1'}; deadline=61000;syncQuestionVoice();syncQuizMusic();tick()")
 t=32000;run('tick();tick()')
 t=56000;run('tick();tick()')
 t=61000;run('tick();tick()')
 assert.deepEqual(context.celebrateEffects.splice(0),['quiz_tick','quiz_urgent','quiz_time'])

 run("celebrateQuiz({kind:'million',phase:'open',hasWinner:true});celebrateQuiz({kind:'million',phase:'finished',hasWinner:false});celebrateQuiz({kind:'xo',phase:'finished',hasWinner:true})")
 assert.equal(overlays.length,0)
 run("previous={kind:'million',stamp:'q1',phase:'finished'};celebrateQuiz({kind:'million',stamp:'q1',phase:'finished',hasWinner:true,answerOutcome:'correct'},true);celebrateQuiz({kind:'million',stamp:'q1',phase:'finished',hasWinner:true})")
 await idle();await idle()
 assert.equal(overlays.length,1);assert.equal(overlays[0].children.length,14)
 assert.deepEqual(claps,['/arena/applause-win-v1.mp3'])
 assert.ok(starts.at(-1)>=1)
 assert.deepEqual(context.celebrateEffects,[])
 context.celebrateEffects.length=0
 assert.equal(run("previous={kind:'million',stamp:'r',phase:'open'}; quizResultEffect({kind:'million',stamp:'r',answerOutcome:'correct'},previous)"),true)
 await idle();await idle()
 assert.deepEqual(claps,['/arena/applause-win-v1.mp3','/arena/applause-correct-v1.mp3'])
 assert.deepEqual(context.celebrateEffects,[])
 assert.ok(events.includes('result_fetch'))
 assert.ok(starts.at(-1)-starts.at(-2)>=5.08)
 assert.equal(run("previous.answerOutcome='correct';quizResultEffect({kind:'million',stamp:'r',answerOutcome:'correct'},previous)"),false)
 assert.equal(run("previous={kind:'million',stamp:'s',phase:'open'}; quizResultEffect({kind:'million',stamp:'s',answerOutcome:'wrong'},previous)"),true)
 assert.deepEqual(context.celebrateEffects,['wrong'])
 run("previous={kind:'million',stamp:'rival',phase:'preview'}")
 const n=events.filter(e=>e==='result_fetch').length
 assert.equal(run("quizResultEffect({kind:'million',stamp:'rival',roundHasCorrect:true},previous)"),true)
 await idle();await idle()
 assert.equal(events.filter(e=>e==='result_fetch').length,n+1)
 assert.equal(run("quizResultEffect({kind:'million',stamp:'rival',roundHasCorrect:true},previous)"),false)
 const playing=run("million({phase:'open',status:'active',host:false,rounds:25,stage:4,prize:25000,questionValue:30000,delta:-25000,title:'البداية',prompt:'سؤال',options:['أ','ب','ج','د'],goal:125000,points:1})")
 assert.match(playing,/رصيدك الحالي/)
 assert.match(playing,/مبلغ السؤال/)
 assert.match(playing,/٣٠[٬,]٠٠٠/)
 assert.match(playing,/id="clock"/)
 assert.match(playing,/٢٥[٬,]٠٠٠/)
 assert.match(playing,/٢٥<\/strong>/)
 const decision=run("million({phase:'decision',status:'active',prize:500000,cashout:true})")
 assert.match(decision,/data-act="cashout"/)
 assert.match(decision,/data-act="keep_playing"/)
 const modes=run("million({phase:'lobby',host:true,status:'active',count:1,seats:2,rules:'a\\nb\\nc',canChooseComputer:true})")
 assert.match(modes,/data-act="human"/)
 assert.match(modes,/data-act="computer"/)
 const duel=run("million({phase:'finished',status:'duel_winner',duelWon:true,solved:4,points:20,prize:250000,results:[{name:'خالد',balance:250000,won:true},{name:'أحمد',balance:200000}]})")
 assert.match(duel,/فزت بالمواجهة/)
 assert.match(duel,/خالد/)
 assert.match(duel,/أحمد/)
 const ending=run("million({phase:'finished',status:'completed',canReplay:true,prize:325000,solved:8,points:20})")
 assert.match(ending,/رصيدك النهائي/)
 assert.match(ending,/data-act="million_replay"/)
 assert.match(ending,/data-act="exit"/)
 console.log('PASS Million soundtrack, narration, celebration, wallet display, checkpoint and replay controls')
})().catch(e=>{console.error(e);process.exitCode=1})
