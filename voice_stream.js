// Each packet holds 40 ms of 16 kHz mono speech. Capture and playback are
// independent. No microphone sample goes directly to the local speakers.
class VoiceStream extends AudioWorkletProcessor {
 constructor(){
  super()
  this.chunk=new Int16Array(640)
  this.count=this.sum=this.acc=this.pos=0
  this.playback=[]
  this.offset=0
  this.playing=false
  this.port.onmessage=({data})=>{
   this.playback.push(new Int16Array(data))
   if(this.playback.length>5)this.playback.shift()
  }
 }
 process(inputs,outputs){
  const input=inputs[0][0], out=outputs[0][0]
  if(input){
   for(const sample of input){
    this.sum+=sample;this.count++
    this.acc+=16000
    if(this.acc<sampleRate)continue
    this.acc-=sampleRate
    this.chunk[this.pos++]=Math.round(Math.max(-1,Math.min(1,this.sum/this.count))*32767)
    this.sum=this.count=0
    if(this.pos===640){
     const data=this.chunk.buffer
     this.port.postMessage(data,[data])
     this.pos=0;this.chunk=new Int16Array(640)
    }
   }
  }
  if(this.playback.length>=2)this.playing=true
  if(this.playing){
   for(let i=0;i<out.length;i++){
    const idx=Math.floor(this.offset), frac=this.offset-idx, packet=this.playback[0]
    out[i]=(packet[idx]*(1-frac)+packet[Math.min(idx+1,639)]*frac)/32768
    this.offset+=16000/sampleRate
    if(this.offset>=640){
     this.offset-=640;this.playback.shift()
     if(!this.playback.length){this.playing=false;break}
    }
   }
  }
  return true
 }
}
registerProcessor('xo-voice',VoiceStream)
