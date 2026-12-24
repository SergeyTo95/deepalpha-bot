const LIMIT=75,RATE=16000;
export function wantsSpeakerSplit(text,files=[]){
  if(/(?:не\s+разделяй|не\s+размечай|(?:do not|don.t)\s+(?:separate|label)|konuşmacıları\s+ayırma)/iu.test(text))return false;
  return files.length===1&&files[0]?.type?.startsWith('audio/')&&/(?:раздели|различи|разметь|отметь|подпиши).{0,45}(?:говорящих|голоса|спикеров|собеседников)|(?:separate|label|distinguish).{0,40}speakers|konuşmacıları.{0,20}(?:ayır|etiketle)/iu.test(text);
}
function valid(row,duration){
  return row&&Number.isFinite(row.start)&&Number.isFinite(row.end)&&row.start>=0&&row.end>row.start&&row.end<=duration+1;
}
export function labelSpeakerSegments({text='',segments=[],duration_seconds:duration},detected){
  if(!Number.isFinite(duration)||duration<2||duration>LIMIT||!Array.isArray(segments)||!Array.isArray(detected))return null;
  const ranges=detected.slice(0,200).filter(row=>valid(row,duration)&&Number.isInteger(row.speaker)&&row.speaker>=0&&row.speaker<50);
  if(new Set(ranges.map(r=>r.speaker)).size<2)return null;
  const labels=new Map();
  const time=seconds=>String(Math.floor(seconds/60)).padStart(2,'0')+':'+String(Math.floor(seconds%60)).padStart(2,'0');
  let reliable=0;const lines=[];
  for(const row of segments.slice(0,200)){
    if(!valid(row,duration)||typeof row.text!=='string'||!row.text.trim())continue;
    const overlap=new Map();
    for(const r of ranges){
      const start=Math.max(row.start,r.start),end=Math.min(row.end,r.end);
      if(end>start){if(!overlap.has(r.speaker))overlap.set(r.speaker,[]);overlap.get(r.speaker).push([start,end]);}
    }
    // Multiple overlapping diarizer frames for one voice must not inflate
    // its apparent coverage. Count the union of clipped intervals.
    const union=parts=>{
      let total=0,last=-Infinity;
      for(const [start,end] of parts.sort((a,b)=>a[0]-b[0])){
        total+=Math.max(0,end-Math.max(last,start));last=Math.max(last,end);
      }
      return total;
    };
    const best=[...overlap].map(([id,parts])=>[id,union(parts)]).sort((a,b)=>b[1]-a[1]),width=row.end-row.start;
    const known=row.needs_review!==true&&best[0]&&best[0][1]>=Math.max(.25,.72*width)&&(best[1]?.[1]||0)<=.22*width;
    let name='Говорящий неясен';
    if(known){
      const id=best[0][0];if(!labels.has(id))labels.set(id,labels.size+1);
      name='Говорящий '+labels.get(id);reliable++;
    }
    lines.push('['+time(row.start)+'] '+name+(row.needs_review?' (проверь речь)':'')+': '+row.text.trim());
  }
  if(!reliable||labels.size<2)return null;
  return 'Голоса размечены автоматически, без определения личности. Перекрытия и короткие реплики могут остаться без метки.\n\n'+lines.join('\n')+'\n\nПолная расшифровка без меток:\n'+text;
}
export async function diarizeRecording(file,duration,signal,{createWorker=()=>new Worker('/web/voice-speaker-worker.mjs',{type:'module'}),makeContext=()=>new OfflineAudioContext(1,1,RATE)}={}){
  signal.throwIfAborted();
  if(!Number.isFinite(duration)||duration<2||duration>LIMIT||file.size>15*1024*1024)throw Error('speaker_length');
  const ctx=makeContext();
  const decoded=await ctx.decodeAudioData(await file.arrayBuffer());
  signal.throwIfAborted();
  if(decoded.sampleRate!==RATE||decoded.length>LIMIT*RATE||decoded.length<RATE*2)throw Error('speaker_audio');
  const samples=new Float32Array(decoded.length);
  // OfflineAudioContext decodes at the requested sample rate; explicitly average channels.
  for(let j=0;j<decoded.numberOfChannels;j++){
    const c=decoded.getChannelData(j);
    for(let i=0;i<samples.length;i++)samples[i]+=c[i]/decoded.numberOfChannels;
  }
  const worker=createWorker();
  return new Promise((resolve,reject)=>{
    function finish(error,value){
      clearTimeout(timer);signal.removeEventListener('abort',cancel);worker.terminate();
      if(error)reject(error);else resolve(value);
    }
    function cancel(){finish(signal.reason||new DOMException('Cancelled','AbortError'));}
    const timer=setTimeout(()=>finish(Error('speaker_timeout')),50000);
    signal.addEventListener('abort',cancel,{once:true});
    if(signal.aborted){cancel();return;}
    worker.onerror=()=>finish(Error('speaker_unavailable'));
    worker.onmessage=({data})=>data?.ok&&Array.isArray(data.segments)?finish(null,data.segments):finish(Error('speaker_unavailable'));
    try{worker.postMessage(samples,[samples.buffer]);}catch(e){finish(e);}
  });
}
