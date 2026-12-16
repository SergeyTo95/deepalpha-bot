// Progressive MP3 playback is optional; other browsers keep the Blob player.
const SILENT_WAV='data:audio/wav;base64,UklGRsQAAABXQVZFZm10IBAAAAABAAEAQB8AAIA+AAACABAAZGF0YaAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA';

// Unlock the same HTML audio element in the opening user gesture, then keep it
// for real playback. Late warm-up promises cannot pause a newer speech segment.
export function createPreparedAudioPlayer(AudioClass=globalThis.Audio) {
 let player=null,generation=0,warming=null,unlocked=false;
 const get=()=>{if(!player&&AudioClass){player=new AudioClass();player.preload='auto';}return player;};
 const reset=()=>{if(!player)return;for(const name of ['onended','onerror','onplaying','ontimeupdate','onwaiting','onpause'])player[name]=null;player.pause();player.removeAttribute?.('src');player.load?.();};
 return {
  warm(){
   if(unlocked||warming||!AudioClass)return;
   try{
    const audio=get(),token=++generation;audio.src=SILENT_WAV;
    const job=Promise.resolve(audio.play()).then(()=>{if(token===generation){unlocked=true;reset();}})
     .catch(()=>{if(token===generation)reset();}).finally(()=>{if(warming===job)warming=null;});
    warming=job;
   }catch{reset();}
  },
  take(){generation++;warming=null;reset();return get();},
  release(){generation++;warming=null;reset();},
 };
}

export function canStreamAudio(Source=globalThis.window?.MediaSource) {
  try{return !!Source?.isTypeSupported('audio/mpeg');}catch{return false;}
}

// Some players signal `playing` before their media clock starts advancing.
// Gate the status on progress from this player, including after rebuffering.
export function trackPlaybackStatus(audio,{valid,speaking,buffering}) {
  let disposed=false,running=false,baseline=Number(audio.currentTime)||0;
  const progress=()=>{
    if(!disposed&&valid()&&running&&!audio.paused&&Number(audio.currentTime)-baseline>=.04)speaking();
  };
  const playing=()=>{if(disposed)return;running=true;progress();};
  const waiting=()=>{if(disposed)return;running=false;baseline=Number(audio.currentTime)||0;if(valid())buffering();};
  audio.onplaying=playing;audio.ontimeupdate=progress;audio.onwaiting=waiting;audio.onpause=waiting;
  return ()=>{disposed=true;for(const [name,handler] of [['onplaying',playing],['ontimeupdate',progress],['onwaiting',waiting],['onpause',waiting]])if(audio[name]===handler)audio[name]=null;};
}

export function attachAudioStream(response,{signal,onFailure,Source=window.MediaSource}) {
  const source=new Source(),reader=response.body.getReader(),url=URL.createObjectURL(source);
  let cancelled=false,buffer=null,interrupt=null;
  const abortError=()=>new DOMException('Playback stopped','AbortError');
  function cancel(){
    if(cancelled)return;
    cancelled=true;signal?.removeEventListener('abort',cancel);
    interrupt?.(abortError());
    reader.cancel().catch(()=>{});
    if(buffer?.updating)try{buffer.abort();}catch{}
  }
  const wait=(target,event,action)=>new Promise((resolve,reject)=>{
    const cleanup=()=>{target.removeEventListener(event,ok);target.removeEventListener('error',fail);interrupt=null;};
    const ok=()=>{cleanup();resolve();},fail=()=>{cleanup();reject(Error('tts_unavailable'));};
    interrupt=error=>{cleanup();reject(error);};
    target.addEventListener(event,ok,{once:true});target.addEventListener('error',fail,{once:true});
    try{if(cancelled)interrupt(abortError());else action?.();}catch(error){cleanup();reject(error);}
  });
  signal?.addEventListener('abort',cancel,{once:true});
  if(signal?.aborted)cancel();
  const completion=(async()=>{
    try{
      await wait(source,'sourceopen');
      buffer=source.addSourceBuffer('audio/mpeg');
      let size=0;
      while(!cancelled){
        const {value,done}=await reader.read();if(done)break;
        if(!value?.byteLength)continue;
        size+=value.byteLength;
        if(size>2*1024*1024)throw Error('tts_unavailable');
        await wait(buffer,'updateend',()=>buffer.appendBuffer(value));
      }
      if(cancelled)return;
      if(!size)throw Error('tts_unavailable');
      source.endOfStream();
    }catch(error){
      if(!cancelled){cancel();onFailure();}
    }finally{
      signal?.removeEventListener('abort',cancel);
      try{reader.releaseLock();}catch{}
    }
  })();
  return {url,cancel,completion};
}


