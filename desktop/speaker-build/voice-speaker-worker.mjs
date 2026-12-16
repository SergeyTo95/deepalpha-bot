// Anonymous diarization inside a disposable worker. No enrollment or voiceprint API.
import {createDiarizer,initSpeakerDiarizationModule} from '@sherpaw/speaker-diarization/core';
const rate=16000,maxSeconds=75;
const load=async (name,size)=>{
  const r=await fetch(new URL(name,self.location.href),{credentials:'same-origin'});
  if(!r.ok)throw Error('asset_unavailable');
  const data=new Uint8Array(await r.arrayBuffer());
  if(data.byteLength!==size)throw Error('asset_size');
  return data;
};
self.onmessage=async ({data})=>{
  if(!(data instanceof Float32Array)||data.length<rate*2||data.length>rate*maxSeconds){self.postMessage({ok:false});return;}
  self.onmessage=null;
  let model;
  try{
    const [module,seg,emb]=await Promise.all([initSpeakerDiarizationModule(),load('voice-speaker-segment.onnx',5992913),load('voice-speaker-embedding.onnx',28281164)]);
    module.FS_createDataFile('/','seg.onnx',seg,true,false,true);module.FS_createDataFile('/','emb.onnx',emb,true,false,true);
    model=createDiarizer(module,{model:{segmentation:'/seg.onnx',embedding:'/emb.onnx'},
      windowShiftRatio:.2,minDurationOn:.32,minDurationOff:.42,clustering:{distanceThreshold:.58}});
    const segments=model.diarize(data,rate);
    self.postMessage({ok:true,segments:segments.slice(0,200)});
  }catch{self.postMessage({ok:false});}
  finally{model?.dispose();}
};
