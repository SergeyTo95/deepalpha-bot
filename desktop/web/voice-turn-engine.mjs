import {RATE,WINDOW,FRAME,voiceFeatures,lastSpeechFrame} from './voice-turn-dsp.mjs';

export function createSpeechFrameScorer(ort,speech){
  const tensor=(type,data,dims)=>new ort.Tensor(type,data,dims);
  const sampleRate=tensor('int64',BigInt64Array.of(BigInt(RATE)),[]);
  let state=tensor('float32',new Float32Array(256),[2,1,128]);
  const chunk=new Float32Array(64+FRAME);
  return async frame=>{
    chunk.fill(0,64);chunk.set(frame,64);
    const result=await speech.run({input:tensor('float32',chunk,[1,chunk.length]),state,sr:sampleRate});
    state=result.stateN;chunk.copyWithin(0,FRAME);
    return result.output.data[0];
  };
}
export function createTurnProbability(ort,turn){
  return async samples=>{
    const features=voiceFeatures(samples);
    const result=await turn.run({input_features:new ort.Tensor('float32',features,[1,80,800])});
    const p=result[turn.outputNames[0]]?.data[0];
    return Number.isFinite(p)&&p>=0&&p<=1?p:null;
  };
}
export function createTurnEngine(ort,speech,turn){
  const classify=createTurnProbability(ort,turn);
  return async function analyze(samples) {
    if(!(samples instanceof Float32Array)||samples.length<FRAME*3||samples.length>WINDOW)return null;
    const scoreFrame=createSpeechFrameScorer(ort,speech), probabilities=[];
    for(let start=0;start<samples.length;start+=FRAME)probabilities.push(await scoreFrame(samples.subarray(start,start+FRAME)));
    const frame=lastSpeechFrame(probabilities);
    if(frame<0)return null;
    const speechEnd=Math.min(samples.length,(frame+1)*FRAME);
    const quietMs=Math.round((samples.length-speechEnd)*1000/RATE);
    const probability=await classify(samples.subarray(0,Math.min(samples.length,speechEnd+Math.round(.32*RATE))));
    return probability===null?null:{quiet_ms:quietMs,complete_pct:Math.round(probability*100)};
  };
}
export function pcmWindow(){
  const data=new Float32Array(WINDOW);
  let position=0,length=0;
  return {
    push(frame){data.set(frame,position);position=(position+FRAME)%WINDOW;length=Math.min(WINDOW,length+FRAME);},
    read(){
      if(length<WINDOW)return data.slice(0,length);
      const out=new Float32Array(WINDOW);
      out.set(data.subarray(position));out.set(data.subarray(0,position),WINDOW-position);
      return out;
    },
  };
}
