// Optional local measurement of the already submitted recording; never controls
// the regular recognizer, microphone, upload, or playback.
const RATE=16000, LIMIT=RATE*8;
export function createTurnPreview({
  makeWorker=()=>new Worker('/web/voice-turn-worker.mjs',{type:'module'}),
  decode=async blob=>{
    const Context=globalThis.OfflineAudioContext||globalThis.webkitOfflineAudioContext;
    if(!Context)return null;
    const audio=await new Context(1,1,RATE).decodeAudioData(await blob.arrayBuffer());
    if(audio.sampleRate!==RATE||!audio.length||!audio.numberOfChannels)return null;
    const out=new Float32Array(Math.min(LIMIT,audio.length));
    for(let channel=0;channel<audio.numberOfChannels;channel++){
      const tail=audio.getChannelData(channel).subarray(-out.length);
      for(let i=0;i<out.length;i++)out[i]+=tail[i]/audio.numberOfChannels;
    }
    return out;
  },
  report, setTimer=setTimeout, clearTimer=clearTimeout,
}){
  let worker=null, timer=null, running=false, generation=0;
  function stop(){
    generation++;running=false;
    clearTimer(timer);timer=null;
    worker?.terminate();worker=null;
  }
  async function observe(blob){
    if(running)return;
    running=true;
    const ticket=++generation;
    timer=setTimer(()=>{if(ticket===generation)stop();},15000);
    try {
      const samples=await decode(blob);
      if(ticket!==generation)return;
      if(!(samples instanceof Float32Array)||!samples.length||samples.length>LIMIT){stop();return;}
      worker??=makeWorker();
      worker.onmessage=({data})=>{
        if(ticket!==generation)return;
        running=false;clearTimer(timer);timer=null;
        const {result,inference_ms}=data??{};
        if(result && [result.quiet_ms,result.complete_pct,inference_ms].every(Number.isInteger)
            && result.quiet_ms>=0&&result.quiet_ms<=8000&&result.complete_pct>=0&&result.complete_pct<=100
            &&inference_ms>=0&&inference_ms<=10000){
          report({event:'voice_turn_preview',quiet_ms:result.quiet_ms,complete_pct:result.complete_pct,inference_ms});
        }
      };
      worker.onerror=()=>{if(ticket===generation)stop();};
      worker.postMessage(samples,[samples.buffer]);
    } catch {if(ticket===generation)stop();}
  }
  return {observe,stop};
}
