import * as ort from 'onnxruntime-web/wasm';
import {createTurnEngine,createSpeechFrameScorer,createTurnProbability,pcmWindow} from '../web/voice-turn-engine.mjs';
import {createEndpointPolicy} from '../web/voice-turn-live.mjs';
const asset=name=>new URL(name,self.location.href).href;
ort.env.wasm.numThreads=1;
ort.env.wasm.proxy=false;
ort.env.wasm.wasmPaths={mjs:asset('voice-turn-runtime.mjs'),wasm:asset('voice-turn-runtime.wasm')};
let engines,live=null,busy=false;
async function loadEngines(){
  const options={executionProviders:['wasm']};
  const speech=await ort.InferenceSession.create(asset('voice-turn-speech.onnx'),options);
  const turn=await ort.InferenceSession.create(asset('voice-turn-end.onnx'),options);
  return {speech,turn};
}
const models=()=>engines??=loadEngines();
function failure(turn){
  if(live===turn)live=null;
  self.postMessage({type:'failure',turn:turn?.id});
}
async function pump(){
  if(busy)return;
  busy=true;
  try{
    while(live?.queue.length){
      const t=live,{frame,seq}=t.queue.shift();
      try {
        const p=await t.scoreFrame(frame);
        if(live!==t)continue;
        if(!Number.isFinite(p))throw Error('invalid_speech_score');
        t.audio.push(frame);
        // Queued frames have to pass the speech gate before using a score.
        const decision=t.policy.push(p);
        if(seq%8===0)self.postMessage({type:'progress',turn:t.id,seq});
        if(decision==='score'){
          const confidence=await t.classify(t.audio.read());
          if(live===t)t.policy.score(confidence??NaN);
        }else if(decision==='end'&&t.queue.length===0){
          self.postMessage({type:'endpoint',turn:t.id,seq,quiet_ms:Math.min(1500,t.policy.quietMs)});
        }
      }catch{if(live===t)failure(t);}
    }
  }finally{busy=false;}
}
self.onmessage=async ({data})=>{
  if(data instanceof Float32Array){
    // Allow an already-open older web client to finish manual diagnostics.
    if(busy||live)return;
    busy=true;
    try{
      const {speech,turn}=await models(),started=performance.now();
      const result=await createTurnEngine(ort,speech,turn)(data);
      self.postMessage({result,inference_ms:Math.round(performance.now()-started)});
    }catch{self.postMessage({result:null});}finally{busy=false;}
    return;
  }
  if(data?.type==='warm'){
    try{await models();self.postMessage({type:'ready'});}catch{failure(null);}
  }else if(data?.type==='start'){
    try{
      const {speech,turn}=await models();
      live={id:data.turn,queue:[],audio:pcmWindow(),policy:createEndpointPolicy(),
        scoreFrame:createSpeechFrameScorer(ort,speech),classify:createTurnProbability(ort,turn)};
    }catch{failure(null);}
  }else if(data?.type==='stop'&&live?.id===data.turn){live=null;}
  else if(data?.type==='frame'&&live?.id===data.turn&&data.frame instanceof Float32Array&&data.frame.length===512){
    if(live.queue.length>=70){failure(live);return;}
    live.queue.push(data);void pump();
  }
};
