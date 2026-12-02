import * as ort from 'onnxruntime-web/wasm';
import {createTurnEngine} from '../web/voice-turn-engine.mjs';

const asset=name=>new URL(name, self.location.href).href;
ort.env.wasm.numThreads=1;
ort.env.wasm.proxy=false;
ort.env.wasm.wasmPaths={mjs:asset('voice-turn-runtime.mjs'),wasm:asset('voice-turn-runtime.wasm')};
let engines, busy=false;
async function loadEngines(){
  const options={executionProviders:['wasm']};
  const speech=await ort.InferenceSession.create(asset('voice-turn-speech.onnx'),options);
  const turn=await ort.InferenceSession.create(asset('voice-turn-end.onnx'),options);
  return createTurnEngine(ort,speech,turn);
}
self.onmessage=async ({data})=>{
  if(busy)return;
  busy=true;
  try {
    engines??=loadEngines();
    const analyze=await engines;
    const started=performance.now();
    const result=await analyze(data);
    self.postMessage({result,inference_ms:Math.round(performance.now()-started)});
  } catch {
    self.postMessage({result:null});
  } finally {busy=false;}
};