// Raw little-endian mono PCM scheduled in Web Audio.
export function pcm16ToFloat(bytes) {
 if(bytes.byteLength%2)throw Error('invalid_pcm');
 const view=new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength),out=new Float32Array(bytes.byteLength/2);
 for(let i=0;i<out.length;i++)out[i]=view.getInt16(i*2,true)/32768;
 return out;
}
export function createPCMPlayer(context,{onPlaying=()=>{},onBuffering=()=>{},tap=null}={}) {
 let cursor=0,stopped=false,started=false,firstTimer=null,waiters=[],sources=new Set();
 const resolve=()=>{if(!sources.size){for(const done of waiters)done();waiters=[];}};
 function push(bytes){
   if(stopped||!bytes.byteLength)return;
   const samples=pcm16ToFloat(bytes),buffer=context.createBuffer(1,samples.length,48000);
   buffer.copyToChannel(samples,0);
   const source=context.createBufferSource();source.buffer=buffer;source.connect(context.destination);if(tap)try{source.connect(tap);}catch{}
   const now=context.currentTime;
   if(cursor<=now){cursor=now+.08;started=false;}
   const start=cursor;cursor+=buffer.duration;sources.add(source);
   source.onended=()=>{sources.delete(source);source.disconnect();if(!sources.size&&!stopped){onBuffering();resolve();}};
   source.start(start);
   if(!started){started=true;clearTimeout(firstTimer);firstTimer=setTimeout(()=>{if(!stopped&&context.state==='running')onPlaying();},Math.max(0,(start-context.currentTime)*1000)+20);}
 }
 function cancel(){if(stopped)return;stopped=true;clearTimeout(firstTimer);for(const source of sources){source.onended=null;try{source.stop();}catch{}source.disconnect();}sources.clear();resolve();}
 return {push,cancel,drain:()=>sources.size?new Promise(resolve=>waiters.push(resolve)):Promise.resolve()};
}

// Do not start from a single PCM fragment. A slow/short stream plays only once
// complete; faster streams start with a conservative measured headroom.
export function signatureBufferReady(seconds,elapsed,final=false){
 // Fast streams can start with less initial audio only when measured lead
 // is comfortably ahead of real time. Slow streams keep the original gate.
 return final ? seconds>0 : elapsed>=0.35&&(seconds>=2.4&&seconds>=1.20*elapsed+0.5||seconds>=1.6&&seconds>=1.6*elapsed+0.8);
}
export function createSignatureWorkletPlayer(context,{onPlaying,onBuffering,tap=null}){
 const node=new AudioWorkletNode(context,'velia-signature-pcm',{numberOfInputs:0,numberOfOutputs:1,outputChannelCount:[1]});
 let settled=false,resolve;const drained=new Promise(r=>resolve=r);
 const end=()=>{if(settled)return;settled=true;node.disconnect();node.port.close();resolve();};
 node.port.onmessage=e=>{if(settled)return;if(e.data==='playing')onPlaying();else if(e.data==='buffering')onBuffering();else if(e.data==='ended')end();};
 node.connect(context.destination);if(tap)try{node.connect(tap);}catch{}
 return {push(bytes){if(settled)return;const samples=pcm16ToFloat(bytes);node.port.postMessage({type:'push',samples},[samples.buffer]);},finish(){if(!settled)node.port.postMessage({type:'finish'});},cancel(){end();},drain(){return drained;}};
}
export function createAdaptivePCMPlayer(context,{onPlaying=()=>{},onBuffering=()=>{},now=()=>performance.now(),worklet=false,tap=null}={}){
 let player;
 if(worklet&&context.sampleRate===48000)try{player=createSignatureWorkletPlayer(context,{onPlaying,onBuffering,tap});}catch{}
 player??=createPCMPlayer(context,{onPlaying,onBuffering,tap});
 let waiting=[],bytes=0,first=null,started=false,stopped=false;
 function flush(final=false){
   if(stopped||started||first===null||!signatureBufferReady(bytes/96000,(now()-first)/1000,final))return;
   started=true;for(const part of waiting)player.push(part);waiting=[];bytes=0;
 }
 return {push(part){if(stopped||!part.byteLength)return;
   if(started){player.push(part);return;}
   first??=now();bytes+=part.byteLength;
   if(bytes>4*1024*1024)throw Error('invalid_pcm');
   waiting.push(part);flush();
 },finish(){flush(true);player.finish?.();},cancel(){stopped=true;waiting=[];bytes=0;player.cancel();},drain(){return player.drain();}};
}

// Construct synchronously inside the user's gesture. Some Android audio
// implementations reject explicit rates; native Web Audio can resample PCM.
export function createSignatureContext(Context){
 if(!Context)return null;
 try{return new Context({sampleRate:48000});}catch{try{return new Context();}catch{return null;}}
}
export async function signatureContextRunning(context,waitMs=180){
 if(!context||context.state==='closed')return false;
 if(context.state==='running')return true;
 let timer;
 try{await Promise.race([Promise.resolve(context.resume()),new Promise(resolve=>{timer=setTimeout(resolve,waitMs);})]);}
 catch{}finally{clearTimeout(timer);}
 return context.state==='running';
}
