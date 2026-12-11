// Cinema speech uses the same authenticated catalog and existing voice routes.
const SIGNATURE='voxcpm2:velia-signature-01';
const headers={'Content-Type':'application/json','X-Velia-Request':'1'};
const validVoice=v=>typeof v==='string'&&/^[A-Za-z0-9:_-]{1,100}$/.test(v);
async function req(path,signal,data){
  const res=await fetch(path,{credentials:'same-origin',cache:'no-store',signal,
    ...(data?{method:'POST',headers,body:JSON.stringify(data)}:{})});
  if(!res.ok)throw Error('Голосовой движок недоступен.');
  return res;
}
export async function cinemaVoices(signal){
  const r=await(await req('/web-api/v1/voice/voices',signal)).json();
  return (Array.isArray(r.voices)?r.voices:[]).filter(v=>validVoice(v.voiceURI)&&(!r.signature_only||v.voiceURI===SIGNATURE));
}
export function pcmWav(samples){
  if(!samples.length||samples.length>80000)throw Error('Реплика должна помещаться в 5 секунд. Сократи текст.');
  const b=new ArrayBuffer(44+samples.length*2),v=new DataView(b);
  const str=(o,s)=>{for(let i=0;i<s.length;i++)v.setUint8(o+i,s.charCodeAt(i));};
  str(0,'RIFF');v.setUint32(4,b.byteLength-8,true);str(8,'WAVE');str(12,'fmt ');
  v.setUint32(16,16,true);v.setUint16(20,1,true);v.setUint16(22,1,true);
  v.setUint32(24,16000,true);v.setUint32(28,32000,true);v.setUint16(32,2,true);v.setUint16(34,16,true);
  str(36,'data');v.setUint32(40,samples.length*2,true);
  for(let i=0;i<samples.length;i++){const x=Math.max(-1,Math.min(1,Number.isFinite(samples[i])?samples[i]:0));v.setInt16(44+i*2,Math.round(x*(x<0?32768:32767)),true);}
  return new Uint8Array(b);
}
export async function toWavBase64(blob){
  if(!blob.size||blob.size>4*1024*1024)throw Error('Некорректный размер аудио.');
  const AudioCtx=globalThis.AudioContext||globalThis.webkitAudioContext;
  const Offline=globalThis.OfflineAudioContext||globalThis.webkitOfflineAudioContext;
  if(!AudioCtx||!Offline)throw Error('Браузер не поддерживает преобразование аудио.');
  const ctx=new AudioCtx();
  try{
    const decoded=await ctx.decodeAudioData(await blob.arrayBuffer());
    if(decoded.duration>5||decoded.duration<=0)throw Error('Реплика длиннее 5 секунд. Сократи её.');
    const out=new Offline(1,Math.ceil(decoded.duration*16000),16000);
    const source=out.createBufferSource();source.buffer=decoded;source.connect(out.destination);source.start();
    const rendered=await out.startRendering(),bytes=pcmWav(rendered.getChannelData(0));
    let str='';for(let i=0;i<bytes.length;i+=8192)str+=String.fromCharCode(...bytes.subarray(i,i+8192));
    return btoa(str);
  }finally{await ctx.close();}
}
export async function synthesizeCinemaLine(text,voice,signal){
  const list=await cinemaVoices(signal);
  if(!list.some(v=>v.voiceURI===voice)||!text.trim()||text.length>400)throw Error('Голос или реплика недоступны.');
  if(voice!==SIGNATURE){
    const r=await req('/web-api/v1/voice/speech',signal,{text,voice,rate:1});
    return toWavBase64(await r.blob());
  }
  const base='/web-api/v1/voice-lab/';
  let job=await(await req(base+'preview',signal,{name:'VELIA VELVET',description:'Fixed reference voice',text:text.normalize('NFC'),seed:42,cfg_value:2,inference_timesteps:8,temperature:1,use_signature:true,live_voice:true,language:'auto',quality:true,stream_pcm:false,context_state:'unavailable',worklet_ready:false})).json();
  if(typeof job.id!=='string'||!job.id||job.stream_pcm===true)throw Error('Голосовой движок не вернул аудиозадание.');
  const suffix='?id='+encodeURIComponent(job.id),deadline=Date.now()+90000;
  while(Date.now()<deadline&&!signal.aborted){
    if(job.state==='done')return toWavBase64(await(await req(base+'audio'+suffix,signal)).blob());
    if(job.state==='error')throw Error('Не удалось озвучить реплику.');
    job=await(await req(base+'job'+suffix+'&wait=1',signal)).json();
    if(job.state==='running')await new Promise(r=>setTimeout(r,250));
  }
  throw Error('Озвучивание не завершилось. Проверь доступность голосового движка.');
}
